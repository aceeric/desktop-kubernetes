# Desktop Kubernetes ingress CA

> The word ingress (small "i") in this context refers to traffic ingressing into
> the cluster via Gateways and HTTPRoutes.

Desktop Kubernetes supports creating and testing cluster endpoints that
implement 1-way TLS and mTLS. In a corporate PKI-enabled environment, you'll
likely have a corp-issued CA wired into your OS and you'll have a corp-issued
cert and key wired into your browser - and possibly on your desktop.

To simulate this, DTK creates one CA to use for TLS at each cluster's ingress
(Gateway API): shared by every cluster and kept across cluster rebuilds. This CA
is separate from each cluster's internal CA (`generated/<cluster>/cert/ca.pem`),
which is used to sign the cluster's Kubernetes components.

## Files

Files are generated in `generated/dtk-ca/` in your cloned `desktop-kubernetes`
directory by `scripts/dtk/ingress-tls` which is called by the `dtk` CLI on every
invocation. The script creates only missing cert files and runs silently if
there's nothing for it to do.

### `ca.crt` & `ca.key`

This is the DTK "Corporate" CA bundle: ECDSA P-256 with a lifetime of 10 years.
You can import `ca.crt` into your browser if you wish, as a trusted CA, to trust
every cluster's gateway and avoid browser security warnings during testing.

### `client/dtk-user.crt`, `.key`, & `.p12`

This is a client certificate (also with a 10-year lifetime) for your browser and
curl, for gateways that implement mTLS. Import the `.p12` under "Your
Certificates". The P12 password is _dtk_. These three are auto-(re)created by
`dtk` if any one is missing or if the CA changed.

## Maintenance

Delete the files to have them regenerated next time `dtk` CLI is run (then
(re)import them into the browser.)

## Cert-manager integration

The `cert-manager` Add-On is configured to create a `ClusterIssuer` named
`dtk-ca-issuer` backed by a secret `cert-manager/dtk-root-secret` which is
created from the CA generated under discussion here. The expectation is that all
Add-Ons that terminate TLS will request certs from cert-manager using this
cluster issuer. Thus - all such generated certs can be verified by the one DTK
distro-level CA - both in the browser if you load it and by `curl --cacert`.

So the dependency chain is:

```text
This CA
└── Cert Manager
    ├── Istio
    ├── Headlamp
    └── Any other add-on that supports TLS or mTLS and wants to use the distro CA
```

Reinstalling `cert-manager` replaces the cluster issuer in Kubernetes from the
CA on disk (and removes the old `dtk-selfsigned-issuer`). If the CA hasn't
changed, then that replacement is a no-op.

## Public CA location (in cluster)

Cert manager also publishes the CA cert and key to a `ConfigMap` `dtk-ca` in the
`kube-public` namespace. This is intended for workloads that must trust it, e.g.
an OIDC client calling `https://dtk.io/...` (the cluster's `k8s.ingress-domain`;
`dtk.io` is the default). Pods can't mount ConfigMaps across
namespaces, so copy it where it's needed.
