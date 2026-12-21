# Desktop Kubernetes Host Sync (dtkhostsync)

The `dtkhostsync` server integrates with the `dtk` CLI and the cluster(s) you
create to keep `/etc/hosts` in sync with cluster domain names and `HTTPRoute`s
created by the Add-Ons. If you recall from the [configuration] section, the
config yaml has a key `k8s.ingress-domain` which is a hostname that you want to
access your workloads on via the browser. E.g. https://dtk.io/headlamp and
https://ociregistry.dtk.io.

The `dtkhostsync` server has a simple REST API that `dtk` calls when it creates,
starts, stops, and deletes clusters. The server also watches cluster objects
that carry the annotation `desktop-kubernetes.io/hostname`.

An updated `/etc/hosts` might look like the following in which both `cluster-a`
and `foo` are currently up and running:

```
# BEGIN dtkhostsync cluster-a updated 2026-12-18T22:07:00Z
192.168.122.51 cluster-a.io
192.168.122.51 headlamp.cluster-a.io
192.168.122.51 mock-oauth2-server.cluster-a.io
# END dtkhostsync cluster-a
# BEGIN dtkhostsync foo updated 2026-12-18T21:40:12Z
192.168.122.52 grafana.foo.me
192.168.122.52 ociregistry.foo.me
# END dtkhostsync foo
```

Each cluster has its own block, pointing at its controller VM, where the
cluster's gateway listens. The time on each `BEGIN` line (UTC) is when that
block's entries last changed: a sync that finds nothing new leaves the block
untouched. Lines outside dtkhostsync blocks are not modified. Nothing runs in
the cluster, nothing in the cluster calls the desktop (so no firewall rules).
Deleted objects (routes and clusters) disappear from `/etc/hosts`, and clusters
don't overwrite each other.

## How it works

_dtkhostsync_ is a small Python server consisting of one file (`dtkhostsync.py`.)
It listens on `127.0.0.1` only (default port 5050) for a REST API that `dtk`
calls. `dtk` registers a cluster when it creates it or starts it (`up`), and
unregisters it when it stops it (`down`) or deletes it. Registering hands the
server the cluster's admin kubeconfig and its controller IP.

Every `--watch-interval` (default 30s), one loop reads the annotated objects of
every registered cluster and rewrites `/etc/hosts` if anything changed. There
are no threads and no watches: the clusters are on the same desktop, so a full
read takes milliseconds.

Registering a cluster reads it at once, so its names appear immediately; new or
deleted objects show up within one interval.

If a cluster can't be reached (stopped without `dtk down`, deleted, still
booting), the read fails fast (2s connect timeout), the server logs it once,
keeps that cluster's last names, and tries again next interval.

The server keeps no state of its own. If it stops, the blocks stay in
`/etc/hosts` but are no longer updated. After a restart it logs the blocks it
found and leaves them alone until `dtk` registers the cluster again (`./dtk up`,
or the `PUT` below), or you remove them (`DELETE`, or start with `--clean`).
Keeping that tidy is up to you.

## What gets published into `/etc/hosts`

Only annotated objects, of the kinds listed in the config file. Every name
points at the cluster's IP (the controller VM).

| Object | Annotation value | Names written |
|-|-|-|
| Service, `type: NodePort` | `foo.bar.io` | `foo.bar.io` (reach it as `http://foo.bar.io:<nodePort>`) |
| Service, `type: NodePort` | `""` | none (logged): a Service has no host name of its own |
| Service, other types | any | none (logged) |
| HTTPRoute without `spec.hostnames` | `foo.bar.io` | `foo.bar.io` (the route matches any host) |
| HTTPRoute without `spec.hostnames` | `""` | none (logged) |
| HTTPRoute with `spec.hostnames` | `""` | all of `spec.hostnames` |
| HTTPRoute with `spec.hostnames` | `a.x.io,b.x.io` | the listed names that are also in `spec.hostnames`; others are logged and skipped (the gateway would answer 404 for them) |
| any | wildcard (`*.x.io`) or invalid name | that name skipped (logged): a hosts file can't hold wildcards |
| not annotated | | none |

The value is a comma-separated list; names are lowercased and surrounding
spaces ignored.

## Examples

**`HTTPRoute` that already lists its host names**

The annotations publishes all hosts:

```yaml
metadata:
  annotations:
    desktop-kubernetes.io/hostname: ""
spec:
  hostnames:
    - headlamp.cluster-a.io
```

**`HTTPRoute` without host names (matches any host)**

Name the host to publish in the annotation:

```yaml
metadata:
  annotations:
    desktop-kubernetes.io/hostname: mock-oauth2-server.cluster-a.io
```

**`NodePort` Service:**

```
metadata:
  annotations:
    desktop-kubernetes.io/hostname: registry.cluster-a.io
spec:
  type: NodePort
```

## Cluster domain

The `dtk` CLI also passes a `cluster-domain`: the cluster's
`k8s.ingress-domain` in `config.yaml` (default `dtk.io`). That name is published
from the moment the cluster is created, before any add-on runs, for path-based
routes such as `https://cluster-a.io/headlamp`. Clusters that run at the same
time need different domains: otherwise the second one's domain is a conflict
(below).

