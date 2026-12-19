# Istio

This add-on installs Istio from the `istio-official` Helm charts, the same two
charts a typical site uses:

| Release      | Chart                   | Namespace      |
|--------------|-------------------------|----------------|
| `istio-base` | `istio-official/base`   | `istio-system` |
| `istiod`     | `istio-official/istiod` | `istio-system` |

It then creates a `GatewayClass` called `istio` and one `Gateway` called
`dtk-gateway` for all cluster workloads. Its listeners depend on the `tls`
setting (see "Configuration"); every listener accepts routes from all
namespaces:

| Listener | Port | `tls: none` | `tls: 1way` | `tls: mtls` |
|----------|------|-------------|-------------|-------------|
| `http`   | 80   | yes | yes | yes |
| `https`  | 443  | | TLS terminated with a certificate from the desktop-kubernetes CA | the same, and **the client must present a certificate from that CA** |
| `https-no-client-cert` | 8443 | | same as `https` | TLS without a client certificate |

Port 8443 is for endpoints that clients without a certificate will access. It
allows clients to switch between 1-way and mTLS for testing while keeping the
same URL because it ignores client certs even when `tls: mtls` is the setting.

Like the `nginx-gateway-fabric` add-on, the gateway proxy runs on the
**controller node** and binds the listeners' ports (80, 443, 8443) as **host
ports** there, behind a `ClusterIP` Service. To reach your workloads externally
to the cluster, you go through the control plane node.

The add-on installs the Gateway API CRDs if they aren't already present.

The optional TLS functionality in the addon simulates a corporate PKI
environment: a PKI-office-issued certificate loaded in your browser, a CA
trusted at the OS level, and corporate services presenting CA-signed NPE
certificates that your browser expects and would otherwise complain about. Full
TLS support allows testing common on-site use cases.

## Configuration

In `config.yaml`, set `nginx-gateway-fabric.enabled=false`: the two add-ons both
bind the controller's host ports and own the in-cluster DNS rewrite of the
ingress domain, so each refuses to install while the other is enabled:

```yaml
  - name: cert-manager
    enabled: true # required with tls: 1way or mtls; before istio
  - name: istio
    enabled: true
    tls: none     # optional: none (default), 1way or mtls
```

The `Gateway`, its proxy and its TLS Secret are installed in namespace
`istio-ingress`. Routes elsewhere reference the Gateway as `name: dtk-gateway`,
`namespace: istio-ingress`. (Add-ons that attach routes, such as headlamp and
mock-oauth2-server, use the Gateway of whichever gateway add-on is enabled.)

**`tls: 1way` and `tls: mtls` need the `cert-manager` add-on**, which provides
the CA that issues the gateway's certificates (see "TLS" below). Add-ons install
in `config.yaml` order, so list `cert-manager` before `istio`. With TLS on, the
installer stops with an error if `cert-manager` isn't enabled in `config.yaml`,
or if its ClusterIssuer `dtk-ca-issuer` doesn't exist or isn't Ready.

`tls` selects `gateway-none.yaml`, `gateway-1way.yaml` or `gateway-mtls.yaml`.
To change it on a running cluster, edit `config.yaml` and install the add-on
again (`./dtk install-addon istio`; the installer is safe to rerun); it
re-applies the Gateway, and `kubectl apply` removes listeners the new mode
doesn't have. Workloads with routes must match the mode: a route to listener
`https` isn't accepted under `tls: none`.

## Switching an existing cluster from nginx-gateway-fabric

1 - Remove NGF (frees host port 80 on the controller):

```shell
helm -n nginx-gateway uninstall nginx-gateway-fabric
kubectl delete namespace nginx-gateway
```

2 - In the config.yaml you created the cluster with, disable
`nginx-gateway-fabric` and enable `istio`, then install this add-on:

```shell
./dtk install-addon istio
```

3 - Re-point routes that referenced nginx-gateway/dtk-gateway: re-install the
add-ons that create them (e.g. `./dtk install-addon headlamp`); they now attach
to `istio-ingress/dtk-gateway`.

The Gateway API CRDs stay in place when NGF is uninstalled (the NGF add-on
applied them with `kubectl`, not Helm), so step 2 finds them and skips that
step.

## Verifying the add-on

```shell
kubectl -n istio-system get po
kubectl -n istio-ingress get gateway,po,svc -owide
```

Expected:

- `istiod-...` running in `istio-system`
- Gateway `dtk-gateway` with `PROGRAMMED=True`
- a `dtk-gateway-istio-...` pod running **on the controller node**
- Service `dtk-gateway-istio` of type `ClusterIP`

Check the listeners resolved their references (the https listeners need the
TLS Secret):

