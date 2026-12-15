# INP

- docs/docs/design.md - per-cluster - distro CA - mermaid?
- hard-coded dtk.io (DELETEME.dtk.io-refs)
- dtkhostsync.cluster-domain -> move to k8s.cluster-domain
- ociregistry ingress then update README - also chicken and egg?
- kube-prom endpoint thing
- Support tls in nginx-gateway-fabric - move cert creation into cert manager - if unused its a small wasted cluster resource
- What's read by dtk from the config (below)
- dtkhostsync - review ALL files / simplify / and add to configuration.md
- Coredns should create its configmap empty - addons can patch their keys only
- dtkhostsync didn't register ociregistry httproute

# TODO

1. Support https://github.com/flannel-io/flannel#deploying-flannel-with-helm


## scripts/helpers/parse-config.py config.yaml

virt=kvm
k8s_containerized_cplane=
k8s_cluster_cidr=10.200.0.0/16
k8s_cluster_dns=10.32.0.10
k8s_cluster_name=default
k8s_kube_proxy=0
kvm_network=nat
kvm_kickstart=kvm.text.ks.cfg
kvm_os_variant=almalinux10
vbox_host_network_interface=
vbox_host_only_network=192.168.56
vbox_kickstart=vbox.text.ks.cfg
vbox_vboxdir=
vm_linux=alma10
vm_create_template=1
vm_template_vmname=alma10.3
