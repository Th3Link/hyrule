# Software factory: how to operate it

Written for someone who does not work with Kubernetes every day. Every command
can be copied as it is; run them on a machine that has `kubectl` for this cluster.

## What it is, in four sentences

- **Issues on GitHub are the queue.** An issue with the label `factory:ready` is work to do.
- **The agent VMs** (`vms/`: navi, impa, midna, phai) **do the work.** Each runs at most one
  worker: a headless Claude Code run in its own clone under `~/factory/` on the VM.
- **The dispatcher** (this folder's `apps/controllers/factory.yaml`) is a small program without
  any AI. Every ten minutes the cluster starts it once; it reads GitHub, asks each VM over SSH
  what it is doing, starts the next issue on a free VM, and restarts a worker that has been
  silent for an hour. Then it exits. Think of it as a cron job with a watchdog.
- **The status issue** in the factory repository (label `factory:status`) is the display:
  one table, which VM works on which issue, rewritten on every run.

Code, design and settings: <https://github.com/curvyo/factory>.

## Where things are

| Thing | Where | Change it by |
|---|---|---|
| Which repositories take part, limits, timeouts | `factory.toml` in the factory repository | editing the file on GitHub and merging; the next run uses it (a new image is built automatically) |
| Which VMs may be used | `factory-machines` in `apps/controllers/factory.yaml` | pull request here |
| On/off switch | `suspend:` in `apps/controllers/factory.yaml` | pull request here |
| SSH key of the dispatcher | `apps/controllers/factory-secrets.yaml` (encrypted) | normally never |
| GitHub token | `apps/controllers/factory-github-secret.yaml` (encrypted; template next to it, `.unencrypted`) | "GitHub token" below |
| Claude login of the workers | `apps/controllers/factory-claude-secret.yaml` (encrypted; template next to it) | "Claude login of the workers" below |

Nothing is applied by hand. Flux applies what is merged to `main` here, within a few minutes.

## First start

1. Merge the open pull request in the factory repository. Its CI then builds the dispatcher
   image `ghcr.io/curvyo/factory-dispatcher`.
2. Make that image pullable without a login: on GitHub open the organisation → Packages →
   `factory-dispatcher` → Package settings → Change visibility → Public. (It contains only the
   program and `factory.toml`, no secrets.)
3. Create the GitHub token and add it here: "GitHub token" below.
4. Add the Claude token for the workers: "Claude login of the workers" below.
5. Switch it on: in `apps/controllers/factory.yaml` change `suspend: true` to `suspend: false`.
   Steps 3 and 5 can be one pull request.
6. After the merge wait up to 15 minutes, then check with "Is it running?".

## Is it running?

The status issue shows what the dispatcher decided last. Whether it still runs, the cluster tells:

```bash
kubectl -n factory get cronjob dispatcher
```

`SUSPEND False` means switched on; `LAST SCHEDULE` is how long ago the last run started.

```bash
kubectl -n factory get jobs
```

One line per recent run; `Complete` is good, `Failed` is not.

```bash
kubectl -n factory logs job/$(kubectl -n factory get jobs --sort-by=.metadata.creationTimestamp -o name | tail -1 | cut -d/ -f2)
```

The output of the most recent run: what it saw and what it did, or the error.

Run it once right now instead of waiting ten minutes:

```bash
kubectl -n factory create job --from=cronjob/dispatcher manual-$(date +%s)
```

Typical errors in the log:

| Log says | Meaning | Fix |
|---|---|---|
| `ImagePullBackOff` (in `kubectl -n factory get pods`) | image is not public yet | First start, step 2 |
| `HTTP 401` / `Bad credentials` | token expired or wrong | GitHub token |
| `HTTP 403` / `Resource not accessible` | token lacks a permission or a repository | GitHub token |
| `Permission denied (publickey)` | VM was rebuilt without the dispatcher key | the key is in `vms/agent-cloudinit.yaml`; rebuild picks it up |
| `Host key verification failed` | VM was rebuilt, its host key changed | ask Claude to refresh `known_hosts` in `factory-secrets.yaml` |

## The checkpoint report

Every second day at 18:00 (German time) a second small job, `report` in
`apps/controllers/factory.yaml`, writes a new issue with the label `factory:report` into the
factory repository: per repository the pull requests merged since the last report, what each
one changes, how to try it and the commit before it (to go back), then what is being built,
stalled or waiting for you. Nothing was held back for you to approve; the report is where you
look at what happened. Read the newest one:
<https://github.com/curvyo/factory/issues?q=label%3Afactory%3Areport>

Write one right now instead of waiting:

```bash
kubectl -n factory create job --from=cronjob/report report-$(date +%s)
```

Pausing the factory (`suspend:` of the dispatcher) does not pause the report; it has its own
`suspend:` line if you ever want it off.

## Pause and resume

Set `suspend: true` (pause) or `suspend: false` (run) in `apps/controllers/factory.yaml`,
merge. Pausing stops new decisions only; a worker that is already running finishes its issue.

To keep one VM for yourself without pausing everything, put the label `manual:<vm>` (for
example `manual:navi`) on the status issue; remove the label to give it back.

To stop a worker now:

```bash
ssh navi 'systemctl --user stop factory-worker'
```

## GitHub token

The dispatcher needs one token to read issues and pull requests, set labels and write the
status issue.

1. GitHub → your avatar → Settings → Developer settings → Personal access tokens →
   Fine-grained tokens → Generate new token.
2. Resource owner: the organisation whose repositories take part. Repository access: "Only
   select repositories", pick the ones named in `factory.toml`.
3. Repository permissions: **Issues** read and write, **Pull requests** read and write,
   **Commit statuses** read and write, **Contents** read-only (Metadata is added by itself).
   Organisation permissions: **Projects** read-only.
4. Expiration: up to one year. Put the date in your calendar; an expired token shows up as
   `HTTP 401` in the log.
5. In a clone of this repository, copy the template (the template itself stays as it is; this
   repository is public, the real token must only ever be in the encrypted file):

```bash
cp apps/controllers/factory-github-secret.yaml.unencrypted apps/controllers/factory-github-secret.yaml
```

6. Open `apps/controllers/factory-github-secret.yaml` in an editor and replace
   `PASTE_THE_TOKEN_HERE` with the token. Then encrypt it in place (needs no private key):

```bash
sops --encrypt --in-place apps/controllers/factory-github-secret.yaml
```

7. Check that the token is gone from the file; this must print nothing:

```bash
grep -n "github_pat_\|PASTE_THE_TOKEN_HERE" apps/controllers/factory-github-secret.yaml
```

8. The first time only, register the file:

```bash
echo "- factory-github-secret.yaml" >> apps/controllers/kustomization.yaml
```

9. Commit `factory-github-secret.yaml` and `kustomization.yaml`, push, merge. Renewal later is
   steps 1 to 7 and 9.

A fine-grained token belongs to exactly one owner (one organisation or one user account).
Repositories of a second owner need a second token; the dispatcher does not support that yet.

## Claude login of the workers

All workers share one long-lived Claude token, stored here as an encrypted secret. The
dispatcher hands it to a worker at every start; nobody logs in on a VM. The token is valid for
one year and counts against your Claude subscription.

1. On your own computer (needs a browser once):

```bash
claude setup-token
```

   It prints a token starting with `sk-ant-oat`. Put the expiry date in your calendar.
2. In a clone of this repository, copy the template (the template itself stays as it is):

```bash
cp apps/controllers/factory-claude-secret.yaml.unencrypted apps/controllers/factory-claude-secret.yaml
```

3. Open `apps/controllers/factory-claude-secret.yaml`, replace `PASTE_THE_TOKEN_HERE` with the
   token, then encrypt in place:

```bash
sops --encrypt --in-place apps/controllers/factory-claude-secret.yaml
```

4. This must print nothing:

```bash
grep -n "sk-ant-\|PASTE_THE_TOKEN_HERE" apps/controllers/factory-claude-secret.yaml
```

5. The first time only, register the file:

```bash
echo "- factory-claude-secret.yaml" >> apps/controllers/kustomization.yaml
```

6. Commit `factory-claude-secret.yaml` and `kustomization.yaml`, push, merge. A renewed token is
   used from the next worker start on.

A worker that ends at once with `OAuth session expired` or `Failed to authenticate` means the
token is missing, expired or revoked: repeat the steps.

## What a worker is doing

```bash
ssh navi 'systemctl --user status factory-worker'
```

```bash
ssh navi 'ls -lt ~/factory/log | head'
```

One log file per issue (`<repository>-<issue>.jsonl`); its modification time is the heartbeat
the dispatcher watches. The last lines of a file are the worker's last steps.

## Add or remove a VM

Add `name=marc@name-ssh.vms.svc` to `FACTORY_MACHINES` in `apps/controllers/factory.yaml`
(the SSH service comes from `vms/ssh.yaml`). A new VM gets the dispatcher's key from
`vms/agent-cloudinit.yaml`; its host key has to be added to `known_hosts` in
`factory-secrets.yaml` (ask Claude, or `sops apps/controllers/factory-secrets.yaml` with the
age key).
