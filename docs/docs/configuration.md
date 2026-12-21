# Configuration

The project includes a `config.yaml` file in the repo root that specifies the cluster configuration. The file is structured into the following sections:

| Section | Description |
|-|-|
| `addons` | A list of cluster add-ons to install, e.g.: CNI, CoreDNS, etc. |
| `dtkhostsync` | Configuration for the [dthostsync] server. |
| `k8s` | Kubernetes cluster configuration. |
| `kvm` | KVM configuration. |
| `vbox` | VirtualBox configuration. |
| `virt` | Specifies which virtualization to use: KVM or VirtualBox. |
| `vm` | VM configuration (common to KVM & VirtualBox.) |
| `vms` | A list of VMs to create for the cluster, and their characteristics. |
| `cluster` | Populated by _Desktop Kubernetes_ when a new cluster is provisioned. |

The `./config-schema` directory holds the config file's JSON Schema:
`config.schema.json` and one schema per add-on in `config-schema/addons`
(`<add-on>.schema.json`) with each addon setting type, default and description.
`dtk` checks the config file against the schemas before it does anything else,
so a misspelled key, a value of the wrong type or an add-on without a schema
stops `dtk` with a message naming the key. A new setting, or a new add-on, needs
its schema entry. To check a file without doing anything else, e.g. after
editing it or the schemas, run:

```shell
./dtk --config my-cluster.config.yaml validate-config
```

The check uses Python's `jsonschema` package (e.g. `apt install
python3-jsonschema`).

There is one top-level key with no subkeys: `virt`. This key determines whether
KVM or VirtualBox will be used to provision and manage the VMs. The options are
`virtualbox` and `kvm`. The default value is `kvm`. The reason is that KVM is
significantly faster (and simpler) to provision VMs than VirtualBox.

## The `addons` Section

This section enables or disables the Add-Ons included with the CLI. See the
[Add-Ons] section for more details. These are the default values in the
`config.yaml` in the repository:

| Key | Enabled by default? |
|-|-|
| `calico` | &#x2718 |
| `cilium` | &#10004 |
| `coredns` | &#10004 |
| `nginx-gateway-fabric` | &#x2718 |
| `istio` | &#10004 |
| `cert-manager` | &#10004 |
| `mock-oauth2-server` | &#x2718 |
| `ociregistry` | &#x2718 |
| `headlamp` | &#10004 |
| `kube-term` |&#x2718 |
| `metrics-server` | &#10004 |
| `kube-prometheus-stack` | &#10004 |
| `openebs` | &#10004 |
| `nfs-provisioner` | &#x2718 |

!!! Note
    The Add-Ons are listed in the order in which they are installed. **This is
    important.** Notice that the CNI is first, followed by CoreDNS for service
    IP address resolution. The order after depends on individual addons. (E.g.
    `kube-prometheus-stack` requires `metrics-server`.)

## The `k8s` Section

The `k8s` section has configuration settings that configure Kubernetes,
independent of the virtualization that you choose.

| Key | Description |
|-|-|
| `k8s.containerized-cplane` {: .nowrap-column } | If specified, creates the control plane components as static pods on the controller VM like kubeadm, RKE2, et. al. (By default, Desktop Kubermetes creates the control plane components as as systemd units.) Allowed values: `all`, or any of: `etcd`, `kube-apiserver`, `kube-proxy`, `kube-scheduler`, `kube-controller-manager` (comma-separated.) E.g.: `etcd,kube-apiserver` |
| `k8s.cluster-cidr` | Configures CIDR range for Pods. This is applied to the `kube-controller-manager`. (Be aware of `--node-cidr-mask-size...` args which you can't override at this time.) |
| `k8s.cluster-dns` | Ignored - not yet implemented. |
| `k8s.cluster-name` | This is the cluster name. Cluster-specific files (e.g. kubeconfig) are generated to the `generated` directory and grouped in a sub-directory with this name. This allows to create and work with multiple clusters concurrently. |
| `k8s.ingress-domain` | The cluster's host name for ingress, and the domain of its other host names (default `dtk.io`). The gateway add-ons (`istio`, `nginx-gateway-fabric`) issue their certificate for it and its subdomains and make it resolve to the gateway inside the cluster, add-ons name their routes under it (e.g. `ociregistry.dtk.io`), and `dtkhostsync` publishes it in `/etc/hosts`. Give clusters that run at the same time different domains. |
| `k8s.kube-proxy` | If true, you can run the cluster without Calico or Cilium (or other CNI) using the default CNI configuration that is established by `scripts/worker/containerd/install-containerd`. |
| `k8s.containerd-mirror` | Supports configuring `containerd` to mirror to a different registry. The example in the yaml has all images mirrored to a distribution server on 192.168.0.49:8080. Background: I use my own caching pull-only, pull-through OCI distribution server called [Ociregistry] running as a systemd service on my desktop to mitigate DockerHub rate limiting. See the example immediately below. |

> Static pod container images for the containerized control plane per:
> https://kubernetes.io/releases/download/

### Configuring `containerd`

You can configure `containerd` to mirror with the following in the `config.yaml`
file. Mirroring is disabled by default. You enable it by setting `enabled: true`
and specifying the name and configuration. In the example, **all** images are
mirrored (`name: _default` which is a special value recognized by `containerd`)
and the mirror is http://192.168.0.49:8080.

```
k8s:
  containerd-mirror:
    enabled: true
    name: _default
    config: |
      [host."http://192.168.0.49:8080"]
        capabilities = ["pull", "resolve"]
        skip_verify = true