```shell
kubectl -n istio-ingress get gateway dtk-gateway \
  -o jsonpath='{range .status.listeners[*]}{.name}{": "}{range .conditions[*]}{.type}={.status}{" "}{end}{"\n"}{end}'
```

### Example workload

```shell
kubectl apply -f scripts/addons/istio/example.yaml
```

The examples use `dtk.io`, the default `k8s.ingress-domain`: substitute your
cluster's. With `/etc/hosts` mapping the controller node to `dtk.io`:

```shell
curl dtk.io/gw-test                                                 # hello, world (every mode)
curl --cacert generated/dtk-ca/ca.crt https://dtk.io/gw-test        # hello, world (tls: 1way)
```

The route names no `sectionName`, so it attaches to every listener the mode has.
For `tls: mtls`, see "Your client certificate in Firefox" below.

Gateway access logs (enabled by `meshConfig.accessLogFile` in `values-istiod.yaml`):

```shell
kubectl -n istio-ingress logs deploy/dtk-gateway-istio
```

## How it works

When a `Gateway` with `gatewayClassName: istio` appears, istiod generates a
Deployment, Service and ServiceAccount named `dtk-gateway-istio` in the
Gateway's namespace, running Envoy. The Gateway's
`spec.infrastructure.parametersRef` points at the ConfigMap
`dtk-gateway-options`.

There are three manifests in this directory that build that ConfigMap in
accordance with the `tls` setting:

  - **gateway-1way.yaml**: One-way TLS
  - **gateway-mtls.yaml**: mTLS
  - **gateway-none.yaml**: Plain HTTP

Eacho ConfigMap variant has keys that istiod applies to those generated objects
(Deployment, Service and ServiceAccount) as strategic merge patches:

| Patch | Effect |
|-------|--------|
| `nodeSelector: node-role.kubernetes.io/controller: ""` | Runs the proxy on the controller node |
| `hostPort: 80` (and `443`, `8443` with TLS) on the `istio-proxy` container | Bind the node's ports. Istio's template already sets the `net.ipv4.ip_unprivileged_port_start=0` sysctl, so Envoy can bind them as non-root. |
| `strategy.rollingUpdate: maxSurge 0, maxUnavailable 1` | With one replica pinned to one node holding the host ports, the default rolling update would start a new pod that can never schedule. This stops the old pod first. |
| Service `type: ClusterIP` | No LoadBalancer on a desktop cluster |

This ConfigMap is Istio's supported way to customize generated gateways. The
older `networking.istio.io/service-type` annotation still works, but is
deprecated.

istiod would also create the `istio` GatewayClass by itself if it were missing
but the install script creates it first and so istio doesn't modify it. Creating
it here is harmless and makes the add-on explicit.

## TLS

Everything chains to the desktop-kubernetes ingress CA, which `dtk` creates at
distro scope. The gateway's certificate is issued in the cluster by the
`cert-manager` add-on's `ClusterIssuer` `dtk-ca-issuer`; the CA and your
browser's client certificate are files the `dtk` CLI manages:

| What | Where | Notes |
|------|-------|-------|
| The CA | `generated/dtk-ca/ca.crt`, `ca.key` | Created by `dtk` itself (`scripts/dtk/ingress-tls`, run on every `dtk` command) when missing, then reused by every cluster and every rebuild: import `ca.crt` into your browser to verify certs presented by cluster workloads. ECDSA P-256, 10 years, "desktop-kubernetes gateway CA" ("dtk.io gateway CA" if an earlier `dtk` created it). In-cluster: Secret `cert-manager/dtk-root-secret` behind ClusterIssuer `dtk-ca-issuer`, and ConfigMap `kube-public/dtk-ca` (see the cert-manager add-on). |
| The https listeners' certificate | Secret `istio-ingress/dtk-gateway-tls`, from Certificate `dtk-gateway-tls` (`scripts/addons/helpers/certificate-gateway-template.yaml`, shared with the `nginx-gateway-fabric` add-on) | For the ingress domain and the names under it (`k8s.ingress-domain`, e.g. `dtk.io`, `*.dtk.io`), the controller's host name and its IP. cert-manager renews it (90-day lifetime); Istio picks up the new Secret without restarting anything. |
| The client CA (`mtls` only) | ConfigMap `istio-ingress/dtk-ca` | The CA the gateway's certificate chains to, taken from the `ca.crt` cert-manager stores in `dtk-gateway-tls`. Referenced by the Gateway's `spec.tls.frontend`. |
| Your browser's client certificate (`mtls` only) | `generated/dtk-ca/client/dtk-user.p12`, password `dtk` (also `dtk-user.crt`, `dtk-user.key`) | Created by `dtk` alongside the CA (`scripts/dtk/ingress-tls`): `CN=dtk-user`, client use only, 10 years. Recreated only if a file is missing or the CA changed. It works with every cluster's gateway, so one import lasts. |

