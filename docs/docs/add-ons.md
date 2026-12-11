# Addons

The Add-ons are Helm workloads that are generally considered useful to a wide
audience. (There are 1-2 addons that aren't Helm installed, but Helm is the
general rule.)

_Desktop Kubernetes_ supports Add-ons as follows:

1. The `config.yaml` specifies an Add-On name.
2. That Add-On name has to exactly match a subdirectory under the
   `scripts/addons` directory.
3. The CLI loops through all enabled add-ons and simply runs a script named
   `install` in each such directory matching the name of the enabled Add-On.
4. Order is important. (There's no dependency assertion mechanism.)

## Add-On install scripts

Each Add-On install script does the same things:

1. Downloads the Add-On tarball using a hard-coded version in the Add-On
   `install` script.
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

## Yaml

All addons support:

```yaml
addons:
  - name: the-addon-name
    enabled: true # or false
```

Some addons support additional attributes. E.g.:

```yaml
addons:
  - name: headlamp
    enabled: true
    gateway-namespace: istio-ingress
```

Above, the _headlamp_ Add-on needs to know the gateway namespace so it can attach
it's `HTTPRoute` to the gateway. The gateway name is always `dtk-gateway` but
the gateway can be installed either by `nginx-gateway-fabric` (in the
`nginx-gateway` namespace) or by `istio` in the `istio-ingress` namespace.

Supported attributes will be in the `config.yaml` included with the project

## Add-On Order

All clusters require three Add-ons: 1) Network CNI, 2) CoreDNS, and 3) Ingress.

The first addon should be **one of**:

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

After these three, all other Add-ons are pretty much optional.

Add-ons install in the order they're listed in `config.yaml`, so an add-on must
come after the add-ons it needs. In particular, with `istio` configured with
`tls: 1way` or `tls: mtls`, list `cert-manager` **before** `istio`:

```yaml
  - name: cert-manager
    enabled: true
  - name: istio
    enabled: true
    tls: 1way
```

Here are dependencies:

| Add-On                | Requires |
|-----------------------|----------|
| headlamp              | A Gateway (istio, or nginx-gateway-fabric) |
| cert-manager          | Nothing. Creates the desktop-kubernetes CA (see below) |
| istio                 | coredns: istio makes `dtk.io` resolve in-cluster through the coredns add-on's `coredns-custom` import (see the Add-on README). With `tls: 1way` or `mtls`: cert-manager, installed first |
| kube-prometheus-stack | metrics-server |
| mock-oauth2-server    | A Gateway (istio, or nginx-gateway-fabric) |
| ociregistry           | If external access enabled, then a Gateway (istio, or nginx-gateway-fabric) |

## The desktop-kubernetes CA

The `cert-manager` add-on provides one CA for everything in the cluster that
needs certificates:

- `generated/dtk-ca/ca.crt` and `ca.key` in your desktop-kubernetes directory:
  created with `openssl` the first time the add-on runs (or after you delete
  them), then reused by every cluster and every rebuild. Import `ca.crt` into
  your browser once to trust every cluster's gateway.
- ClusterIssuer `dtk-ca-issuer` (backed by Secret `cert-manager/dtk-root-secret`
  made from those files): request certificates from it with cert-manager
  `Certificate` objects. The istio add-on does this for its gateway and, with
  `tls: mtls`, for a browser client certificate; the kubernetes-dashboard
  add-on uses it too.
- ConfigMap `kube-public/dtk-ca` (key `ca.crt`): the CA certificate for
  workloads that must trust it, e.g. an OIDC client calling `https://dtk.io/...`.
  Pods can't mount ConfigMaps across namespaces, so copy it where it's needed.

The add-on finishes only when `dtk-ca-issuer` is Ready. Earlier versions had
cert-manager generate a self-signed CA in-cluster; reinstalling the add-on
replaces it with the CA on disk (and removes the old `dtk-selfsigned-issuer`).

[Components and Versions]: components-and-versions.md
