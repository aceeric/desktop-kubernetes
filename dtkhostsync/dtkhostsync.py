#!/usr/bin/env python3
#
# dtkhostsync: makes host names of desktop-kubernetes clusters reachable from
# the desktop by keeping /etc/hosts in step with annotated cluster objects.
#
# dtk registers a cluster through a small REST API (on 127.0.0.1) when the
# cluster is created or started, and unregisters it when the cluster is
# stopped or deleted. Every --watch-interval the server lists the annotated
# objects of each registered cluster and rewrites that cluster's block in
# /etc/hosts:
#
#   # BEGIN dtkhostsync cluster-a updated 2026-12-18T22:07:00Z
#   192.168.122.51 cluster-a.io
#   192.168.122.51 headlamp.cluster-a.io
#   # END dtkhostsync cluster-a
#
# The time on the BEGIN line (UTC) is when the block's entries last changed.
# Lines outside dtkhostsync blocks are never changed. See README.md.
#
# Requires Python 3.9+ and the "kubernetes" and "PyYAML" packages.
#

import argparse
import http.server
import ipaddress
import json
import logging
import os
import re
import signal
import sys
import tempfile
import time
import urllib.parse

import yaml
from kubernetes import client as k8s_client
from kubernetes import config as k8s_config
from kubernetes.client.rest import ApiException

VERSION = "1.0.0"

ANNOTATION = "desktop-kubernetes.io/hostname"
SUPPORTED_KINDS = ("httproute", "service")
BEGIN_MARK = "# BEGIN dtkhostsync "
END_MARK = "# END dtkhostsync "
UPDATED = "updated"

# Calls to a cluster's API server: a cluster can be stopped at any time, so
# fail fast and try again next interval.
CONNECT_TIMEOUT = 2
READ_TIMEOUT = 5

HOSTNAME_RE = re.compile(r"^(?=.{1,253}$)[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+$")
CLUSTER_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,62}$")

log = logging.getLogger("dtkhostsync")


# ---------------------------------------------------------------- settings


def parse_args(argv):
    p = argparse.ArgumentParser(description="Publishes desktop-kubernetes host names in /etc/hosts.")
    p.add_argument("--config", default="config.yaml", help="config file (default: ./config.yaml)")
    p.add_argument("--port", type=int, default=5050, help="API port on 127.0.0.1 (default: 5050)")
    p.add_argument("--watch-interval", default="30s", help="time between syncs, e.g. 30s, 2m (default: 30s)")
    p.add_argument("--log-file", help="log to this file instead of stdout")
    p.add_argument("--hosts-file", default="/etc/hosts", help="hosts file to manage (default: /etc/hosts)")
    p.add_argument("--clean", action="store_true", help="remove all dtkhostsync blocks at startup")
    p.add_argument("--debug", action="store_true", help="log every sync")
    return p.parse_args(argv)


def parse_interval(text):
    """'30s', '2m' or '45' (seconds) -> seconds."""
    m = re.fullmatch(r"(\d+)([sm]?)", text.strip())
    if not m or int(m.group(1)) == 0:
        raise ValueError(f"invalid --watch-interval {text!r}: use e.g. 30s or 2m")
    return int(m.group(1)) * (60 if m.group(2) == "m" else 1)


def load_config(path):
    """Returns the list of kinds to watch."""
    with open(path) as f:
        cfg = yaml.safe_load(f) or {}
    kinds = [str(k).lower() for k in cfg.get("watch") or []]
    unknown = [k for k in kinds if k not in SUPPORTED_KINDS]
    if unknown or not kinds:
        raise ValueError(f"{path}: 'watch' must list one or more of {', '.join(SUPPORTED_KINDS)}"
                         + (f" (unsupported: {', '.join(unknown)})" if unknown else ""))
    return kinds


def setup_logging(log_file, debug):
    handler = logging.FileHandler(log_file) if log_file else logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.DEBUG if debug else logging.INFO)


# ---------------------------------------------------- host names from objects


def parse_annotation(value):
    """Comma-separated names -> list (empty for "")."""
    return [n.strip().lower() for n in value.split(",") if n.strip()]


def annotation_of(obj):
    """The annotation's value, or None when the object isn't annotated."""
    return ((obj.get("metadata") or {}).get("annotations") or {}).get(ANNOTATION)


