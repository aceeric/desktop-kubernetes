# CHANGELOG

## 19-Dec-2026

Tag: `v1.38.0`

1. Kubernetes 1.38.0 (not certified yet)
2. Add configuration schema validation and more concise addon config parsing (fewer LOC)
3. Add [kube-term](https://artifacthub.io/packages/helm/kube-term/kube-term) addon
4. Mod **kube-prometheus-stack** to use `EndpointSlice`s for k8s components running as systemd services (eliminates warnings during Helm install)
5. Add tls support to **nginx-gateway-fabric** (equivalency with istio)
6. Add configurable cluster ingress domains (supports multi-cluster testing)
7. Update **ociregistry** - make `HTTPRoute` optional if only serving in-cluster, add configurable persistence via `config.yaml`
8. Remove `hostsfile-server`, replace with `dtkhostsync`. Remove `kubernetes-dashboard` and `external-dns` from `config.yaml`
9. Add CoreDNS support for cluster dns name rewrite - provides in-cluster name resolution of cluster domain (suports mock-oauth2-server)
10. Implement `dtkhostsync-notify` for automatic `/etc/hosts` update on cluster create / up / down
11. Implement cluster CA generation to support 1-way TLS and mTLS in `HTTPRoute`s (makes desktop-kubernetes simulate the corp environment)
12. Use cert-manager for `Gateway` cert management
13. Addons: calico v3.33.1, cilium 1.20.5, coredns 1.50.8, external-dns 1.24.0, kube-prometheus-stack 94.5.0, nginx-gateway-fabric 2.9.1, ociregistry 2.3.0
14. Gateway namespace configurable vs hard-coded in all addons that create HTTPRoutes - based on the selected Gateway controller (istio, or nginx-gateway-fabric)
16. Add [istio](https://artifacthub.io/packages/search?ts_query_web=istio-official&sort=relevance&page=1) and [mock-oauth2-server](https://github.com/navikt/mock-oauth2-server) add-ons
16. Alma 10.3
17. Disable swap when creating the OS (must have broken in prior kickstart mods)

## 10-Nov-2026
Commit: `488b230`

1. calico `v3.33.0`, cert-manager `v1.21.3`, cilium `1.20.4`, coredns `1.50.4`, external-dns `1.23.0`, headlamp `0.46.0`, kube-prometheus-stack `93.1.2`, nginx-gateway-fabric `2.8.1`, gateway api CRDs `1.7.0`, ociregistry `2.1.0`

## 21-Sep-2026
Commit: `5b09edd`

1. calico `v3.32.2`, cilium `1.20.2`, coredns `1.47.1`, external-dns `1.22.0`, headlamp `0.45.0`, kube-prometheus-stack `91.4.1`, metrics-server `3.14.0`, nginx-gateway-fabric `2.7.2`, gateway api CRDs `1.6.2`, ociregistry `1.20.0`, openebs `4.6.0`

## 14-Aug-2025
Commit: `4b4ab41`

1. kubernetes `v1.36.2`, cni plugins `v1.9.1`, containerd `2.3.4`, etcd `v3.7.1`, runc `v1.5.1`, calico `v3.32.`1, cert-manager `v1.21.1`, cilium `1.19.6`, coredns `1.47.0`, headlamp `0.44.0`, kube-prometheus-stack `88.3.0`, metrics-server `3.13.1`, nginx-gateway-fabric `2.6.7`, ociregistry `1.16.0`, openebs `4.5.

## 14-Sep-2026
Tag: `v1.37.0`

1. Certfied kubernetes 1.37.0

## 07-Sep-2026
Commit: `b3e0d0b`

1. Kubernetes `1.37.0`, containerd `2.3.5`, Alma `10.2`

## 14-Aug-2025
Commit: `4b4ab41`

1. kubernetes `v1.36.2`, cni plugins `v1.9.1`, containerd `2.3.4`, etcd `v3.7.1`, runc `v1.5.1`, calico `v3.32.`1, cert-manager `v1.21.1`, cilium `1.19.6`, coredns `1.47.0`, headlamp `0.44.0`, kube-prometheus-stack `88.3.0`, metrics-server `3.13.1`, nginx-gateway-fabric `2.6.7`, ociregistry `1.16.0`, openebs `4.5.1`, vcluster `0.36.1`

## 31-May-2026
Commit: `8dc9101`

1. Add a `k8.cluster-name` to the config yaml, and generate all cluster-specific files to a subdirectory under `generated` matching that name. Except the keypair files (`id_ed25519` and `id_ed25519.pub`.) These go under `generated/ssh/` and will be shared by all VMs and clusters. **This is a breaking change.** You'll need to move these from their prior location `generated/kickstart/`. And you'll need to move all the files under `generated` for any existing cluster. E.g. given a cluster name `foobar` then:
   ```
   generated
   ├── foobar
   │   ├── cert
   │   ├── hostonly-netcfg
   │   ├── iso
   │   ├── kickstart
   │   └── kubeconfig
   └── ssh
   ```

## 24-May-2026
Tag: `v1.36.1-uncertified`

1. Kubernetes `1.36.1`, crictl `c1.36.0`
2. Support Alma 10.1 as the default

## 17-May-2026
Commit: `35a2414`

1. Update add-ons: calico `v3.32.0`, cert-manager `v1.20.2`, cilium `1.19.4`, external-dns `1.21.1`, headlamp `0.42.0`, kube-prometheus-stack `85.1.2`, nginx-gateway-fabric `2.6.0`, ociregistry `1.13.0`.

## 12-May-2026
Commit: `f9faeb2`

1. Containerd `2.3.0`

## 26-Mar-2026
Commit: `5352bc1`

1. Vcluster addon deprecated for now
2. Add administrative script to get latest chart versions (mostly works)
3. Update add-ons: vcluster `0.33.0`, ociregistry `1.12.6`, Gateway API CRDs version `1.5.1`, kube-prometheus-stack `82.14.0`, headlamp `0.40.1`, external-dns `1.20.0`, cilium `1.19.2`, cert-manager `v1.20.0`, calico `v3.31.4`
4. Doc updates, including current versions
5. Add deprecation/dependency comments to `config.yaml`
6. Version `1.35.2` (Kubernetes `1.35.2`)
7. Headlamp HTTPRoute handles `/headlamp` and `/headlamp/`
8. Better cli version display

## 20-Feb-2026
Commit: `2df3a70`

1. Kubernetes `v1.35.1`, etcd `v3.6.8`
2. Update add-ons: cert-manager `v1.19.3`, cilium `1.19.1`, coredns `1.45.2`, kube-prometheus-stack `82.2.0`, nginx-gateway-fabric `2.4.2`, ociregistry `1.12.4`

## 15-Feb-2026
Commit: `bb44371`

1. Add `headlamp` and `nginx-gateway-fabric` add-ons. Deprecate `kubernetes-dashboard` and `ingress-nginx` (no longer supported upstream)
2. Helm CLI to `4.1.1` or _media type vnd.cncf.helm.chart.provenance.v1.prov not allowed_ helm error on some `oci://` helm pulls
3. Support `oci://` scheme for helm add-on installs
4. Clean up conformance config to only the items needed for the test. Other minor conformance clean-ups
5. Standardize chart version variable naming
6. Add `nfs-subdir-external-provisioner` add-on (for RWX testing)
7. Standardize `containerd` address
8. Template VM name to `alma9.7`
9. Configure `kube-prometheus` to support all namespaces
10. Add key usage and basic constraints to cluster CA
11. Update docs to reflect `v1.35.0` is certified
12. Various minor documentation cleanups

## 24-Dec-2025
Tag: `v1.35.0`

1. Passes conformance.

## 23-Dec-2025
Tag: `v1.35.0-uncertified`

1. Update add-ons: calico `v3.31.3`, cert-manager `v1.19.2`, cilium `1.18.5`, coredns `1.45.0`, ingress-nginx `4.14.1`, kube-prometheus-stack `80.6.0`, kubernetes-dashboard `7.14.0`, metrics-server `3.13.0`, openebs `4.4.0`, vcluster `0.30.4`
2. Include add-ons in output of `verify` command
3. Kubernetes `v1.35.0`, cni plugins `v1.9.0`, crictl `v1.35.0`, etcd `v3.6.7`, runc `v1.4.0`
4. Make all add-on helm installs consistent

## 12-Dec-2025
Tag: `v1.34.1-2`

1. Update Alma from 9.6 to 9.7
2. Update containerd toml to 2.1.4 default
3. Source code documentation consistency
4. Fix static token missing from containerized kube-apiserver
5. Replace qemu-img with virsh blockresize
6. Handle vbox not fully installed (e.g. after Ubunutu upgrade)
7. MKDocs doc cleanups
8. Correct main README for new command line structure

## 20-Oct-2025
Tag: `v1.34.1-1`

1. Re-designed the command line. Not compatible with prior versions. (Retain `dtk-deprecated` for now.)

## 02-Oct-2025
Commit: `a075273`

1. Replace call to deprecated `get componentstatuses`
1. Add elasped time to message when cluster provisioning completes.

---
## 28-Sep-2025
Commit: `e1e9771`

1. Implement External DNS Webhook to manage /etc/hosts so Ingresses can accessed by host name.
1. Change `config.yaml` to use an `enabled` flag rather than commenting configuration out
1. Update `.gitignore` - remove sonobuoy (not used any more) and add ability to ignore multiple configs

---
## 27-Sep-2025
Commit: `ba8e110`

1. Added documentation, published via GitHub pages to https://aceeric.github.io/desktop-kubernetes.

---
## 19-Sep-2025
Commit: `84b73db`

1. Kubernetes 1.34.1, etcd v3.6.5, crictl v1.34.0, runc v1.3.1, cni plugins v1.8.0, containerd 2.1.4.

---

## 26-July-2025
Commit: `85b2626`

1. Update check-compatibility script to reflect version that were updated as part of Ubuntu upgrade to 24.04.2 LTS.

---

## 02-July-2025
Commit: `7f6d561f`

1. Update README to reflect current 1.33.1 is formally certified.

---

## 28-June-2025
Commit: `4ddd2e63`

1. Corrected an omission in the prior commit: Re-add ` annotations-risk-level: Critical` to Nginx so it will accept the Kubernetes Dashboard bearer token as a snippet.

---

## 25-June-2025
Commit: `132e3f62` to `12c78912` (inclusive)

1. Kubernetes Dashboard: Expose via Ingress. Pass static admin token in auth header to bypass login. Note - The ingress needs a host so I went with host `dtk.io` which unfortunately at present requires hand-editing `/etc/hosts`. (I don't have a DNS solution yet to make newly provisioned clusters DNS-addressable.)
2. Ingress-Nginx: Allow snippet annotations by default.
3. Cert-Manager: Create a `ClusterIssuer`.

---

## 22-June-2025
Commit: `cceb1762`

1. Alma to 9.6

---

## 03-June-2025
Tag: `v1.33.1`

1. Kubernetes 1.33.1 passes conformance using Hydrophone v0.7.0

---

## 26-May-2025
Commit: `87afc243`

1. Addons: Calico 3.30.0

---

## 26-May-2025
Commit: `c538b600`

1. Addons: Cilium 1.17.4

---

## 25-May-2025
Commit: `04428cee`

1. Addons: coredns 1.42.1, ingress-nginx 4.12.2, kube-prometheus-stack 72.6.2, kubernetes-dashboard 7.12.0, metrics-server 3.12.2, openebs 4.2.0

---

## 25-May-2025
Commit: `a1699e16`

1. Kubernetes v1.33.1, runc v1.3.0, etcd v3.6.0, crictl v1.33.0, containerd 2.1.1, cni plugins v1.7.1

---

## 24-May-2025
Commit: `e7faa4e4`

1. Renamed `master` branch to `main`
2. Support both Alma 8.10 and Alma 9.5
3. Configure Alma 9.5 as the default
