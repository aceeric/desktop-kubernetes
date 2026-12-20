#!/usr/bin/env python3
#
# Tests for dtkhostsync.py. Run from this directory: python3 -m unittest -v
#
# Unit tests for the host name rules and the hosts file handling, and an
# end-to-end test: dtkhostsync runs as a subprocess against fake Kubernetes
# API servers, with a temporary hosts file.
#

import http.server
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
import urllib.request

import dtkhostsync as d

A = d.ANNOTATION


def slurp(path):
    with open(path) as f:
        return f.read()


def svc(name, svc_type="NodePort", ann=None):
    md = {"name": name, "namespace": "default"}
    if ann is not None:
        md["annotations"] = {A: ann}
    return {"metadata": md, "spec": {"type": svc_type}}


def route(name, hostnames=None, ann=None):
    md = {"name": name, "namespace": "default"}
    if ann is not None:
        md["annotations"] = {A: ann}
    spec = {"hostnames": hostnames} if hostnames is not None else {}
    return {"metadata": md, "spec": spec}


class TestRules(unittest.TestCase):
    def test_service(self):
        self.assertEqual(d.service_hostnames(svc("a", ann="foo.bar.io")), (["foo.bar.io"], []))
        self.assertEqual(d.service_hostnames(svc("a", ann=" a.x.io , B.x.io ")), (["a.x.io", "b.x.io"], []))
        self.assertEqual(d.service_hostnames(svc("a")), ([], []))  # not annotated: silent
        names, problems = d.service_hostnames(svc("a", ann=""))
        self.assertEqual(names, [])
        self.assertIn("empty annotation", problems[0])
        for t in ("ClusterIP", "LoadBalancer"):
            names, problems = d.service_hostnames(svc("a", t, ann="foo.bar.io"))
            self.assertEqual(names, [])
            self.assertIn("only NodePort", problems[0])

    def test_route(self):
        # no spec.hostnames: the annotation names the host
        self.assertEqual(d.route_hostnames(route("r", ann="foo.bar.io")), (["foo.bar.io"], []))
        names, problems = d.route_hostnames(route("r", ann=""))
        self.assertEqual(names, [])
        self.assertIn("nothing to publish", problems[0])
        # spec.hostnames, empty annotation: all of them
        self.assertEqual(d.route_hostnames(route("r", ["a.x.io", "b.x.io"], "")), (["a.x.io", "b.x.io"], []))
        # spec.hostnames, non-empty annotation: the listed ones that are in spec.hostnames
        names, problems = d.route_hostnames(route("r", ["a.x.io", "b.x.io"], "b.x.io,c.x.io"))
        self.assertEqual(names, ["b.x.io"])
        self.assertIn("c.x.io: not in spec.hostnames", problems[0])
        # not annotated: never published, even with spec.hostnames
        self.assertEqual(d.route_hostnames(route("r", ["a.x.io"])), ([], []))

    def test_validity(self):
        valid, problems = d.keep_valid(["ok.x.io", "*.x.io", "bad_name.io", "nodot", "-a.io"])
        self.assertEqual(valid, ["ok.x.io"])
        self.assertEqual(len(problems), 4)
        self.assertIn("wildcards", problems[0])

    def test_interval_and_config(self):
        self.assertEqual(d.parse_interval("30s"), 30)
        self.assertEqual(d.parse_interval("2m"), 120)
        self.assertEqual(d.parse_interval("45"), 45)
        for bad in ("0s", "1h", "x", ""):
            with self.assertRaises(ValueError):
                d.parse_interval(bad)
        with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as f:
            f.write("watch:\n  - HTTPRoute\n  - service\n")
        self.assertEqual(d.load_config(f.name), ["httproute", "service"])
        for bad in ("watch: [ingress]\n", "watch: []\n", "{}\n"):
            with open(f.name, "w") as g:
                g.write(bad)
            with self.assertRaises(ValueError):
                d.load_config(f.name)
        os.unlink(f.name)