def object_id(kind, obj):
    md = obj.get("metadata") or {}
    return f"{kind} {md.get('namespace', '')}/{md.get('name', '')}"


def service_hostnames(svc):
    """Host names for a Service: (names, problems)."""
    value = annotation_of(svc)
    if value is None:
        return [], []
    svc_type = (svc.get("spec") or {}).get("type", "ClusterIP")
    if svc_type != "NodePort":
        return [], [f"type {svc_type}: only NodePort Services are published"]
    names = parse_annotation(value)
    if not names:
        return [], ["empty annotation: a Service needs the host name in the annotation"]
    return names, []


def route_hostnames(route):
    """Host names for an HTTPRoute: (names, problems).

    No spec.hostnames: the annotation names the host(s).
    spec.hostnames and an empty annotation: all of spec.hostnames.
    spec.hostnames and a non-empty annotation: the annotated names that are
    also in spec.hostnames (the gateway would answer 404 for the others).
    """
    value = annotation_of(route)
    if value is None:
        return [], []
    spec_names = [h.lower() for h in (route.get("spec") or {}).get("hostnames") or []]
    wanted = parse_annotation(value)
    if not spec_names:
        if not wanted:
            return [], ["empty annotation and no spec.hostnames: nothing to publish"]
        return wanted, []
    if not wanted:
        return spec_names, []
    names = [n for n in wanted if n in spec_names]
    problems = [f"{n}: not in spec.hostnames (the gateway wouldn't route it)" for n in wanted if n not in spec_names]
    return names, problems


def keep_valid(names):
    """Splits names into (valid, problems): wildcards and invalid names can't go in /etc/hosts."""
    valid, problems = [], []
    for n in names:
        if n.startswith("*."):
            problems.append(f"{n}: wildcards can't be written to a hosts file")
        elif not HOSTNAME_RE.match(n):
            problems.append(f"{n}: not a valid host name")
        else:
            valid.append(n)
    return valid, problems


# ------------------------------------------------------- talking to a cluster


def new_api_client(kubeconfig):
    """A client for one cluster that fails fast instead of retrying."""
    cfg = k8s_client.Configuration()
    k8s_config.load_kube_config(config_file=kubeconfig, client_configuration=cfg)
    cfg.retries = 0
    return k8s_client.ApiClient(cfg)


def list_objects(api, kind):
    """All objects of a kind in all namespaces, as plain dicts."""
    timeout = (CONNECT_TIMEOUT, READ_TIMEOUT)
    if kind == "service":
        result = k8s_client.CoreV1Api(api).list_service_for_all_namespaces(_request_timeout=timeout)
        return [api.sanitize_for_serialization(s) for s in result.items]
    if kind == "httproute":
        try:
            result = k8s_client.CustomObjectsApi(api).list_cluster_custom_object(
                "gateway.networking.k8s.io", "v1", "httproutes", _request_timeout=timeout)
        except ApiException as e:
            if e.status == 404:  # Gateway API not installed
                return []
            raise
        return result.get("items", [])
    raise ValueError(f"unsupported kind {kind}")


HOSTNAMES_FOR = {"service": service_hostnames, "httproute": route_hostnames}


def cluster_hostnames(api, kinds):
    """(names, problems) for one cluster; raises if the cluster can't be reached."""
    names, problems = [], []
    for kind in kinds:
        for obj in list_objects(api, kind):
            found, issues = HOSTNAMES_FOR[kind](obj)
            valid, invalid = keep_valid(found)
            names.extend(valid)
            problems.extend(f"{object_id(kind, obj)}: {p}" for p in issues + invalid)
    return names, problems


# --------------------------------------------------------- the hosts file

BLOCK = object()  # placeholder for a block's position, in parse_hosts' lines


def parse_hosts(text):
    """Splits a hosts file into (lines, blocks).

    lines keeps every line outside dtkhostsync blocks, in order, with a
    (BLOCK, name, begin line, entries) placeholder where each block was.
    blocks maps cluster name -> list of (ip, host). The BEGIN line's name is
    its first word (after it: "updated <time>", or nothing in a block from an
    older dtkhostsync). A block without its END line isn't a block: its lines
    are kept as ordinary lines, so a damaged file loses nothing.
    """
    lines, blocks = [], {}
    current, raw = None, []
    for line in text.splitlines():
        if current is None and line.startswith(BEGIN_MARK) and line[len(BEGIN_MARK):].split():
            current, raw = line[len(BEGIN_MARK):].split()[0], [line]
        elif current is not None and line.startswith(END_MARK):
            blocks[current] = [(f[0], host) for f in (l.split() for l in raw[1:])
                               if len(f) >= 2 and not f[0].startswith("#") for host in f[1:]]
            lines.append((BLOCK, current, raw[0], blocks[current]))
            current = None
        elif current is not None:
            raw.append(line)
        else:
            lines.append(line)
    if current is not None:
        lines.extend(raw)
    return lines, blocks


