# mock-oauth2-server

This add-on installs [navikt/mock-oauth2-server], a scriptable OAuth2 / OpenID
Connect server for **testing**, and publishes it on the cluster Gateway:

```
https://dtk.io:8443/mock-oauth2-server/<issuer-id>
```

It runs _without a configuration file_. Thus when the server starts, its
built-in defaults include an interactive login page: you type any user name and,
optionally, extra token claims as JSON. That's how you choose who you are and
which groups you're in for each login.

The add-on requires a Gateway named `dtk-gateway` (the `istio` add-on; or
`nginx-gateway-fabric`, see below). For pods to reach the issuer at `dtk.io`, as
an OIDC client running in the cluster must, the cluster also needs the CoreDNS
rewrite of `dtk.io` to the gateway's Service (see "Reaching it from inside the
cluster"). The Gateway determines whether the server is reached over HTTP, 1-way,
or mTLS. See the Istio and Nginx Gateway Fabric docs.

The URLs here use `dtk.io`, the default `k8s.ingress-domain`: substitute your
cluster's.

> [!NOTE]
> This add-on was created to test another project named _kube-term_ so you'll see
> that sprinked throughout this guide, but there's nothing in the add-on that is
> specific to kube-term - it's simply used as an example.

## Configuration

```yaml
addons:
  - name: mock-oauth2-server
    enabled: true
```

The route attaches to the Gateway of the gateway add-on that's enabled
(`istio-ingress/dtk-gateway` or `nginx-gateway/dtk-gateway`). With neither,
the add-on creates no route, and the server is reachable only in the cluster,
at `http://mock-oauth2-server.mock-oauth2-server.svc:8080`.

## Issuers

There's nothing to register: the issuer ID is taken from the URL path, so every
path is automatically its own issuer, with its own signing keys. Use one per
application, e.g. for `kube-term`:

| Value         | Description |
|---------------|-------------|
| Issuer        | `https://dtk.io:8443/mock-oauth2-server/kube-term`                                   |
| Discovery     | `https://dtk.io:8443/mock-oauth2-server/kube-term/.well-known/openid-configuration`  |
| Client ID     | Anything, e.g. `kube-term` (the ID token's `aud` is always the requesting client ID) |
| Client secret | Anything: secrets aren't checked                                                     |
| Redirect URIs | Anything: not checked                                                                |

## The HTTPRoute

The `HTTPRoute` created by the addon intentionally omits a path rewrite. The
server builds its issuer and endpoint URLs from the Host header and the request
path as it receives. (The server doesn't support a forwarded-prefix header.)

E.g., passing '/mock-oauth2-server' through makes it part of the issuer ID. A request
for:

  - /mock-oauth2-server/kube-term/.well-known/openid-configuration

 ...advertises issuer http://dtk.io/mock-oauth2-server/kube-term, and every
 endpoint it lists stays under the prefix this route matches.

The `HTTPRoute` manifest specifies no `sectionName` entry in `parentRefs`. As a
result the route attaches to every listener on the referenced Gateway. Over
https, the gateway sends 'X-Forwarded-Proto: https', and the server advertises
URLs with the scheme and the Host header's port, so:

  - http://dtk.io/...,
  - https://dtk.io/...
  - https://dtk.io:8443/...

...are three different issuers.

With the istio/nginx-gateway-fabric add-on's `tls: 1way` or `mtls` you can elect
to use port 8443 because it doesn't request a client certificate as 443 does, so
in-cluster clients can call it in either mode, and the issuer stays the same
when you switch between them. With `tls: none`, use `http://dtk.io/...`. Over
https, clients in the cluster must trust the gateway's CA which is installed by
the `cert-manager` addon in `ConfigMap` `kube-public/dtk-ca`.

## Verifying the add-on

```shell
kubectl -n mock-oauth2-server get po,svc,httproute

curl -s --cacert generated/dtk-ca/ca.crt\
  https://dtk.io:8443/mock-oauth2-server/kube-term/.well-known/openid-configuration |\
  jq '{issuer, authorization_endpoint, token_endpoint, jwks_uri}'
```

Every URL in the output should start with `https://dtk.io:8443/mock-oauth2-server/kube-term`.

### Log in by hand with the debugger

The server has a built-in OIDC client for manual testing. Browse to:
https://dtk.io:8443/mock-oauth2-server/kube-term/debugger

1. Leave the defaults (client `debugger`, scope `openid somescope`) and submit.
2. On the login page, enter a user name, e.g. `alice`, and in the claims box:
   ```json
   {"groups": ["/appdev"]}
   ```
3. The debugger shows the tokens it received; the ID token contains `sub: alice`
   and the `groups` claim.

Claims entered on the login page go into both the ID token and the access token.
They're applied after the standard claims, so they can also override them, which
is handy for testing that a client rejects bad tokens:

| Claims to type                   | Tests that... |
|----------------------------------|---------------|
| `{"aud": "someone-else"}`        | The client rejects a token for another client    |
| `{"iss": "http://evil.example"}` | The client rejects a token from another issuer   |
| `{"exp": 1}`                     | The client rejects an expired token              |
| `{}` (no `groups`)               | The client rejects a user with no entitlement    |

## Reaching it from inside the cluster

A CoreDNS rewrite resolves `dtk.io` (and names under it) to the cluster
gateway's `Service`. The `istio` add-on sets this up (the `nginx-gateway-fabric`
add-on the same, with its Service
`dtk-gateway-nginx.nginx-gateway.svc.cluster.local`), in ConfigMap
`kube-system/coredns-custom`:

```shell
rewrite stop {
  name regex ^(.+\.)?dtk\.io\.$ dtk-gateway-istio.istio-ingress.svc.cluster.local. answer auto
}
```

You can verify it from any pod with dns lookup tooling. Host `dtk.io` should
resolve to the gateway Service's cluster IP:

```shell
getent hosts dtk.io
wget -qO- http://dtk.io/mock-oauth2-server/kube-term/.well-known/openid-configuration   # http: no CA needed
```

## What's installed

Here are the components installed into the cluster by the add-on:

| Component  | Notes |
|------------|-------|
| Deployment | Image `ghcr.io/navikt/mock-oauth2-server` (version pinned in `install`), port 8080, `/isalive` probes, non-root with a read-only root filesystem. The namespace enforces Pod Security `restricted`. |
| Service    | `ClusterIP`, port 8080 |
| HTTPRoute  | `PathPrefix /mock-oauth2-server` on `dtk-gateway`, every listener, **no path rewrite** |

## Why there's no path rewrite

The server builds its issuer and endpoint URLs from the Host header and the path
as it receives it; it doesn't support a forwarded-prefix header. The issuer ID
is everything in the path before the endpoint name, and may contain slashes. So,
with the prefix passed through,
`/mock-oauth2-server/kube-term/.well-known/openid-configuration` results in
issuer `https://dtk.io:8443/mock-oauth2-server/kube-term`, and every endpoint it
advertises stays under the prefix the route matches. Endpoints are matched by
the end of the path, the login form posts back to its own URL, and the page's
CSS is inline, so nothing assumes the server sits at `/`.

## Why there's no configuration file

With no `JSON_CONFIG` or `JSON_CONFIG_PATH`, the server enables interactive
login. With a JSON config, `interactiveLogin` defaults to `false`, so even an
empty `{}` turns the login page off. A config file becomes useful for fixed
users with fixed claims, or a different token lifetime (default one hour). It's
read only at startup, so changes need `kubectl -n mock-oauth2-server rollout
restart deploy/mock-oauth2-server`.


## Signing keys are generated at startup

Signing keys are generated per issuer. After a restart, clients see a new key
ID; standard OIDC libraries refetch the keys when that happens.

## State is in memory

A restart invalidates outstanding authorization codes and refresh tokens; users
just log in again.

[navikt/mock-oauth2-server]: https://github.com/navikt/mock-oauth2-server

## Troubleshoot with curl

You can get a token manually to test token issuance:

```sh
ISS=https://dtk.io:8443/mock-oauth2-server/kube-term
CA=<repo root>/generated/dtk-ca/ca.crt
```

Discovery - the issuer it reports must equal `$ISS` exactly, or OIDC clients will
reject it:

```sh
curl -s --cacert $CA $ISS/.well-known/openid-configuration | jq -r .issuer
```

Signing keys:

```sh
curl -s --cacert $CA $ISS/jwks | jq '.keys[].kid'
```

A real token, no browser needed: the client_credentials grant (any client ID and
secret are accepted):

```sh
curl -s --cacert $CA -u kube-term:x -d grant_type=client_credentials -d scope=openid \
  $ISS/token | jq -r .access_token | cut -d. -f2 | base64 -d 2>/dev/null | jq '{iss,sub,aud}'
```

## Troubleshoot with curl from the cluster

```
kubectl run oidc-check --rm -i\
  --restart=Never\
  --image=curlimages/curl --\
  curl -sk https://dtk.io:8443/mock-oauth2-server/kube-term/.well-known/openid-configuration
```

Output (if successful):

```json
{
  "issuer" : "https://dtk.io:8443/mock-oauth2-server/kube-term",
  "authorization_endpoint" : "https://dtk.io:8443/mock-oauth2-server/kube-term/authorize",
  "end_session_endpoint" : "https://dtk.io:8443/mock-oauth2-server/kube-term/endsession",
  "revocation_endpoint" : "https://dtk.io:8443/mock-oauth2-server/kube-term/revoke",
  "token_endpoint" : "https://dtk.io:8443/mock-oauth2-server/kube-term/token",
  "userinfo_endpoint" : "https://dtk.io:8443/mock-oauth2-server/kube-term/userinfo",
  "jwks_uri" : "https://dtk.io:8443/mock-oauth2-server/kube-term/jwks",
  "introspection_endpoint" : "https://dtk.io:8443/mock-oauth2-server/kube-term/introspect",
  "response_types_supported" : [ "code" ],
  "response_modes_supported" : [ "query", "fragment", "form_post" ],
  "subject_types_supported" : [ "public" ],
  "id_token_signing_alg_values_supported" : [ "RS256" ],
  "code_challenge_methods_supported" : [ "plain", "S256" ]
}
```