```

With the configuration above, as _Desktop Kubernetes_ is installing `containerd`
into each guest, it also configures mirroring at the same time.

This section is only used if `virt = virtualbox`

| Key | Description |
|-|-|
| `vbox.host-network-interface` {: .nowrap-column } | The name of the primary network interface on your machine. The scripts use this to configure the VirtualBox bridge network for each guest VM. **Important**: you must specify this consistently when creating the template, and when creating a cluster from the template. The reason is that the option configures settings at the VM level that then propagate into the guest OS. Since guests are cloned from the template, the guest networking has to be defined consistently with the template. This config is mutually exclusive with `vbox.host-only-network`. |
| `vbox.host-only-network` | The left three octets of the network. E.g. `192.168.56`. (*For some additional information on this address, see*: [the VirtualBox docs](https://www.virtualbox.org/manual/ch06.html) *section on "Host-Only Networking"*.) This option configures NAT + host only networking mode. The scripts will create a new host only network and configure the cluster to use it for intra-cluster networking, and will configure NAT for the cluster to access the internet. *See important note in the table entry immediately above regarding VBox networking type.* This config is mutually exclusive with `vbox.host-network-interface`. |
| `vbox.vboxdir` | The directory where you keep your VirtualBox VM files. The script uses the `VBoxManage` utility to create the VMs, which will in turn create a sub-directory under this directory for each VM. If empty, the script will get the value from VirtualBox. The directory must exist. The script will not create it. |
| `vbox.kickstart` | Specifies the name of the kickstart file to configure the OS. The file has to be in the `kickstarts` directory. The default is `vbox.text.ks.cfg` which is a non-graphical install. |

## The `kvm` Section

This section is only used if `virt = kvm`

| Key | Description |
|-|-|
| `kvm.network` | This is set to `nat` in the configuration file. This setting is actually ignored because NAT is the only KVM networking option currently implemented but stating that in the configuration makes it more self-documenting. |
| `kvm.kickstart` | The kickstart file used when creating a template VM. Kickstart files are in the `kickstarts` directory of the project. The default is `kvm.text.ks.cfg`. |
| `kvm.os-variant` {: .nowrap-column } | Has to align with OS ISO. (Values from `virt-install --os-variant list`.) Default is `almalinux9`. |

## The `vm` Section

| Key | Description |
|-|-|
| `vm.linux` | Determines the Linux variant.  Valid values are `alma9` for Alma 9.7, `alma10` for Alma 10 (the default), `alma8` for Alma 8.10, `centos9` for CentOS 9 Stream, and `rocky` for Rocky Linux. Ignored unless `vm.create-template` is specified. **CentOS and Rocky are un-tested.** (It's on the to-do list.) |
| `vm.create-template` | Values are `true` (the  default) or `false`. Causes the script to create a template VM before bringing up the cluster. (This step by far takes the longest.) The template is then used to clone all the cluster nodes. If `false`, the script expects to find an existing VM to clone from per the `vm.template-vmname` setting. You can override this with command line arg `--create-template=true\|false`. **This setting must be `true` for the very first cluster you create - meaning - you have to create a template at least once.** |
| `vm.template-vmname` {: .nowrap-column } | Specifies the template VM name to create - or clone from. |

## The `vms` Section

This section has a list of dictionaries. Each element in the list is a VM to
create and to install the Kubernetes components in.

| Key | Description |
|-|-|
| `vms` | This is a list of VMs to create. Each VM in the list specifies the following keys: |
| `vms[n].name` | The VM Name. |
| `vms[n].cpu` | Number of CPUs. |
| `vms[n].mem` | Memory in MB. E.g.: `8192` = 8 gig. |
| `vms[n].ip` | The rightmost octet of the IP address for the host. Ignored unless `virt=virtualbox` and `vbox.host-only-network` is configured. So, for example, if `vbox.host-only-network` is `192.168.56` and this `ip` value is `200`. then the IP address assigned to the host-only interface in the VM is `192.168.56.200`. |
| `vms[n].disk` | Only supported if `virt=kvm` at this time. Resizes the disk to the specified number which is interpreted as Gi. |
| `vms[n].pod-cidr` {: .nowrap-column } | Used to configure CNI for containerd. **As soon as Cilium or Calico are installed then this configuration is rendered inert.** |

## The `cluster` Section

| Key | Description |
|-|-|
| `cluster` | Contains cluster information for the add-ons. Populated (overwritten) by `scripts/addons/install-addons`. Avoid editing this as it will be overwritten whenever a cluster is provisioned. |

[dthostsync]: dtkhostsync.md
[Add-Ons]: add-ons.md
[Ociregistry]: https://github.com/aceeric/ociregistry