def render_hosts(lines, blocks):
    """The hosts file with exactly `blocks`: a block that was already in the
    file stays where it was, a new one is appended, a block not in `blocks`
    is dropped. Lines outside blocks are unchanged. A block whose entries are
    unchanged keeps its BEGIN line, so its time; a new or changed one is
    stamped now."""
    out, placed = [], set()
    for line in lines:
        if isinstance(line, tuple) and line[0] is BLOCK:
            _, name, begin, old_entries = line
            if name in blocks and name not in placed:
                same = blocks[name] == old_entries
                out.extend(render_block(name, blocks[name], begin if same else None))
                placed.add(name)
        else:
            out.append(line)
    for name, entries in blocks.items():
        if name not in placed:
            out.extend(render_block(name, entries))
    return "\n".join(out) + "\n"


def utc_now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def render_block(name, entries, begin=None):
    """A block's lines. `begin`: the BEGIN line to keep; None stamps it now."""
    begin = begin or f"{BEGIN_MARK}{name} {UPDATED} {utc_now()}"
    return [begin] + [f"{ip} {host}" for ip, host in entries] + [END_MARK + name]


def read_hosts(path):
    with open(path) as f:
        return f.read()


def write_hosts(path, text):
    """Replaces the file in one step (a temporary file renamed over it), so
    readers never see it half-written. Falls back to writing in place where
    the file can't be replaced (e.g. a bind mount)."""
    directory = os.path.dirname(os.path.abspath(path))
    mode = os.stat(path).st_mode & 0o777 if os.path.exists(path) else 0o644
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".dtkhostsync.")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except OSError:
        if os.path.exists(tmp):
            os.unlink(tmp)
        with open(path, "w") as f:
            f.write(text)


# ------------------------------------------------------------ server state


class Cluster:
    """One registered cluster."""

    def __init__(self, name, kubeconfig, ip, domain):
        self.name = name
        self.kubeconfig = kubeconfig
        self.ip = ip
        self.domain = domain
        self.api = new_api_client(kubeconfig)
        self.names = []          # last names read from the cluster
        self.status = "new"      # "ok", or why the last sync failed
        self.problems = set()    # per-object problems, logged when they change
        self.conflicts = []      # names claimed by another cluster first
        self.last_sync = None

    def describe(self):
        return {"name": self.name, "kubeconfig": self.kubeconfig, "ip": self.ip,
                "cluster-domain": self.domain, "status": self.status,
                "hostnames": self.names, "conflicts": self.conflicts,
                "problems": sorted(self.problems),
                "last-sync": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(self.last_sync))
                if self.last_sync else None}


class State:
    def __init__(self, kinds, hosts_file):
        self.kinds = kinds
        self.hosts_file = hosts_file
        self.clusters = {}       # name -> Cluster, in registration order


def refresh_cluster(state, cluster):
    """Reads one cluster's host names. On failure keeps the last ones."""
    try:
        names, problems = cluster_hostnames(cluster.api, state.kinds)
    except Exception as e:  # unreachable, stopped, deleted, auth...
        status = f"unreachable: {short_error(e)}"
        if status != cluster.status:
            log.warning("cluster %s: %s (keeping its %d host names)", cluster.name, status, len(cluster.names))
        cluster.status = status
        return
    if cluster.status != "ok":
        log.info("cluster %s: reachable", cluster.name)
    cluster.status = "ok"
    cluster.last_sync = time.time()
    for p in sorted(set(problems) - cluster.problems):
        log.warning("cluster %s: %s", cluster.name, p)
    cluster.problems = set(problems)
    cluster.names = dedupe(names)


def short_error(e):
    if isinstance(e, ApiException):
        return f"HTTP {e.status} {e.reason}"
    return str(e).splitlines()[0][:200] if str(e) else type(e).__name__


