# Ociregistry

This add-on installs my pull-through registry: [ociregistry]. The configuration
supports these values in the configuration yaml:

## `image-path`

Default is the empty string. Specifies a path on the local host for the
Ociregistry image tarball. If non-blank then this file will be copied to each
cluster host and loaded into the `containerd` image cache. If the path starts
with `/` then it is absolute, otherwise it is relative to the project directory.
You are responsible to place the image tarball at the specified location (e.g.
using `docker pull` and `docker save`...)

## `containerd-mirror-enabled`

Dafaults to `false`. If `true` then configures `containerd` on each host to
mirror to the in-cluster registry pod. If you set this to `true` then you almost
certainly need to provide an image path because the Ociregistry pod can't be
started without an image and if `containerd` is configured to mirror, it won't
be able to start the Ociregistry pod without the image already in `containerd`
cache.

## `persistence`

The persistence key and sub-keys allow to configure a PersistentVolume.
Otherwise ephemeral Pod storage is used. The sub-keys are:

- `enabled`: Enables persistent storage. (False if omitted.)
- `sclass`: The storage class.
- `storage`: The amount of storage.


Example:

```yaml
addons:
  - name: ociregistry
    enabled: true
    image-path: binaries/ociregistry-image-1.12.3.tar
    containerd-mirror-enabled: true
    persistence:
      enabled: true
      sclass: openebs-hostpath
      storage: 5Gi
```

## `http-route`

Defaults to `true`: the add-on creates an `HTTPRoute` on the cluster Gateway
(see "Ingress" below). Set it to `false` when the registry only serves inside
the cluster, e.g. as the `containerd` mirror (`containerd-mirror-enabled`),
which reaches it through its NodePort on each host. Then no Gateway is needed.
The route attaches to the Gateway of the gateway add-on that's enabled (`istio`
or `nginx-gateway-fabric`); with neither, there's no route whatever
`http-route` says.

## Ingress

1. At this time, only the Kubernetes Gateway API is supported for ingress. This
   means that, for a route, you must enable the `istio` or the
   `nginx-gateway-fabric` addon, listed **before** this add-on.
2. If you enable metrics exposition for _Ociregistry_, then the Ociregistry
   chart **requires** the `kube-prometheus-stack` addon to be installed first.

The helm values specify an `HTTPRoute` with a host name of
`ociregistry.<ingress domain>`, e.g. `ociregistry.dtk.io` with the default
`k8s.ingress-domain`, on which the registry serves on `/`. The reason is that some tools (the Docker CLI) have
trouble with a registry serving on anything other than `/`. Ingress is optional:
if you're installing the registry exclusively as an in-cluster mirror, set
`http-route: false`.

With the ingress so configured you can test the registry by pulling through it:
`docker pull ociregistry.dtk.io/docker.io/hello-world:latest`.

[ociregistry]: https://github.com/aceeric/ociregistry