The installer waits for the gateway's Certificate to be Ready before using it,
and retries applying it for up to a minute: right after the cert-manager add-on
finishes, its admission webhook can briefly reject new objects.

The Certificate binds to secret `dtk-gateway-tls`, so to use a certificate of
your own, give it another Secret name (and change the listeners).

### How mtls is configured

Manifest `gateway-mtls.yaml` uses the Gateway API's own client certificate
validation - `spec.tls.frontend` - which Istio turns into Envoy's `MUTUAL` TLS
mode:

```yaml
spec:
  tls:
    frontend:
      default:                   # every HTTPS port...
        validation:
          caCertificateRefs:
          - group: ""
            kind: ConfigMap
            name: dtk-ca
      perPort:
      - port: 8443               # ...except 8443
        tls: {}
```

The gateway refuses the TLS handshake on port 443 without a valid client
certificate, before any route is chosen. Gateway API puts this on the Gateway
per port, not per listener or host name, on purpose: browsers may reuse one
connection for several host names covered by the same certificate, which would
get around a per-host-name requirement. Different ports never share a
connection, which is why the exemption is a separate port.

## Trusting the CA in Firefox

Settings → Privacy & Security → Certificates → View Certificates → Authorities →
Import, choose `generated/dtk-ca/ca.crt`, and tick "Trust this CA to identify
websites". Then `https://dtk.io/...` loads without a warning. To undo, delete
"desktop-kubernetes gateway CA" (under "desktop-kubernetes") from the same
list. A CA created by an earlier version of `dtk` is named "dtk.io gateway CA";
it works the same, for any ingress domain.

## Your client certificate in Firefox (mtls)

In the same dialog, tab **Your Certificates** navigate to → Import, choose
`generated/dtk-ca/client/dtk-user.p12`, and enter password `dtk`. On the next
visit to `https://dtk.io/...`, Firefox asks which certificate to present; pick
"dtk-user" and tick "Remember this decision" if you like. Re-import only when
`dtk` reports a new `.p12` (after the CA or the client files were deleted).
Without it, port 443 fails with a TLS error (Firefox:
`SSL_ERROR_HANDSHAKE_FAILURE_ALERT` or similar), not an HTTP error page. To
check from a shell:

```shell
curl --cacert generated/dtk-ca/ca.crt https://dtk.io/gw-test                  # fails: no client certificate

curl --cacert generated/dtk-ca/ca.crt --cert-type P12 \
     --cert generated/dtk-ca/client/dtk-user.p12:dtk https://dtk.io/gw-test   # hello, world

curl --cacert generated/dtk-ca/ca.crt https://dtk.io:8443/gw-test             # hello, world
```

## The ingress domain inside the cluster

The ingress domain (`k8s.ingress-domain`, e.g. `dtk.io`) normally exists only
in your desktop's `/etc/hosts`. The installer writes ConfigMap
`kube-system/coredns-custom` with a CoreDNS rewrite, so inside the cluster
`dtk.io` and every name under it (e.g. `ociregistry.dtk.io`) resolve to the
gateway's Service, and pods reach `http(s)://dtk.io/...` exactly as browsers
do:

```
rewrite stop {
  name regex ^(.+\.)?dtk\.io\.$ dtk-gateway-istio.istio-ingress.svc.cluster.local. answer auto
}
```

`answer auto` puts the name that was asked for back in the answer. The `coredns` add-on imports
`/etc/coredns/custom/*.override` from that optional ConfigMap; the `coredns`
ConfigMap itself stays owned by Helm. Check from any pod. The getent command
should return the ClusterIP of dtk-gateway-istio:

```shell
getent hosts dtk.io
getent hosts ociregistry.dtk.io
```

## Pod Security

Host ports aren't allowed by the `baseline` or `restricted` Pod Security levels,
so don't label the gateway namespace with either.

## Sidecars

This add-on is for the Gateway only; no namespace is labeled for sidecar
injection. If you enable sidecars later: Cilium's kube-proxy replacement (as
configured by the `cilium` add-on) resolves Services in the socket layer, before
traffic reaches the sidecar. Istio's guidance is to set Cilium's
`socketLB.hostNamespaceOnly: true`.

## istiod resources

Pod resources are reduced from the chart defaults (500m CPU / 2Gi memory
requested, with an HPA) to 100m / 256Mi with a 1Gi limit and no HPA.
