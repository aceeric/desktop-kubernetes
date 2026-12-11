# mock-oauth2-server

This add-on installs [navikt/mock-oauth2-server], a scriptable OAuth2 / OpenID
Connect server for testing, in namespace `mock-oauth2-server`, and publishes it
on the cluster Gateway:

```
https://dtk.io:8443/mock-oauth2-server/<issuer-id>
```

It runs _without a configuration file_. The server's built-in defaults include
an interactive login page: you type any user name and, optionally, extra token
claims as JSON. That's how you choose who you are and which groups you're in for
each login.

The add-on requires a Gateway named `dtk-gateway` (the `istio` add-on; or
`nginx-gateway-fabric`, see below). For pods to reach the issuer at `dtk.io`, as
an OIDC client running in the cluster must, the cluster also needs the CoreDNS
rewrite of `dtk.io` to the gateway's Service (see "Reaching it from inside the
cluster").

> [!NOTE]
> This add-on was created to test another project named _kube-term_ so you'll see
> that sprinked throughout this guide, but there's nothing in the add-on that is
> specific to kube-term - it's simply used as an example.

## Configuration

```yaml
  - name: mock-oauth2-server
    enabled: true
    gateway-namespace: istio-ingress   # optional; this is the default
```

With the `nginx-gateway-fabric` add-on, set `gateway-namespace: nginx-gateway`.

Install on a running cluster with `./dtk install-add-on mock-oauth2-server`.

## Issuers

There's nothing to register: the issuer ID is taken from the URL path, so every
path is its own issuer, with its own signing keys. Use one per application, e.g.
for `kube-term`:

| Value         | Description |
|---------------|-------------|
| Issuer        | `https://dtk.io:8443/mock-oauth2-server/kube-term`                                        |
| Discovery     | `https://dtk.io:8443/mock-oauth2-server/kube-term/.well-known/openid-configuration`       |
| Client ID     | Anything, e.g. `kube-term` (the ID token's `aud` is always the requesting client ID) |
| Client secret | Anything: secrets aren't checked                                                     |
| Redirect URIs | Anything: not checked                                                                |

> The issuer must be identical everywhere: The server builds it from the
> request's Host header and scheme (the gateway's `X-Forwarded-Proto`), so
> `http://dtk.io/...`, `https://dtk.io/...` and `https://dtk.io:8443/...` are
> different issuers, and so is the Service's in-cluster name. The route answers
> on every listener of the istio add-on's Gateway; pick one URL and use it from
> both the browser and the cluster. With the add-on's `tls: 1way` or `mtls`, use
> port **8443** (`https://dtk.io:8443/...`): it never asks for a client
> certificate, so in-cluster clients like kube-term's front can call it in
> either mode, and the issuer stays the same when you switch between them. With
> `tls: none`, use `http://dtk.io/...`. Over https, clients
> in the cluster must trust the gateway's CA (ConfigMap `kube-public/dtk-ca`, from
> the `cert-manager` add-on).

## Verifying the add-on

```shell
kubectl -n mock-oauth2-server get po,svc,httproute
curl -s --cacert generated/dtk-ca/ca.crt https://dtk.io:8443/mock-oauth2-server/kube-term/.well-known/openid-configuration |\
  jq '{issuer, authorization_endpoint, token_endpoint, jwks_uri}'
```

Every URL in the output should start with `https://dtk.io:8443/mock-oauth2-server/kube-term`.

### Log in by hand with the debugger

The server has a built-in OIDC client for manual testing. Browse to:

```
https://dtk.io:8443/mock-oauth2-server/kube-term/debugger
```

1. Leave the defaults (client `debugger`, scope `openid somescope`) and submit.
2. On the login page, enter a user name, e.g. `alice`, and in the claims box:
   ```json
   {"groups": ["kube-term-app-dev"]}
   ```
3. The debugger shows the tokens it received; the ID token contains `sub: alice`
   and the `groups` claim.

Claims entered on the login page go into both the ID token and the access token.
They're applied after the standard claims, so they can also override them, which
is handy for testing that a client rejects bad tokens:

| Claims to type                   | Tests that the client rejects |
|----------------------------------|-------------------------------|
| `{"aud": "someone-else"}`        | a token for another client    |
| `{"iss": "http://evil.example"}` | a token from another issuer   |
| `{"exp": 1}`                     | an expired token              |
| `{}` (no `groups`)               | a user with no entitlement    |

## Reaching it from inside the cluster

An OIDC client in the cluster (`kube-term`, for example) fetches the discovery
document, signing keys and tokens itself. The server writes the token's `iss`
claim from the Host of *that* request, so the client must use
`https://dtk.io/...` too, not the Service name, or the issuer won't match. It
must also trust the gateway's CA (ConfigMap `kube-public/dtk-ca`). `dtk.io`
normally exists only in your desktop's `/etc/hosts`; a CoreDNS rewrite makes it
resolve, inside the cluster, to the gateway's Service. The `istio` add-on sets
this up, in ConfigMap `kube-system/coredns-custom`:

```shell
rewrite name exact dtk.io dtk-gateway-istio.istio-ingress.svc.cluster.local
```

You can verify it from any pod with dns lookup tooling. Host `dtk.io` should
resolve to the gateway Service's cluster IP:

```shell
getent hosts dtk.io
wget -qO- http://dtk.io/mock-oauth2-server/kube-term/.well-known/openid-configuration   # http: no CA needed
```

## How it works

Here are the components installed into the cluster by the add-on:

| Component  | Notes |
|------------|-------|
| Deployment | Image `ghcr.io/navikt/mock-oauth2-server` (version pinned in `install`), port 8080, `/isalive` probes, non-root with a read-only root filesystem. The namespace enforces Pod Security `restricted`. |
| Service    | `ClusterIP`, port 8080 |
| HTTPRoute  | `PathPrefix /mock-oauth2-server` on `dtk-gateway`, every listener, **no path rewrite** |

### Why there's no path rewrite

The server builds its issuer and endpoint URLs from the Host header and the path
as it receives it; it doesn't support a forwarded-prefix header. The issuer ID
is everything in the path before the endpoint name, and may contain slashes. So,
with the prefix passed through,
`/mock-oauth2-server/kube-term/.well-known/openid-configuration` results in
issuer `https://dtk.io:8443/mock-oauth2-server/kube-term`, and every endpoint it
advertises stays under the prefix the route matches. Endpoints are matched by
the end of the path, the login form posts back to its own URL, and the page's
CSS is inline, so nothing assumes the server sits at `/`.

### Why there's no configuration file

With no `JSON_CONFIG` or `JSON_CONFIG_PATH`, the server enables interactive
login. With a JSON config, `interactiveLogin` defaults to `false`, so even an
empty `{}` turns the login page off. A config file becomes useful for fixed
users with fixed claims, or a different token lifetime (default one hour). It's
read only at startup, so changes need `kubectl -n mock-oauth2-server rollout
restart deploy/mock-oauth2-server`.

## Notes

### Signing keys are generated at startup

Signing keys are generated per issuer. After a restart, clients see a new key
ID; standard OIDC libraries refetch the keys when that happens.

### State is in memory

A restart invalidates outstanding authorization codes and refresh tokens; users
just log in again.

### For testing only

Anyone who can reach it can obtain a token with any claims.

[navikt/mock-oauth2-server]: https://github.com/navikt/mock-oauth2-server