class TestHostsFile(unittest.TestCase):
    ORIGINAL = ("127.0.0.1 localhost\n"
                "# BEGIN dtkhostsync old\n10.0.0.9 old.io\n# END dtkhostsync old\n"
                "::1 ip6-localhost\n")

    def test_roundtrip_unchanged(self):
        lines, blocks = d.parse_hosts(self.ORIGINAL)
        self.assertEqual(blocks, {"old": [("10.0.0.9", "old.io")]})
        self.assertEqual(d.render_hosts(lines, blocks), self.ORIGINAL)

    def test_replace_add_drop(self):
        lines, _ = d.parse_hosts(self.ORIGINAL)
        with mock.patch.object(d, "utc_now", return_value="2026-12-18T22:07:00Z"):
            out = d.render_hosts(lines, {"old": [("10.0.0.1", "a.io")], "new": [("10.0.0.2", "b.io")]})
        self.assertEqual(out, "127.0.0.1 localhost\n"
                              "# BEGIN dtkhostsync old updated 2026-12-18T22:07:00Z\n10.0.0.1 a.io\n# END dtkhostsync old\n"
                              "::1 ip6-localhost\n"
                              "# BEGIN dtkhostsync new updated 2026-12-18T22:07:00Z\n10.0.0.2 b.io\n# END dtkhostsync new\n")
        self.assertEqual(d.render_hosts(lines, {}), "127.0.0.1 localhost\n::1 ip6-localhost\n")

    def test_update_time(self):
        # the time changes only with the block's entries
        stamped = "# BEGIN dtkhostsync a updated 2026-01-01T00:00:00Z\n10.0.0.1 a.io\n# END dtkhostsync a\n"
        lines, blocks = d.parse_hosts(stamped)
        self.assertEqual(blocks, {"a": [("10.0.0.1", "a.io")]})
        with mock.patch.object(d, "utc_now", return_value="2026-12-18T22:07:00Z"):
            self.assertEqual(d.render_hosts(lines, blocks), stamped)
            self.assertEqual(d.render_hosts(lines, {"a": [("10.0.0.2", "a.io")]}),
                             "# BEGIN dtkhostsync a updated 2026-12-18T22:07:00Z\n10.0.0.2 a.io\n# END dtkhostsync a\n")
        self.assertRegex(d.utc_now(), r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")

    def test_relative_kubeconfig_refused(self):
        with self.assertRaisesRegex(ValueError, "absolute path"):
            d.cluster_from_body("a", {"kubeconfig": "generated/a/kubeconfig/admin.kubeconfig"})

    def test_unterminated_block_is_kept(self):
        text = "127.0.0.1 localhost\n# BEGIN dtkhostsync x\n10.0.0.1 a.io\n10.0.0.2 mine.io\n"
        lines, blocks = d.parse_hosts(text)
        self.assertEqual(blocks, {})
        self.assertEqual(d.render_hosts(lines, {}), text)

    def test_write_keeps_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "hosts")
            with open(path, "w") as f:
                f.write("x\n")
            os.chmod(path, 0o644)
            d.write_hosts(path, "y\n")
            self.assertEqual(slurp(path), "y\n")
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o644)
            self.assertEqual(os.listdir(tmp), ["hosts"])  # no temporary file left


# ------------------------------------------------------------ end to end


class FakeAPI:
    """A minimal Kubernetes API server: lists services and httproutes."""

    def __init__(self):
        self.services, self.routes = [], []
        self.gateway_api = True
        fake = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                if self.path.startswith("/api/v1/services"):
                    body = {"kind": "ServiceList", "apiVersion": "v1", "metadata": {}, "items": fake.services}
                elif self.path.startswith("/apis/gateway.networking.k8s.io/v1/httproutes") and fake.gateway_api:
                    body = {"kind": "HTTPRouteList", "apiVersion": "gateway.networking.k8s.io/v1",
                            "metadata": {}, "items": fake.routes}
                else:
                    self.send_response(404)
                    self.end_headers()
                    return
                data = json.dumps(body).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def kubeconfig(path, port):
    with open(path, "w") as f:
        f.write(f"""apiVersion: v1
kind: Config
clusters: [{{name: c, cluster: {{server: "http://127.0.0.1:{port}"}}}}]
users: [{{name: u, user: {{}}}}]
contexts: [{{name: x, context: {{cluster: c, user: u}}}}]
current-context: x
""")


