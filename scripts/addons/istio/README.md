# Istio

This add-on installs Istio from the `istio-official` Helm charts, the same two charts a typical site uses:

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

Port 8443 is for endpoints that clients without a certificate must reach: on
desktop-kubernetes, the `mock-oauth2-server` IdP, which kube-term's front calls
from inside the cluster. It exists in `1way` too, so URLs on it don't change
when you switch to `mtls`. See "TLS" below.

Like the `nginx-gateway-fabric` add-on, the gateway proxy runs on the
**controller node** and binds the listeners' ports (80, 443, 8443) as **host
ports** there, behind a `ClusterIP` Service. To reach your workloads, you go
through the control plane node.

The add-on installs the Gateway API CRDs (`v1.7.0`, standard channel) if they
aren't already present. Istio `1.30.9` is built against Gateway API `v1.5.1`,
which already has the Gateway-level client certificate validation `mtls` uses
(checked in Istio's source).

## Configuration

In `config.yaml`, replace the `nginx-gateway-fabric` entry (the two add-ons both
want host ports 80 on the controller, so enable only one):

```yaml
  - name: istio
    enabled: true
    tls: none     # optional: none (default), 1way or mtls
  - name: cert-manager
    enabled: true # required with tls: 1way or mtls; must come BEFORE istio
```

The `Gateway`, its proxy and its TLS Secret are always in namespace
`istio-ingress`. Routes elsewhere reference the Gateway as `name: dtk-gateway`,
`namespace: istio-ingress`. (Add-ons that attach routes, such as headlamp and
mock-oauth2-server, have their own `gateway-namespace` setting, because they
also work with the nginx-gateway-fabric add-on's Gateway.)

**`tls: 1way` and `tls: mtls` need the `cert-manager` add-on**, which provides
the CA that issues the gateway's certificates (see "TLS" below). Add-ons install
in `config.yaml` order, so list `cert-manager` before `istio`. With TLS on, the
installer stops with an error if `cert-manager` isn't enabled in `config.yaml`,
or if its ClusterIssuer `dtk-ca-issuer` doesn't exist or isn't Ready.

`tls` selects `gateway-none.yaml`, `gateway-1way.yaml` or `gateway-mtls.yaml`.
To change it on a running cluster, edit `config.yaml` and install the add-on
again (`./dtk install-addon istio`; the installer is safe to rerun); it
re-applies the Gateway, and `kubectl apply` removes listeners the new mode
doesn't have. Workloads with routes must match the mode: a route to
listener `https` isn't accepted under `tls: none`.

## Switching an existing cluster from nginx-gateway-fabric

Remove NGF (frees host port 80 on the controller):

```shell
helm -n nginx-gateway uninstall nginx-gateway-fabric
kubectl delete namespace nginx-gateway
```

Install this add-on:

```shell
./dtk install-addon istio
```

Re-point routes that referenced nginx-gateway/dtk-gateway:

```shell
kubectl get httproute -A -o json | jq -r '.items[]
  | select(any(.spec.parentRefs[]; .namespace == "nginx-gateway"))
  | "\(.metadata.namespace)/\(.metadata.name)"'
```

The Gateway API CRDs stay in place when NGF is uninstalled (the NGF add-on
applied them with `kubectl`, not Helm), so step 2 finds them and skips that
step.

For each route listed in step 3, change `parentRefs[].namespace` from
`nginx-gateway` to `istio-ingress`. For routes installed by Helm, change the
chart values too, or the next `helm upgrade` puts the old reference back:

- **headlamp**: `scripts/addons/headlamp/values.yaml`, `httpRoute.parentRefs[0].namespace`, then `./dtk install-addon headlamp`.
- **anything else** (e.g. your own apps): edit and re-apply the route.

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

Same as the NGF add-on's example, with the route pointing at this Gateway:

```shell
kubectl apply -f scripts/addons/istio/example.yaml
```

With `/etc/hosts` mapping the controller node to `dtk.io`:

```shell
curl dtk.io/gw-test                                                 # hello, world (every mode)
curl --cacert generated/dtk-ca/ca.crt https://dtk.io/gw-test        # hello, world (tls: 1way)
```

The route names no `sectionName`, so it attaches to every listener the mode
has. For `tls: mtls`, see "Your client certificate in Firefox" below.

Gateway access logs (enabled by `meshConfig.accessLogFile` in `values-istiod.yaml`):

```shell
kubectl -n istio-ingress logs deploy/dtk-gateway-istio
```

## How it works

When a `Gateway` with `gatewayClassName: istio` appears, istiod generates a
Deployment, Service and ServiceAccount named `dtk-gateway-istio` in the
Gateway's namespace, running Envoy. The Gateway's
`spec.infrastructure.parametersRef` points at the ConfigMap
`dtk-gateway-options` (in `gateway-<tls>.yaml`), whose `deployment` and
`service` keys istiod applies to those generated objects as strategic merge
patches:

| Overlay | Why |
|---------|-----|
| `nodeSelector: node-role.kubernetes.io/controller: ""` | Run the proxy on the controller node, as NGF does |
| `hostPort: 80` (and `443`, `8443` with TLS) on the `istio-proxy` container | Bind the node's ports. Istio's template already sets the `net.ipv4.ip_unprivileged_port_start=0` sysctl, so Envoy can bind them as non-root. |
| `strategy.rollingUpdate: maxSurge 0, maxUnavailable 1` | With one replica pinned to one node holding the host ports, the default rolling update would start a new pod that can never schedule. This stops the old pod first. |
| Service `type: ClusterIP` | No LoadBalancer on a desktop cluster |

This ConfigMap is Istio's supported way to customize generated gateways. The
older `networking.istio.io/service-type` annotation still works, but Istio flags
it as deprecated in the Gateway's status.

istiod would also create the `istio` GatewayClass by itself if it were missing.
It never modifies an existing one, so creating it here is harmless and makes the
add-on explicit.

## Notes

### TLS

Everything chains to the desktop-kubernetes ingress CA, which `dtk` creates at
distro scope. The gateway's certificate is issued in the cluster by the
`cert-manager` add-on's ClusterIssuer `dtk-ca-issuer`; the CA and your
browser's client certificate are files `dtk` keeps:

| What | Where | Notes |
|------|-------|-------|
| The CA | `generated/dtk-ca/ca.crt`, `ca.key` | Created by `dtk` itself (`scripts/dtk/ingress-tls`, run on every `dtk` command) when missing, then reused by every cluster and every rebuild: import `ca.crt` into your browser once. ECDSA P-256, 10 years, "dtk.io gateway CA". In-cluster: Secret `cert-manager/dtk-root-secret` behind ClusterIssuer `dtk-ca-issuer`, and ConfigMap `kube-public/dtk-ca` (see the cert-manager add-on). |
| The https listeners' certificate | Secret `istio-ingress/dtk-gateway-tls`, from Certificate `dtk-gateway-tls` (`certificate-gateway.yaml`) | For `dtk.io`, `*.dtk.io`, the controller's host name and its IP. cert-manager renews it (90-day lifetime); Istio picks up the new Secret without restarting anything. |
| The client CA (`mtls` only) | ConfigMap `istio-ingress/dtk-ca` | The CA the gateway's certificate chains to, taken from the `ca.crt` cert-manager stores in `dtk-gateway-tls`. Referenced by the Gateway's `spec.tls.frontend`. |
| Your browser's client certificate (`mtls` only) | `generated/dtk-ca/client/dtk-user.p12`, password `dtk` (also `dtk-user.crt`, `dtk-user.key`) | Created by `dtk` alongside the CA (`scripts/dtk/ingress-tls`): `CN=dtk-user`, client use only, 10 years. Recreated only if a file is missing or the CA changed. It works with every cluster's gateway, so one import lasts. |

The installer waits for the gateway's Certificate to be Ready before using it,
and retries applying it for up to a minute: right after the cert-manager add-on
finishes, its admission webhook can briefly reject new objects.

The Certificate owns `dtk-gateway-tls`, so to use a certificate of your own,
give it another Secret name (and change the listeners).

### How mtls is configured

`gateway-mtls.yaml` uses the Gateway API's own client certificate validation,
`spec.tls.frontend`, which Istio turns into Envoy's `MUTUAL` TLS mode:

```yaml
spec:
  tls:
    frontend:
      default:                   # every HTTPS port...
        validation:
          caCertificateRefs:
          - {group: "", kind: ConfigMap, name: dtk-ca}
      perPort:
      - port: 8443               # ...except 8443
        tls: {}
```

The gateway refuses the TLS handshake on port 443 without a valid client
certificate, before any route is chosen, so every route on 443 is covered
(kube-term, headlamp, the IdP's 443 URLs). Gateway API puts this on the
Gateway per port, not per listener or host name, on purpose: browsers may
reuse one connection for several host names covered by the same certificate,
which would get around a per-host-name requirement. Different ports never
share a connection, which is why the exemption is a separate port.

### Trusting the CA in Firefox

Settings → Privacy & Security → Certificates → View Certificates → Authorities →
Import, choose `generated/dtk-ca/ca.crt`, and tick "Trust this CA to identify
websites". Then `https://dtk.io/...` loads without a warning. To undo, delete
"dtk.io gateway CA" (under "desktop-kubernetes") from the same list.

### Your client certificate in Firefox (mtls)

Same dialog, tab **Your Certificates** → Import, choose
`generated/dtk-ca/client/dtk-user.p12`, password `dtk`. On the next visit to
`https://dtk.io/...`, Firefox asks which certificate to present; pick
"dtk-user" and tick "Remember this decision" if you like. Re-import only when
`dtk` reports a new `.p12` (after the CA or the client files were deleted).
Without it, port 443 fails with a TLS error (Firefox:
`SSL_ERROR_HANDSHAKE_FAILURE_ALERT` or similar), not an HTTP error page. To
check from a shell:

```shell
curl --cacert generated/dtk-ca/ca.crt https://dtk.io/gw-test             # fails: no client certificate
curl --cacert generated/dtk-ca/ca.crt --cert-type P12 \
     --cert generated/dtk-ca/client/dtk-user.p12:dtk https://dtk.io/gw-test   # hello, world
curl --cacert generated/dtk-ca/ca.crt https://dtk.io:8443/gw-test        # hello, world
```

### dtk.io inside the cluster

`dtk.io` normally exists only in your desktop's `/etc/hosts`. The installer
writes ConfigMap `kube-system/coredns-custom` with a CoreDNS rewrite, so inside
the cluster `dtk.io` resolves to the gateway's Service and pods reach
`http(s)://dtk.io/...` exactly as browsers do (an OIDC client needs this: the
issuer URL must be identical everywhere). The `coredns` add-on imports
`/etc/coredns/custom/*.override` from that optional ConfigMap; the `coredns`
ConfigMap itself stays owned by Helm. Check from any pod. The getent command
should return the ClusterIP of dtk-gateway-istio:

```shell
getent hosts dtk.io
```

### Pod Security

Host ports aren't allowed by the `baseline` or `restricted` Pod Security levels,
so don't label the gateway namespace with either.

### Sidecars

This add-on is for the Gateway only; no namespace is labeled for sidecar
injection. If you enable sidecars later: Cilium's kube-proxy replacement (as
configured by the `cilium` add-on) resolves Services in the socket layer, before
traffic reaches the sidecar. Istio's guidance is to set Cilium's
`socketLB.hostNamespaceOnly: true`.

### istiod resources

Pod resources are reduced from the chart defaults (500m CPU / 2Gi memory
requested, with an HPA) to 100m / 256Mi with a 1Gi limit and no HPA.
