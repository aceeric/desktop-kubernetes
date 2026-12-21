# Add-Ons

The Add-ons are Helm workloads that are generally considered useful to a wide
audience. (There are 1-2 Add-Ons that aren't Helm installs, but Helm is the
general rule.)

_Desktop Kubernetes_ supports Add-ons as follows:

1. The `config.yaml` specifies an Add-On name.
2. That Add-On name has to exactly match a subdirectory under the
   `scripts/addons` directory.
3. The CLI loops through all enabled add-ons and simply runs a script named
   `install` in each such directory matching the name of the enabled Add-On.
4. Order is important. (There's no dependency assertion mechanism.)

Most Add-Ons are relatively straightforward to install and use. Others are
somewhat complex and so the more complex Add-Ons get a sub-section here.

## Add-On install scripts

Each Add-On install script does the same things:

1. Gets its upstream artifacts (chart, CRDs; if not already present on the
   file system) from its `upstream` script, which pins their versions (see
   "Upstream artifacts" below).
2. Helm-installs the Add-On.

Some Add-Ons are more complex because because the Add-On might require:

1. Templating Helm values
2. Manipulating the guest VMs. (E.g.: Calico requires copying a config file to
   each host and restarting NetworkManager)

For those you will see more logic in the Add-On `install` script. In general,
the approach is for the main CLI `dtk` to know nothing about the Add-Ons except
how to find the `install` script.

See the [Components and Versions] section for a list of the Add-Ons and
versions.

### Upstream artifacts

An add-on's `upstream` script declares what it needs from upstream (its chart,
or an image), with the versions, using `scripts/addons/helpers/upstream-lib`
(e.g. `kube-term`):

```shell
source $DTKBASE/scripts/addons/helpers/upstream-lib "$@"

version chart_ver 1.3.1
helm_oci chart_tgz oci://ghcr.io/aceeric/charts/kube-term $chart_ver
```

| Function | Artifact | Cached in `binaries` |
|----------|----------|----------------------|
| `version VAR VALUE` | a version the install needs | - |
| `http VAR URL [FILE]` | a file over HTTP(S), e.g. a chart tarball | yes |
| `helm_oci VAR URL VERSION` | a chart in an OCI registry | yes |
| `image VAR REF` | a container image the cluster pulls | no |

`upstream upstreams` checks each artifact upstream (`./dtk verify upstreams`),
`upstream files` checks the cache (`./dtk verify files`), and `upstream get`
downloads what isn't cached and prints bash assignments, which the add-on's
`install` evaluates (the same two steps as for `addon-config`):

```shell
if ! vars=$("$script_dir/upstream" get); then
  exit 1
fi
eval "$vars"
helm upgrade --install kube-term $chart_tgz ...
```

Downloads go through a temporary file, so a failed download is never cached.
Registry checks use the registry API's anonymous token flow (public
repositories on Docker Hub, ghcr.io and quay.io; just `curl` and `jq`).

### Reading config.yaml

An `install` script reads its settings in one call to
`scripts/addons/helpers/addon-config`, which prints them as bash assignments.
Every setting in the add-on's schema (`config-schema/addons/<add-on>.schema.json`)
is printed without being asked for: its value in `config.yaml`, else its schema
default. Settings from elsewhere in the file are listed in the call (e.g.
`ociregistry`):

```shell
if ! vars=$(xec addon-config $config ociregistry\
       .cluster.admin-kubeconfig\
       'vm_names=.vms[].name'\
       .k8s.ingress-domain); then
  exit 1
fi
eval "$vars"
```

| Setting | Reads | Variable |
|---------|-------|----------|
| (every key in the add-on's schema, e.g. `persistence.enabled`) | the add-on's own entry in `addons:` | `persistence_enabled` |
| `.k8s.ingress-domain` | the config root | `k8s_ingress_domain` |
| `istio:tls` | another add-on's entry | `istio_tls` |
| `.vms[0].name` | one list element | `vms_0_name` |
| `'vm_names=.vms[].name'` | every list element, with an alias | the array `vm_names` |

Keys become variable name segments, with `.` and `-` becoming `_`. Any setting
can add `=value`, a default that replaces the schema's (`config.yaml` still
wins). An alias (`name=.path`, `name=addon:key`) is for where the derived name
would read badly; for one of the add-on's own keys (`name=ociregistry:key`) it
replaces that key's variable. Booleans come out as `true` and `false`, values
are shell quoted, and a key that isn't in the schema is an error. Use the two
steps shown: `eval "$(...)"` would lose the error.

Every add-on reads its settings this way. The shared helpers in
`scripts/addons/helpers`, which aren't add-ons, pass `-` as the add-on and get
only what they list (e.g. `gw-namespace` lists `istio:enabled` and
`nginx-gateway-fabric:enabled`).

A new setting goes in the add-on's schema first: `dtk` checks `config.yaml`
against the schemas when it starts (see Configuration).

## Yaml

All Add-Ons support the following:

```yaml
addons:
  - name: the-addon-name
    enabled: true # or false
```

> omitting the addon entry is the same as `enabled: false`.

Some Add-Ons support additional attributes. E.g.:

```yaml
addons:
  - name: ociregistry
    enabled: true
    http-route: false
```

Add-ons that publish an `HTTPRoute` (headlamp, kube-prometheus-stack,
kube-term, mock-oauth2-server, ociregistry)
attach it to the Gateway `dtk-gateway` of the gateway add-on that's enabled:
`istio` (namespace `istio-ingress`) or `nginx-gateway-fabric` (namespace
`nginx-gateway`). With neither enabled they create no route
(`scripts/addons/helpers/gw-namespace`).

Supported attributes will be in the `config.yaml` included with the project

## Add-On Order

All clusters require two Add-ons: 1) Network CNI, 2) CoreDNS. An Ingress Add-on
(3) is common. The first addon should be **one of**:

```yaml
  - name: calico
  - name: cilium
```

The second add-on should be:

```yaml
  - name: coredns
```

The third add-on should be **one of**:

```yaml
  - name: nginx-gateway-fabric
  - name: istio
```

!!! Important
    You can only run one gateway controller in any given cluster.

After these three, all other Add-ons are pretty much optional.

Add-ons install in the order they're listed in `config.yaml`, so an add-on must
come after the add-ons it needs. In particular, with `istio` configured with
`tls: 1way` or `tls: mtls`, `cert-manager` must appear **before** `istio`
because istio expects a `cert-manager` `ClusterIssuer`:

```yaml
  - name: cert-manager
    enabled: true
  - name: istio
    enabled: true
    tls: 1way # or mtls
```

Here are dependencies:

| Add-On | Depends On | Dep. Type |Comment |
|--------|------------|-----------|--------|
| istio & nginx-gateway-fabric | coredns | Required | Both make the cluster hostname resolve in-cluster through the coredns add-on's `coredns-custom` `ConfigMap` import |
| istio & nginx-gateway-fabric | cert-manager | Optional | If configured for `tls`: `1way` (or `mtls`), then requires cert-manager for Gateway cert provisioning |
| headlamp | istio, or nginx-gateway-fabric | Optional | Provisions a Gateway for external access to the UI |
| mock-oauth2-server | istio, or nginx-gateway-fabric | Optional | Provisions a Gateway for external access to the UI |
| ociregistry | istio, or nginx-gateway-fabric | Optional | If external access enabled, then provision a Gateway to serve the registry for external consumers |
| kube-prometheus-stack | metrics-server | Required | Node metrics |

[Components and Versions]: ../components-and-versions.md
