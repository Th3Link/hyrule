# Updates

Renovate opens a pull request for every update (daily run, `.github/workflows/renovate.yaml`).

## Merged automatically

Only after the check is green and 3 days after the release, so that a broken or
compromised release has time to be noticed. The list is in `renovate.json`
(rules "Merge automatically").

| What | Which updates |
|---|---|
| yuvomi, siyuan, navidrome, redis, tailscale, code-server | patch and minor |
| Home Assistant, charts of Traefik, Home Assistant and Nextcloud | patch |

## Merged by hand

Everything else: all major updates, Talos, Kubernetes, Flux, Longhorn, MetalLB,
KubeVirt, Postgres, the Nextcloud image, Paperless, Twenty, Pi-hole and Renovate itself.

## The check

`.github/workflows/check.yaml` renders all manifests and charts, validates them,
shows the difference to `main` (run → Summary) and makes sure new images exist.
It has no access to the cluster. It cannot tell whether an app still works.

## When a rollout fails

Flux reports it to GitHub and an issue "Flux: ... is failing" is opened, which
arrives by e-mail. To go back, press "Revert" on the pull request of the update.
Reverting does not undo changes an app has already made to its data; for that
see `backup-restore.md`.
