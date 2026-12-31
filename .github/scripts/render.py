#!/usr/bin/env python3
"""Render everything Flux would deploy from a repository into one directory.

    render.py <repo> <output-dir> [<source> <hyrule-dir>]

Builds each Flux Kustomization in clusters/hyrule that points at <repo> and
renders every HelmRelease with its chart version and values. For a repository
other than hyrule, <source> is its GitRepository name and <hyrule-dir> a checkout
of hyrule. Needs no cluster and no secrets: SOPS secrets stay encrypted and are
left out.
Any failure ends the run with exit code 1.
"""
import pathlib
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

import yaml

KUBE_VERSION = None  # set in main() from the Talos configs


class Loader(yaml.SafeLoader):
    """SafeLoader that reads a plain `=` as a string (used in some CRDs)."""


Loader.add_constructor("tag:yaml.org,2002:value", lambda l, n: l.construct_scalar(n))


def run(*cmd, stdin=None):
    for attempt in range(3):  # chart repositories are sometimes flaky
        p = subprocess.run(cmd, input=stdin, capture_output=True, text=True)
        if p.returncode == 0:
            return p.stdout
    raise RuntimeError(f"{' '.join(cmd)}\n{p.stderr.strip()}")


def docs(text):
    out = []
    for d in yaml.load_all(text, Loader=Loader):
        if d:
            out += d["items"] if d.get("kind") == "List" else [d]
    return out


def flux_paths(repo, source, hyrule):
    for f in sorted((hyrule / "clusters/hyrule").glob("*.yaml")):
        for d in docs(f.read_text()):
            if d["kind"] == "Kustomization" and d["spec"]["sourceRef"]["name"] == source:
                yield d["metadata"]["name"], repo / d["spec"]["path"]
    if source == "flux-system":
        yield "flux-system", repo / "clusters/hyrule/flux-system"


def chart_args(hr, sources, tmp):
    ns = hr["metadata"]["namespace"]
    if ref := hr["spec"].get("chartRef"):
        src = sources[ref["kind"], ref.get("namespace", ns), ref["name"]]["spec"]
        return [src["url"], "--version", src["ref"].get("tag") or src["ref"]["semver"]]
    spec = hr["spec"]["chart"]["spec"]
    ref = spec["sourceRef"]
    src = sources[ref["kind"], ref.get("namespace", ns), ref["name"]]["spec"]
    if ref["kind"] == "GitRepository":
        dest = f"{tmp}/{ref['name']}"
        run("git", "clone", "-q", "--depth=1", "--branch", src["ref"]["tag"], src["url"], dest)
        return [f"{dest}/{spec['chart']}"]
    if src.get("type") == "oci":
        return [f"{src['url']}/{spec['chart']}", "--version", spec["version"]]
    return [spec["chart"], "--repo", src["url"], "--version", spec["version"]]


def render(hr, sources, tmp):
    name, ns = hr["metadata"]["name"], hr["metadata"]["namespace"]
    text = run(
        "helm", "template", name, *chart_args(hr, sources, tmp),
        "--namespace", ns, "--kube-version", KUBE_VERSION, "--include-crds",
        "--no-hooks", "--values", "-", stdin=yaml.safe_dump(hr["spec"].get("values", {})),
    )
    return f"helm-{ns}-{name}", docs(text)


def write(out, name, objects):
    # Encrypted secrets do not match the schema and generated ones differ on every run
    objects = [o for o in objects if o["kind"] != "Secret"]
    objects.sort(key=lambda o: (o["kind"], o["metadata"].get("namespace", ""), o["metadata"]["name"]))
    (out / f"{name}.yaml").write_text(yaml.safe_dump_all(objects, sort_keys=True, width=1000))


def main():
    global KUBE_VERSION
    repo, out = pathlib.Path(sys.argv[1]).resolve(), pathlib.Path(sys.argv[2])
    source, hyrule = sys.argv[3:5] or ("flux-system", repo)
    hyrule = pathlib.Path(hyrule)
    out.mkdir(parents=True, exist_ok=True)
    talos = (hyrule / "talos/nodes/demise.yaml").read_text()
    KUBE_VERSION = talos.split("ghcr.io/siderolabs/kubelet:v")[1].split()[0]
    (out / "kube-version").write_text(KUBE_VERSION)

    errors, objects = [], []
    with ThreadPoolExecutor(8) as pool, tempfile.TemporaryDirectory() as tmp:
        builds = [(n, pool.submit(run, "kubectl", "kustomize", str(p)))
                  for n, p in flux_paths(repo, source, hyrule)]
        if not builds:
            sys.exit(f"no Kustomization uses the source {source}")
        for name, job in builds:
            try:
                built = docs(job.result())
            except Exception as e:
                errors.append(f"{name}: {e}")
                continue
            objects += built
            write(out, name, built)
        sources = {(o["kind"], o["metadata"].get("namespace"), o["metadata"]["name"]): o for o in objects}
        releases = [o for o in objects if o["kind"] == "HelmRelease"]
        for hr, job in [(hr, pool.submit(render, hr, sources, tmp)) for hr in releases]:
            try:
                write(out, *job.result())
            except Exception as e:
                errors.append(f"HelmRelease {hr['metadata']['name']}: {e}")
    print(f"rendered {len(objects)} objects and {len(releases)} Helm releases for Kubernetes {KUBE_VERSION}")
    if errors:
        sys.exit("\n\n".join(errors))


main()