def dedupe(names):
    seen, out = set(), []
    for n in names:
        if n not in seen:
            seen.add(n)
            out.append(n)
    return out


def desired_blocks(state, unmanaged):
    """cluster name -> [(ip, host)], first claim wins.

    Unmanaged blocks (in the hosts file but not registered) keep their names
    and claim them first; then registered clusters, in registration order.
    """
    claimed = {}
    blocks = {}
    for name, entries in unmanaged.items():
        blocks[name] = entries
        for _, host in entries:
            claimed.setdefault(host, name)
    for cluster in state.clusters.values():
        hosts = dedupe(([cluster.domain] if cluster.domain else []) + cluster.names)
        entries, conflicts = [], []
        for host in hosts:
            owner = claimed.setdefault(host, cluster.name)
            if owner == cluster.name:
                entries.append((cluster.ip, host))
            else:
                conflicts.append(f"{host} (claimed by {owner})")
        for c in sorted(set(conflicts) - set(cluster.conflicts)):
            log.warning("cluster %s: %s: skipped", cluster.name, c)
        cluster.conflicts = conflicts
        blocks[cluster.name] = entries
    return blocks


def sync(state, refresh="all", drop=()):
    """Reads host names from the clusters (refresh: "all", a cluster name, or
    None for none), then rewrites the hosts file if anything changed. `drop`
    names blocks to remove even though they're not registered."""
    for cluster in state.clusters.values():
        if refresh == "all" or cluster.name == refresh:
            refresh_cluster(state, cluster)
    text = read_hosts(state.hosts_file)
    other, existing = parse_hosts(text)
    unmanaged = {n: e for n, e in existing.items() if n not in state.clusters and n not in drop}
    new_text = render_hosts(other, desired_blocks(state, unmanaged))
    if new_text != text:
        write_hosts(state.hosts_file, new_text)
        log.info("updated %s", state.hosts_file)
    else:
        log.debug("%s unchanged", state.hosts_file)


def clean_blocks(state):
    text = read_hosts(state.hosts_file)
    other, existing = parse_hosts(text)
    if existing:
        write_hosts(state.hosts_file, render_hosts(other, {}))
        log.info("removed blocks: %s", ", ".join(existing))


def report_unmanaged(state):
    _, existing = parse_hosts(read_hosts(state.hosts_file))
    if existing:
        log.info("blocks in %s not registered yet (kept; PUT to resume, DELETE to remove): %s",
                 state.hosts_file, ", ".join(existing))


# ---------------------------------------------------------------- the API


def ip_from_kubeconfig(kubeconfig):
    """The API server's address in the kubeconfig, if it's an IP."""
    with open(kubeconfig) as f:
        kc = yaml.safe_load(f) or {}
    contexts = {c["name"]: c["context"] for c in kc.get("contexts") or []}
    clusters = {c["name"]: c["cluster"] for c in kc.get("clusters") or []}
    ctx = contexts.get(kc.get("current-context")) or next(iter(contexts.values()), {})
    server = (clusters.get(ctx.get("cluster")) or {}).get("server", "")
    host = urllib.parse.urlparse(server).hostname or ""
    ipaddress.ip_address(host)  # raises ValueError if not an IP
    return host


def cluster_from_body(name, body):
    """Validates a POST/PUT body and builds the Cluster. Raises ValueError."""
    if not CLUSTER_NAME_RE.match(name):
        raise ValueError(f"invalid cluster name {name!r}")
    kubeconfig = body.get("kubeconfig")
    if kubeconfig and not os.path.isabs(kubeconfig):
        raise ValueError(f"'kubeconfig' must be an absolute path: the server doesn't run in "
                         f"the caller's directory (got {kubeconfig!r})")
    if not kubeconfig or not os.path.isfile(kubeconfig):
        raise ValueError(f"'kubeconfig' must name a readable file (got {kubeconfig!r})")
    ip = body.get("ip")
    if ip:
        ipaddress.ip_address(ip)
    else:
        try:
            ip = ip_from_kubeconfig(kubeconfig)
        except (ValueError, OSError, KeyError, TypeError):
            raise ValueError("no 'ip' given, and the kubeconfig's server isn't an IP address")
    domain = (body.get("cluster-domain") or "").strip().lower() or None
    if domain and not HOSTNAME_RE.match(domain):
        raise ValueError(f"invalid cluster-domain {domain!r}")
    try:
        return Cluster(name, kubeconfig, ip, domain)
    except Exception as e:
        raise ValueError(f"can't load kubeconfig: {short_error(e)}")


