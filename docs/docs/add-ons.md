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

After these three, all other Add-ons are pretty much optional. Here are
dependencies:

| Add-On                | Requires |
|-----------------------|----------|
| headlamp              | A Gateway (istio, or nginx-gateway-fabric) |
| istio                 | core-dns: istio wires the cluster hostname into the CoreDNS Corefile ConfigMap (see the Add-on README.) |
| kube-prometheus-stack | metrics-server |
| mock-oauth2-server    | A Gateway (istio, or nginx-gateway-fabric) |
| ociregistry           | If external access enabled, then a Gateway (istio, or nginx-gateway-fabric) |

[Components and Versions]: components-and-versions.md
