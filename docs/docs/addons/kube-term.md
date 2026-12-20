# Kube-term

This add-on installs [kube-term](https://github.com/aceeric/kube-term), a
browser terminal with `kubectl`, `helm`, `k9s` and other tools, from its Helm
chart (`oci://ghcr.io/aceeric/charts/kube-term`, version 1.1.0) into namespace
`kube-term`.

It uses the chart's default per-session mode, in which each login gets its
own session pod, with basic auth and one user:

| Username | Password | Role |
|----------|----------|------|
| `admin`  | `dtk`    | `devops` (cluster-admin) |

## Configuration

```yaml
addons:
  - name: kube-term
    enabled: true
```

The values are in `scripts/addons/kube-term/values-template.yaml`: edit it to
add users or change the role (`appDev`, `devops` or `external`; see the
kube-term docs).

## Access

The add-on attaches an `HTTPRoute` for `/terminal` to the Gateway of the
gateway add-on that's enabled (`istio` or `nginx-gateway-fabric`):

```
http(s)://dtk.io/terminal
```

(`dtk.io` is the default `k8s.ingress-domain`.) With neither gateway add-on
there's no route; use a port-forward instead:

```shell
kubectl -n kube-term port-forward svc/kube-term 8080
```

then open `http://localhost:8080/terminal`.
