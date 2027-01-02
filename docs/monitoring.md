# Logs, metrics, alerts and dashboards

https://grafana.luehr.dev (only in the home network and VPN), user `admin`, password:

```bash
sops -d --extract '["stringData"]["admin-password"]' infrastructure/monitoring/controllers/grafana-secret.yaml
```

| Dashboard | Shows |
|---|---|
| Operations Center (start page) | active alerts, state of nodes, Flux, volumes and certificates, recent changes |
| Security | failed logins, Kubernetes API audit log, Talos API |
| Logs | search in all logs |
| GitHub | open pull requests and issues of Th3Link, curvyo and overbalancing |

The other dashboards (nodes, pods, volumes, ...) come with kube-prometheus-stack.

## How it works

```
pods, Talos, audit log ──> vector (every node) ──> loki ──┐
Kubernetes events ───────> events (alloy) ───────> loki   ├─> grafana
falco (every node) ──────> pod logs
metrics, blackbox ───────> prometheus ─> alertmanager ────┘
                               ^── counters from loki (loki-rules.yaml)
```

| What | Where | Kept |
|---|---|---|
| Logs | `loki`, 50 Gi | 30 days; audit log and failed logins 90 days |
| Metrics | `prometheus`, 20 Gi | 15 days or 17 GB |
| Grafana settings | 2 Gi | – |

Alerts are only shown, nobody is notified yet. To change that, add a receiver
under `alertmanager.config` in `kube-prometheus-stack.yaml`.

Flux rolls this out with its own Kustomizations (`clusters/hyrule/monitoring.yaml`).
Nothing depends on them.

## What is not stored

Dropped in `vector-config.yaml`, on purpose:

- **Audit log:** reading anything but secrets, leases, status updates, dry runs and the
  kubevirt-operator, which writes the same objects in an endless loop. Kept: changes,
  secrets, roles, `exec`/`attach`/`port-forward` and refused requests. The full log stays
  on the control plane nodes for some days: `talosctl -n <ip> read /var/log/audit/kube/kube-apiserver.log`
- **Talos:** DNS lookups, kernel audit records, successful internal calls of `machined`.
- **Credentials** in log lines (`password=`, `token=`, bearer tokens) are replaced by `***`.
  This is a safety net for common spellings, not a guarantee.

## Known gaps

- Web requests do not show the address of the client, because MetalLB and kube-proxy
  hide it. Failed logins are therefore counted per app, not per attacker.
- Apps that write failed logins only into a file inside their volume are not covered
  (Nextcloud: `nextcloud.log`).
- A successful login after failed ones (SEC-002) is not detected.
- Inside the cluster, Loki, Prometheus and Alertmanager have no login, and flannel does
  not enforce NetworkPolicies: every pod and VM can read the logs.
- The volumes are not in the Longhorn backup. Losing them means losing history; rules and
  dashboards are in git.
- Alertmanager and Loki run in this cluster: if it is down, nothing reports that.

## Change something

- **Collector:** edit `configs/vector-config.yaml`, then run its tests:
  ```bash
  docker run --rm -v $PWD/infrastructure/monitoring/configs:/c:ro \
    timberio/vector:0.64.0-distroless-libc test /c/vector-config.yaml
  ```
- **Dashboards:** save a copy in Grafana, export it as JSON and put it into
  `configs/dashboards/`. Those from git cannot be changed in Grafana.
- **Alerts:** `configs/rules/`. Counters from logs: `controllers/loki-rules.yaml`.

- **GitHub token:** fine-grained, all repositories, read-only for *Contents*, *Issues*, *Pull requests*
  and *Commit statuses*. Such a token belongs to one owner: of `curvyo` and `overbalancing` it sees
  the public repositories only. Replace it with `sops infrastructure/monitoring/controllers/grafana-github-secret.yaml`,
  then restart Grafana: `kubectl -n monitoring rollout restart deploy/kube-prometheus-stack-grafana`.

## Remove it

Revert the pull request; Flux deletes everything. The volumes created by StatefulSets
(Loki, Prometheus, Alertmanager) and `/var/lib/vector` on the nodes remain:
`kubectl -n monitoring get pvc`.

## Alerts

### SEC-001
Many failed logins, or the Kubernetes API refuses many requests. Dashboard *Security*:
which app, which user name? A phone or script with an old password is the usual cause.
Unknown names or a reachable service: change the password, check who can reach it.

### SEC-003
Somebody opened a shell in a container (`kubectl exec`, or seen by Falco). Not you? Then the kubeconfig has
leaked: the audit line shows address and client. Renew the access (`talosctl kubeconfig`
needs the Talos client certificate).

### SEC-004
A person or an unexpected service account used secrets, or changed roles. Expected while
you do it yourself. A service account that needs its secrets regularly belongs into the
exceptions in `loki-rules.yaml`.

### SEC-005
Falco saw suspicious activity in a container or on a node. Dashboard *Security*, row
*Suspicious activity*: which program, which file, which pod? New apps sometimes do such things on
purpose; then add an exception under `customRules` in `falco.yaml`. Otherwise stop the workload
and look at its image.

### SEC-006
Logs are missing. `kubectl -n monitoring get pods -l app=vector -o wide` and
`kubectl -n monitoring logs ds/vector`. Vector keeps its position and catches up later.

### K8S-002
A container hit its memory limit. Compare usage and limit in the dashboard
*Kubernetes / Compute Resources / Pod*; raise the limit or look for a leak.

### STO-001
Degraded: a replica is missing, Longhorn usually rebuilds it itself. Check that all nodes
are up. Faulted: no usable replica, see `docs/backup-restore.md`.

### STO-002
Delete old snapshots and unused volumes in the Longhorn UI, or add a disk.

### GIT-001
`flux get all -A --status-selector ready=false` shows the reason.

### OPS-001
cert-manager renews 15 days before expiry, so this one failed several times:
`kubectl describe certificate -A`, `kubectl get challenges -A`.

### OPS-002
Dashboard *Logs*, app of the service, level error. Did Flux just roll out something?
See *Rollouts by Flux* on the start page.

### APP-001
Nextcloud answers, but has been in maintenance mode or needs a database upgrade for 15 minutes,
usually after an interrupted update. Make sure no upgrade or backup is running, then:

```bash
kubectl -n nextcloud logs deploy/nextcloud -c nextcloud --tail=50
kubectl -n nextcloud exec deploy/nextcloud -c nextcloud -- su -s /bin/sh www-data -c 'cd /var/www/html && php occ upgrade'
kubectl -n nextcloud exec deploy/nextcloud -c nextcloud -- su -s /bin/sh www-data -c 'cd /var/www/html && php occ maintenance:mode --off'
```

### APP-002
Nextcloud cannot be opened through Traefik. `kubectl -n nextcloud get pods`, then Traefik and the
certificate. If Nextcloud works, the check itself is down: `kubectl -n monitoring get pods -l app=blackbox`.