def make_handler(state):
    class Handler(http.server.BaseHTTPRequestHandler):
        server_version = f"dtkhostsync/{VERSION}"

        def log_message(self, fmt, *args):
            log.debug("api: " + fmt, *args)

        def send_json(self, status, data):
            body = json.dumps(data, indent=2).encode() + b"\n"
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def cluster_name(self):
            m = re.fullmatch(r"/v1/clusters/([^/]+)", urllib.parse.urlparse(self.path).path)
            return urllib.parse.unquote(m.group(1)) if m else None

        def read_body(self):
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            body = json.loads(raw or b"{}")
            if not isinstance(body, dict):
                raise ValueError("body must be a JSON object")
            return body

        def do_GET(self):
            if urllib.parse.urlparse(self.path).path == "/v1/clusters":
                self.send_json(200, [c.describe() for c in state.clusters.values()])
            else:
                self.send_json(404, {"error": "not found"})

        def do_POST(self):
            self.register(create=True)

        def do_PUT(self):
            self.register(create=False)

        def register(self, create):
            name = self.cluster_name()
            if name is None:
                return self.send_json(404, {"error": "not found"})
            if create and name in state.clusters:
                return self.send_json(409, {"error": f"cluster {name} is already registered (use PUT)"})
            try:
                cluster = cluster_from_body(name, self.read_body())
            except ValueError as e:
                log.warning("api: %s %s: %s", self.command, self.path, e)
                return self.send_json(400, {"error": str(e)})
            previous = state.clusters.get(name)
            if previous:
                cluster.names = previous.names
            else:
                _, existing = parse_hosts(read_hosts(state.hosts_file))
                cluster.names = [h for _, h in existing.get(name, []) if h != cluster.domain]
            state.clusters[name] = cluster
            log.info("%s cluster %s: kubeconfig %s, ip %s%s", "created" if create else "registered",
                     name, cluster.kubeconfig, cluster.ip,
                     f", cluster-domain {cluster.domain}" if cluster.domain else "")
            sync(state, refresh=name)
            self.send_json(201 if create else 200, cluster.describe())

        def do_DELETE(self):
            name = self.cluster_name()
            if name is None:
                return self.send_json(404, {"error": "not found"})
            _, existing = parse_hosts(read_hosts(state.hosts_file))
            if name not in state.clusters and name not in existing:
                return self.send_json(404, {"error": f"cluster {name} isn't registered and has no block"})
            state.clusters.pop(name, None)
            log.info("removed cluster %s", name)
            sync(state, refresh=None, drop=(name,))
            self.send_json(200, {"removed": name})

    return Handler


# ------------------------------------------------------------------- main


def serve(state, port, interval):
    """One loop: answer API requests as they come, sync every `interval`."""
    httpd = http.server.HTTPServer(("127.0.0.1", port), make_handler(state))
    httpd.timeout = 1
    log.info("dtkhostsync %s: listening on 127.0.0.1:%d, watching %s every %ds, managing %s",
             VERSION, port, ", ".join(state.kinds), interval, state.hosts_file)
    next_sync = time.monotonic() + interval
    try:
        while True:
            httpd.handle_request()
            if time.monotonic() >= next_sync:
                if state.clusters:
                    sync(state)
                next_sync = time.monotonic() + interval
    except KeyboardInterrupt:
        log.info("stopped")
    finally:
        httpd.server_close()


def main(argv=None):
    args = parse_args(sys.argv[1:] if argv is None else argv)
    setup_logging(args.log_file, args.debug)
    try:
        interval = parse_interval(args.watch_interval)
        kinds = load_config(args.config)
        read_hosts(args.hosts_file)
    except (ValueError, OSError, yaml.YAMLError) as e:
        log.error("%s", e)
        return 2
    state = State(kinds, args.hosts_file)
    if args.clean:
        clean_blocks(state)
    else:
        report_unmanaged(state)
    serve(state, args.port, interval)
    return 0


def stop_on_sigterm(signum, frame):
    raise KeyboardInterrupt  # systemctl stop: leave the loop the same way as Ctrl-C


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, stop_on_sigterm)
    sys.exit(main())