## Conflicts

A name belongs to the first cluster that publishes it. If another cluster claims
it later, the claim is skipped, logged, and listed in that cluster's `conflicts`
(see `GET /v1/clusters`). Blocks left in the file by unregistered clusters keep
their names too.

## Requirements

- Python 3.9 or later, with the `kubernetes` and `PyYAML` packages
  (`requirements.txt`). The systemd service runs `/usr/bin/python3`, so install
  them for the system Python, as root:
  - Debian/Ubuntu: `sudo apt install python3-kubernetes python3-yaml`
  - Fedora/RHEL: `sudo dnf install python3-kubernetes python3-pyyaml`
  - otherwise: `sudo /usr/bin/python3 -m pip install -r dtkhostsync/requirements.txt`
    (add `--break-system-packages` where pip refuses to touch the system Python)
- Root, to write `/etc/hosts`.
- `curl` and `jq` on the desktop, for `dtk`'s calls.

## Install as a service

From the repository root:

```shell
sudo dtkhostsync/dtkhostsync-install
```

This installs `/usr/local/lib/dtkhostsync/dtkhostsync.py`,
`/etc/dtkhostsync/config.yaml`, and the systemd unit `dtkhostsync`, then starts
it. Logs go to the journal: `journalctl -u dtkhostsync -f`. Run it again after
pulling a new version. `sudo dtkhostsync/dtkhostsync-install --remove` stops and
removes it.

Then turn on `dtk`'s calls in `config.yaml`. Both `enabled: true` and `url`
value are required. E.g.:

```yaml
dtkhostsync:
  enabled: true
  url: http://127.0.0.1:5050
k8s:
  ingress-domain: cluster-a.io   # always published
```

## Run from the command line

For testing and debugging:

```shell
sudo dtkhostsync/dtkhostsync.py --config dtkhostsync/config.yaml --log-file /tmp/dtkhostsync.log --watch-interval 5s
```

| Option | Default | |
|---|---|---|
| `--config` | `./config.yaml` | The kinds to watch |
| `--port` | `5050` | API port, on `127.0.0.1` |
| `--watch-interval` | `30s` | `30s`, `2m`, or plain seconds |
| `--log-file` | stdout | |
| `--hosts-file` | `/etc/hosts` | Point it at a copy to try things out without root |
| `--clean` | | Remove all dtkhostsync blocks at startup |
| `--debug` | | Also log each sync and API call |

A server stopped with Ctrl-C leaves its blocks in place, as described above.

## REST API

The API serves on `http://127.0.0.1:<port>`. Bodies are JSON.

| Request | Body | Does |
|---|---|---|
| `POST /v1/clusters/<name>` | `{"kubeconfig": "...", "ip": "...", "cluster-domain": "..."}` | Registers a new cluster (`dtk` create). `409` if it's already registered |
| `PUT /v1/clusters/<name>` | same | Registers or re-registers (`dtk up`), e.g. with a new IP |
| `DELETE /v1/clusters/<name>` | | Unregisters and removes the block (`dtk down`, `dtk delete`); also removes a leftover block of an unregistered cluster. `404` if neither exists |
| `GET /v1/clusters` | | Lists registered clusters: kubeconfig, IP, cluster domain, status (`ok` or why the last read failed), names, conflicts, problems, time of the last successful read |

JSON Body:

- `kubeconfig` is required to register a new cluster and must be an absolute
   path. The server - when running as a systemd service - doesn't run in the
   caller's directory).
- `ip` defaults to the address in the kubeconfig's `server:` (for
   desktop-kubernetes, the controller VM).
- `cluster-domain` is optional. Registering reads the cluster at once and
   answers with the cluster's entry.

```shell
curl -s -X PUT http://127.0.0.1:5050/v1/clusters/cluster-a \
  -d '{"kubeconfig": "/home/me/desktop-kubernetes/generated/cluster-a/kubeconfig/admin.kubeconfig"}'

curl -s http://127.0.0.1:5050/v1/clusters | jq
```

## dtk CLI integration

With `dtkhostsync.url` set, the `dtk` CLI calls the API through
`scripts/helpers/dtkhostsync-notify`:

| dtk | Call | When |
|---|---|---|
| `create` | `POST` (or `PUT` if already registered) | After the core cluster is up, before the add-ons, so add-on routes show up as they're created |
| `up`     | `PUT`    | After the VMs start (the controller's IP may have changed) |
| `down`   | `DELETE` | Before the VMs stop |
| `delete` | `DELETE` | Before the VMs are deleted |

If the server doesn't answer, `dtk` prints a warning only.

## Tests

```shell
cd dtkhostsync && python3 -m unittest -v
```

Unit tests for the publishing rules and the hosts file handling, and end-to-end
tests that run the server against fake Kubernetes API servers and a temporary
hosts file (no root, no cluster needed).

[configuration]: configuration.md