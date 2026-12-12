# PROMPT

Before proceeding lets finalize on annotation and resource type. Prefer disambiguated annotation `desktop-kubernetes.io/hostname` because its not external-dns so shouldn't look like it. What's supported:

1. service - if NodePort else logged and ignored. Annotation requires hostname value: `desktop-kubernetes.io/hostname: foo.bar.baz.io` because a  service has no hostname outside of the cluster
2. HTTRoute without hostname: `desktop-kubernetes.io/hostname: "foo.bar.baz.io"`
3. HTTRoute *with* hostname(s): `desktop-kubernetes.io/hostname: ""` then get all hostnames from the `hostnames` key
4. Ingress is deprecated and not supported
Thoughts?

1. Agree on types and annotations from prior conversation
2. Avoid shelling kubectl - prefer all python - expect kubernetes client libraries installed - document requirements
3. if kubeconfig= in /etc/hosts then cluster can be down or deleted when server (re)starts - too complex for this simple distro - burden is on the developer to manage - however server can go down at any time so - server should quickly timeout, log, and continue
4. No threading in the server - one loop all clusters all objects per interval e.g. --watch-interval 30s (30s default if omitted) - network traffic is local and near-instantanous - prefer small focused functions in the python
5. Agree "create" endpoint - different semantic than "up". Create should accept optional '{..."cluster-domain":"foo.io"...}' from dtk to initialize one entry supporting path-based routing immediately
6. Agree shortening API paths
7. Server and service will be named "dtkhostsync" and all files will reside in a directory with that name in repo root
8. I will remove docs/docs/external-dns.md and I will add docs/docs/dtkhostsync.md
9. For now - do not change any addons
10. Support --log-file <path>for CLI (test/debug) - if omitted log to stdout (for systemd service)
11. Include script to install the service

