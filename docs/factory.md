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
| GitHub token | `apps/controllers/factory-github-secret.yaml` (encrypted) | "GitHub token" below |
| Claude login of the workers | on each VM | "Claude login on a VM" below |

Nothing is applied by hand. Flux applies what is merged to `main` here, within a few minutes.

## First start

1. Merge the open pull request in the factory repository. Its CI then builds the dispatcher
   image `ghcr.io/curvyo/factory-dispatcher`.
2. Make that image pullable without a login: on GitHub open the organisation → Packages →
   `factory-dispatcher` → Package settings → Change visibility → Public. (It contains only the
   program and `factory.toml`, no secrets.)
3. Create the GitHub token and add it here: "GitHub token" below.
4. Renew the Claude login on every VM: "Claude login on a VM" below.
5. Switch it on: in `apps/controllers/factory.yaml` change `suspend: true` to `suspend: false`.
   Steps 3 and 5 can be one pull request.
6. After the merge wait up to 15 minutes, then check with "Is it running?".

## Is it running?

Look at the status issue first; its table carries the time of the last run. If that is older
than about 20 minutes:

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
5. In a clone of this repository, on a new branch:

```bash
read -rs TOKEN
```

   Paste the token, press Enter (nothing is shown). Then:

```bash
kubectl create secret generic factory-github -n factory --from-literal=GH_TOKEN="$TOKEN" --dry-run=client -o yaml | sops --encrypt --filename-override apps/controllers/factory-github-secret.yaml /dev/stdin > apps/controllers/factory-github-secret.yaml; unset TOKEN
```

   This writes the encrypted file; it does not touch the cluster and needs no private key.
6. The first time only: add the line `- factory-github-secret.yaml` at the end of
   `apps/controllers/kustomization.yaml`.
7. Commit both files, open a pull request, merge. Renewal later is steps 1 to 5 and 7.

A fine-grained token belongs to exactly one owner (one organisation or one user account).
Repositories of a second owner need a second token; the dispatcher does not support that yet.

## Claude login on a VM

Workers use the Claude login of the VM. If a worker ends at once with
`OAuth session expired`, log in again:

```bash
ssh navi
claude
```

In Claude type `/login`, follow the link, then `/exit`. Repeat for impa, midna and phai.

A login that lasts a year without a browser on the VM: run `claude setup-token` on your own
computer, then on each VM write the printed value into `~/factory/env` as one line
`CLAUDE_CODE_OAUTH_TOKEN=<value>` (`chmod 600 ~/factory/env`).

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
