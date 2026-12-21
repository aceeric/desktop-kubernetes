# The Command Line

The `dtk` CLI takes one mandatory command, and then an optional sub-command or operand, and flags. As stated elsewhere in the documentation, most cluster configuration is read from a configuration yaml file. See the [configuration](configuration.md) section for more information on that.

## Usage

```
dtk command [sub-command] [flags]
```

## Commands

| Command | Sub-cmd / Operand | Description |
|-|-|-|
| cluster | create | Creates a cluster per the configuration yaml file. |
| | up | Starts all the VMs in configuration yaml. |
| | down | Stops all the VMs in configuration yaml. |
| | delete | Deletes a cluster by deleting all the VMs in configuration yaml. |
| verify | upstreams | Checks that everything a cluster downloads is available upstream: a curl HEAD request on all core k8s components and ISOs, and each converted add-on's pinned charts and images (its `upstream` script). Exits 1 if anything is missing. |
|  | files | Reports which core k8s components, ISOs and add-on charts are already downloaded to the file system (`binaries`). Exits 1 if anything is missing. |
| install-addon | The addon name | Install an add-on from the scripts/addons directory. See the [Add-Ons](add-ons.md) section for more detail. |
| install-addons |n/a | (Re)-installs all add-ons in config.yaml |
| kubeconfig | n/a |Echos an export statement you can use to set your KUBECONFIG. E.g.: eval `./dtk --config mycluster.yaml kubeconfig` |
| check-tools | n/a | Reports on the presence or absence, and version, of the tools used by the CLI to provision a cluster. |
| validate-config | n/a | Checks the configuration yaml against `config-schema` (every command does this first) and changes nothing. Run it after editing the configuration or the schemas. |
| version | n/a | Displays this CLI version. |
| help | n/a | Displays this help. |


## Options

| Option | Description |
|-|-|
| `--config` | The path to a configuration yaml file that specifies the cluster options. If not provided, uses the configuration yaml file `config.yaml` in the same directory as the CLI. |
| `--create-template` {: .nowrap-column } | Overrides the setting specified in the configuration yaml. Allowed values are `true` and `false`. |
| `--cluster-name` | Overrides the cluster name specified in the configuration yaml. This will be used to create a sub-directory under the `generated` directory to hold files generated for the cluster, so so it must be valid as a sub-directory name. |
| `--create-vms` | Create VMs. Allowed values are `true` and `false`. Default is true. If false, then the VMs in the configuration yaml file must be up and running, and the installer will simply install Kubernetes on them. |
| `--help` | Same as the help command. |

## Examples

```
./dtk cluster create --config mycluster.yaml
```

Creates a cluster as defined in the `mycluster.yaml` file.

```
./dtk cluster create --create-template=false
```

Like above except re-uses the existing template from a prior cluster creation, and uses the configuration yaml in the CLI dir. (The configuration yaml specifies the name of the template VM.)

```
./dtk cluster up
```

Starts the VMs listed in the configuration yaml in the CLI dir.

```
./dtk install-addon headlamp
```

Installs the headlamp add-on from scripts/addons.
