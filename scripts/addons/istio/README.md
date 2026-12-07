# Istio

This add-on installs Istio from the `istio-official` Helm charts, the same two charts a typical site uses:

| Release      | Chart                   | Namespace      |
|--------------|-------------------------|----------------|
| `istio-base` | `istio-official/base`   | `istio-system` |
| `istiod`     | `istio-official/istiod` | `istio-system` |

It then creates a `GatewayClass` called `istio` and one `Gateway` called
`dtk-gateway` for all cluster workloads, with two listeners:

| Listener | Port | Notes |
|----------|------|-------|
| `http`   | 80   | Routes from all namespaces |
| `https`  | 443  | Routes from all namespaces; TLS terminated with a certificate from a private CA (see below) |

Like the `nginx-gateway-fabric` add-on, the gateway proxy runs on the
**controller node** and binds **host ports 80 and 443** there, behind a
`ClusterIP` Service. To reach your workloads, you go through the control plane
node.

The add-on installs the Gateway API CRDs (`v1.7.0`, standard channel) if they
aren't already present. Istio `1.32.1` is built against that same Gateway API
version.

## Configuration

In `config.yaml`, replace the `nginx-gateway-fabric` entry (the two add-ons both
want host ports 80 on the controller, so enable only one):

```yaml
  - name: istio
    enabled: true
    gateway-namespace: istio-ingress   # optional; this is the default
```

`gateway-namespace` is where the `Gateway`, its proxy and its TLS Secret live.
Routes elsewhere reference the Gateway as `name: dtk-gateway` with `namespace:
<gateway-namespace>`.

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

Check both listeners resolved their references (the https listener needs the TLS
Secret):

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
curl dtk.io/gw-test                                                 # hello, world
curl --cacert generated/dtk-ca/ca.crt https://dtk.io/gw-test        # hello, world
```

Gateway access logs (enabled by `meshConfig.accessLogFile` in `values-istiod.yaml`):

```shell
kubectl -n istio-ingress logs deploy/dtk-gateway-istio
```

## How it works

When a `Gateway` with `gatewayClassName: istio` appears, istiod generates a
Deployment, Service and ServiceAccount named `dtk-gateway-istio` in the
Gateway's namespace, running Envoy. The Gateway's
`spec.infrastructure.parametersRef` points at the ConfigMap
`dtk-gateway-options` (in `gateway-template.yaml`), whose `deployment` and
`service` keys istiod applies to those generated objects as strategic merge
patches:

| Overlay | Why |
|---------|-----|
| `nodeSelector: node-role.kubernetes.io/controller: ""` | Run the proxy on the controller node, as NGF does |
| `hostPort: 80` / `hostPort: 443` on the `istio-proxy` container | Bind the node's ports 80 and 443. Istio's template already sets the `net.ipv4.ip_unprivileged_port_start=0` sysctl, so Envoy can bind them as non-root. |
| `strategy.rollingUpdate: maxSurge 0, maxUnavailable 1` | With one replica pinned to one node holding the host ports, the default rolling update would start a new pod that can never schedule. This stops the old pod first. |
| Service `type: ClusterIP` | No LoadBalancer on a desktop cluster |

This ConfigMap is Istio's supported way to customize generated gateways. The
older `networking.istio.io/service-type` annotation still works, but Istio flags
it as deprecated in the Gateway's status.

istiod would also create the `istio` GatewayClass by itself if it were missing.
It never modifies an existing one, so creating it here is harmless and makes the
add-on explicit.

## Notes

### TLS certificate

The installer invokes script `gen-certs` which uses `openssl` to generate two
objects used for TLS termination in the generated Gateway:

| File | Purpose |
|------|---------|
| `generated/dtk-ca/ca.crt`, `ca.key` | A private CA, "dtk.io gateway CA" (ECDSA P-256, 10 years). Created once and shared by all your clusters, so you import it into your browser only once. |
| `generated/<cluster>/cert/dtk-gateway/tls.crt`, `tls.key` | The https listener's certificate, signed by that CA (397 days), for `dtk.io`, `*.dtk.io`, the controller's host name and its IP. |

When the add-on is installed, the server certificate is reissued only if it's
missing, has different names, wasn't signed by the current CA, or expires within
30 days. Then the installer applies:

- Secret `<gateway-namespace>/dtk-gateway-tls` from those files.
- ConfigMap `kube-public/dtk-ca` with key `ca.crt` being the CA certificate
  only, for workloads that call `https://dtk.io/...` and must trust it. Pods
  can't mount a ConfigMap from another namespace, so copy it where needed:

  ```shell
  kubectl -n kube-public get configmap dtk-ca -o jsonpath='{.data.ca\.crt}' |\
    kubectl -n <namespace> create configmap <name> --from-file=ca.crt=/dev/stdin
  ```

Because the installer re-applies the Secret on each run, use a different Secret
name (and change the listener) if you want to bring your own certificate.

Without `openssl`, the installer skips all of this and the https listener
reports `ResolvedRefs=False` until the Secret exists.

### Trusting the CA in Firefox

Settings → Privacy & Security → Certificates → View Certificates → Authorities →
Import, choose `generated/dtk-ca/ca.crt`, and tick "Trust this CA to identify
websites". Then `https://dtk.io/...` loads without a warning. To undo, delete
"dtk.io gateway CA" (under "desktop-kubernetes") from the same list.

The CA can sign a certificate for any name, and its key is a plain file in
`generated/dtk-ca`. Treat it like any other key on your desktop, or remove the
CA from Firefox when you're done testing.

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