class TestEndToEnd(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.hosts = os.path.join(t, "hosts")
        with open(self.hosts, "w") as f:
            f.write("127.0.0.1 localhost\n")
        self.config = os.path.join(t, "config.yaml")
        with open(self.config, "w") as f:
            f.write("watch:\n  - httproute\n  - service\n")
        self.log = os.path.join(t, "dtkhostsync.log")
        self.port = free_port()
        self.apis, self.proc = [], None

    def tearDown(self):
        self.stop()
        for a in self.apis:
            a.stop()
        self.tmp.cleanup()

    def start(self, *extra):
        here = os.path.dirname(os.path.abspath(__file__))
        self.proc = subprocess.Popen(
            [sys.executable, os.path.join(here, "dtkhostsync.py"), "--config", self.config,
             "--port", str(self.port), "--watch-interval", "1s", "--hosts-file", self.hosts,
             "--log-file", self.log, *extra])
        for _ in range(50):
            try:
                self.call("GET", "/v1/clusters")
                return
            except OSError:
                time.sleep(0.1)
        self.fail("server didn't start")

    def stop(self):
        if self.proc:
            self.proc.terminate()
            self.proc.wait(timeout=10)
            self.proc = None

    def call(self, method, path, body=None):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", method=method,
                                     data=json.dumps(body).encode() if body is not None else None)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def cluster(self, name):
        api = FakeAPI()
        self.apis.append(api)
        kc = os.path.join(self.tmp.name, f"{name}.kubeconfig")
        kubeconfig(kc, api.port)
        return api, kc

    def block(self, name):
        _, blocks = d.parse_hosts(slurp(self.hosts))
        return blocks.get(name)

    def wait_for(self, cond, timeout=6):
        end = time.time() + timeout
        while time.time() < end:
            if cond():
                return True
            time.sleep(0.2)
        return False

    def test_lifecycle(self):
        api, kc = self.cluster("cluster-a")
        api.routes = [route("headlamp", ["headlamp.cluster-a.io"], ""),
                      route("mock", None, "mock-oauth2-server.cluster-a.io"),
                      route("unannotated", ["secret.cluster-a.io"])]
        api.services = [svc("np", ann="np.cluster-a.io"), svc("cip", "ClusterIP", ann="cip.cluster-a.io")]
        self.start()

        # create: the domain and current names at once
        status, body = self.call("POST", "/v1/clusters/cluster-a",
                                 {"kubeconfig": kc, "ip": "192.168.122.51", "cluster-domain": "cluster-a.io"})
        self.assertEqual(status, 201, body)
        self.assertEqual(self.block("cluster-a"), [("192.168.122.51", h) for h in
                         ["cluster-a.io", "headlamp.cluster-a.io", "mock-oauth2-server.cluster-a.io", "np.cluster-a.io"]])
        self.assertEqual(self.call("POST", "/v1/clusters/cluster-a", {"kubeconfig": kc, "ip": "1.2.3.4"})[0], 409)
        self.assertIn("127.0.0.1 localhost\n", slurp(self.hosts))

        # a new route shows up within an interval; a deleted one goes
        api.routes.append(route("grafana", ["grafana.cluster-a.io"], ""))
        api.routes = [r for r in api.routes if r["metadata"]["name"] != "mock"]
        self.assertTrue(self.wait_for(lambda: ("192.168.122.51", "grafana.cluster-a.io") in self.block("cluster-a")
                                      and ("192.168.122.51", "mock-oauth2-server.cluster-a.io") not in self.block("cluster-a")))

        # cluster unreachable: names kept, status reported
        api.stop()
        self.apis.remove(api)
        self.assertTrue(self.wait_for(lambda: self.call("GET", "/v1/clusters")[1][0]["status"].startswith("unreachable")))
        self.assertIn(("192.168.122.51", "grafana.cluster-a.io"), self.block("cluster-a"))

        # up with a new IP: block rewritten (names kept while unreachable)
        status, _ = self.call("PUT", "/v1/clusters/cluster-a",
                              {"kubeconfig": kc, "ip": "192.168.122.60", "cluster-domain": "cluster-a.io"})
        self.assertEqual(status, 200)
        self.assertTrue(all(ip == "192.168.122.60" for ip, _ in self.block("cluster-a")))

        # down/delete: block removed
        self.assertEqual(self.call("DELETE", "/v1/clusters/cluster-a")[0], 200)
        self.assertIsNone(self.block("cluster-a"))
        self.assertEqual(self.call("DELETE", "/v1/clusters/cluster-a")[0], 404)
        self.assertEqual(slurp(self.hosts), "127.0.0.1 localhost\n")
        log = slurp(self.log)
        self.assertIn("only NodePort Services are published", log)
        self.assertIn("unreachable", log)

    def test_three_clusters_and_conflicts(self):
        specs = {"cluster-a": ("192.168.122.51", "cluster-a.io", ["headlamp.cluster-a.io", "mock-oauth2-server.cluster-a.io"]),
                 "foo": ("192.168.122.52", "foo.me", ["grafana.foo.me", "ociregistry.foo.me"]),
                 "frazzle": ("192.168.122.53", "frazzle.com", ["some-app.frazzle.com", "grafana.foo.me"])}
        self.start()
        for name, (ip, domain, hosts) in specs.items():
            api, kc = self.cluster(name)
            api.routes = [route(h.split(".")[0], [h], "") for h in hosts]
            self.assertEqual(self.call("POST", f"/v1/clusters/{name}",
                                       {"kubeconfig": kc, "ip": ip, "cluster-domain": domain})[0], 201)
        self.assertEqual([h for _, h in self.block("foo")], ["foo.me", "grafana.foo.me", "ociregistry.foo.me"])
        # frazzle's claim on grafana.foo.me loses: foo registered first
        self.assertEqual([h for _, h in self.block("frazzle")], ["frazzle.com", "some-app.frazzle.com"])
        listing = {c["name"]: c for c in self.call("GET", "/v1/clusters")[1]}
        self.assertEqual(listing["frazzle"]["conflicts"], ["grafana.foo.me (claimed by foo)"])
        self.assertEqual(len(listing), 3)

    def test_restart_keeps_blocks_and_put_resumes(self):
        api, kc = self.cluster("cluster-a")
        api.routes = [route("headlamp", ["headlamp.cluster-a.io"], "")]
        self.start()
        self.call("POST", "/v1/clusters/cluster-a", {"kubeconfig": kc, "cluster-domain": "cluster-a.io"})
        # no ip given: taken from the kubeconfig's server
        self.assertEqual(self.block("cluster-a")[0], ("127.0.0.1", "cluster-a.io"))
        self.stop()
        self.start()
        self.assertIsNotNone(self.block("cluster-a"))  # kept, not managed
        self.assertIn("not registered yet", slurp(self.log))
        self.assertEqual(self.call("PUT", "/v1/clusters/cluster-a", {"kubeconfig": kc})[0], 200)
        self.assertEqual([h for _, h in self.block("cluster-a")], ["headlamp.cluster-a.io"])
        # --clean drops leftover blocks at startup
        self.stop()
        self.start("--clean")
        self.assertIsNone(self.block("cluster-a"))

    def test_delete_leftover_block_and_bad_requests(self):
        with open(self.hosts, "a") as f:
            f.write("# BEGIN dtkhostsync gone\n10.0.0.9 gone.io\n# END dtkhostsync gone\n")
        self.start()
        self.assertEqual(self.call("DELETE", "/v1/clusters/gone")[0], 200)
        self.assertIsNone(self.block("gone"))
        _, kc = self.cluster("x")
        for body in ({}, {"kubeconfig": "/nonexistent"}, {"kubeconfig": kc, "ip": "not-an-ip"},
                     {"kubeconfig": kc, "ip": "10.0.0.1", "cluster-domain": "bad_domain"}):
            status, resp = self.call("POST", "/v1/clusters/x", body)
            self.assertEqual(status, 400, (body, resp))
        self.assertEqual(self.call("POST", "/v1/clusters/bad%20name", {"kubeconfig": kc})[0], 400)
        self.assertEqual(self.call("GET", "/v1/nothing")[0], 404)

    def test_gateway_api_missing(self):
        api, kc = self.cluster("c")
        api.gateway_api = False
        api.services = [svc("np", ann="np.c.io")]
        self.start()
        self.call("POST", "/v1/clusters/c", {"kubeconfig": kc, "ip": "10.0.0.5"})
        self.assertEqual(self.block("c"), [("10.0.0.5", "np.c.io")])
        self.assertEqual(self.call("GET", "/v1/clusters")[1][0]["status"], "ok")


if __name__ == "__main__":
    unittest.main()
