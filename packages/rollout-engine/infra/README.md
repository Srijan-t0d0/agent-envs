# One session on EKS

Terraform for a cluster that lives for a few hours: 10, 50 and then 100 attempts, for less
than $10. I have used it twice: for 20 attempts, 6 at a time, and for
[165 attempts, 80 at a time](../reports/aws-run.md) on four machines. The parts
[listed at the end](#not-proven-yet) have not been tried.

| Folder | What it makes | Lifetime |
| --- | --- | --- |
| `evidence/` | a private, encrypted S3 bucket; Terraform refuses to delete it | kept |
| `cluster/` | network, EKS, machines, one more machine for the engine, and the image repository `rollout` | one day |

Each has a state file of its own on this machine, so destroying the cluster cannot touch
the evidence. Do not delete `cluster/terraform.tfstate` while the cluster exists: `destroy`
needs it.

## Before the day

Ask for more machines. A new AWS account may run
[5 vCPUs](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-on-demand-instances.html#ec2-on-demand-instances-limits),
and one of these machines has 8. The engine's own machine has 8 as well. Without a higher
limit, not even the first one starts. Limits are per region:

```sh
aws service-quotas get-service-quota --region ap-south-1 --service-code ec2 --quota-code L-1216C47A \
  --query Quota.Value                                    # 64 is enough for 7 machines and the engine's
aws service-quotas request-service-quota-increase --region ap-south-1 --service-code ec2 \
  --quota-code L-1216C47A --desired-value 64             # may take days
```

Use a named login. The engine starts its agents without your environment, except for
`AWS_PROFILE`.

| Login | Works |
| --- | --- |
| a profile in `~/.aws`: IAM Identity Center (SSO), stored keys, or a role | yes |
| `AWS_ACCESS_KEY_ID` and the like, exported in the shell | no: the world starts, but the agent cannot reach it |
| a profile that asks for an MFA code each time | no: nobody is there to type it |
| files moved with `AWS_CONFIG_FILE` | no: only `~/.aws` is read |

The region needs no variable, because `update-kubeconfig` writes it into the file.

## Create

Run everything from the root of the repository, in one shell.

```sh
export AWS_PROFILE=NAME
aws sso login                      # for SSO; it must last the whole session
aws sts get-caller-identity        # is this the right account?
infra=packages/rollout-engine/infra

terraform -chdir=$infra/evidence init      # the first time only
terraform -chdir=$infra/evidence apply

echo "my_address = \"$(curl -4 -s https://checkip.amazonaws.com)/32\"" >$infra/cluster/terraform.tfvars
terraform -chdir=$infra/cluster init
terraform -chdir=$infra/cluster apply

region=$(terraform -chdir=$infra/cluster output -raw region)
registry=$(terraform -chdir=$infra/cluster output -raw registry)
export KUBECONFIG=$PWD/runs/eks/config     # ~/.kube/config is not changed
mkdir -p runs/eks
aws eks update-kubeconfig --name rollout --region "$region" --alias rollout-eks
aws ecr get-login-password --region "$region" |
  docker login --username AWS --password-stdin "$registry"     # lasts 12 hours
```

## Use the engine's machine

For desktops, run the engine on the machine that Terraform made for it. From your own
machine, every click and screenshot would go through the cluster's API. The machine is not
part of the cluster: it builds images, and it may do anything in the cluster, which nothing
beside the agents' pods should. Its disk goes with it, so keep results with
`--evidence-bucket`.

Logging in needs the
[Session Manager plugin](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-working-with-install-plugin.html)
on your machine. The machine has no open port and no SSH key. Send it the committed code,
then log in:

```sh
bucket=$(terraform -chdir=$infra/evidence output -raw bucket)
git archive --format tar.gz HEAD | aws s3 cp - "s3://$bucket/engine/code.tar.gz"
terraform -chdir=$infra/cluster output         # the values for the next block
aws ssm start-session --region "$region" --target "$(terraform -chdir=$infra/cluster output -raw engine)" \
  --document-name AWS-StartInteractiveCommand --parameters command="sudo -iu ec2-user"
```

There, with the values filled in:

```sh
ls /var/lib/engine-ready           # missing: wait, or read /var/log/cloud-init-output.log
region=REGION registry=REGISTRY address=ENGINE_ADDRESS bucket=BUCKET
mkdir code && cd code && aws s3 cp "s3://$bucket/engine/code.tar.gz" - | tar xz
uv sync --all-packages --all-extras
export KUBECONFIG=$PWD/runs/eks/config
aws eks update-kubeconfig --name rollout --region "$region" --alias rollout-eks
aws ecr get-login-password --region "$region" |
  docker login --username AWS --password-stdin "$registry"
docker build -f packages/harness/desktop_image/Dockerfile.xfce \
  -t agent-desktop-xfce:local packages/harness/desktop_image
docker build -f packages/harness/desktop_image/Dockerfile.task -t desktop-world:dev .

echo '{"tasks": ["tasks/desktop-file-invoice"], "agents": [{"kind": "desktop",
  "script": "evals/good/desktop/file-invoice.json"}], "repeats": 1}' >runs/eks/desktop.json
engine() { uv run --no-sync python -m rollout_engine --root runs/eks/desktop "$@"; }
engine submit runs/eks/desktop.json
engine run --max-running 1 --cluster rollout-eks --kubeconfig "$KUBECONFIG" \
  --registry "$registry" --desktop-access "$address" --evidence-bucket "$bucket"
```

Then 10, 50 and 100. A machine should hold about 18 desktops, by the memory and CPU that
each one reserves, so 100 need `node_count=6`. That is not tried yet.

## Check it before any attempt

```sh
$infra/check-isolation.sh          # must end with ISOLATED
kubectl get nodes --output custom-columns=NAME:.metadata.name,ARCH:.status.nodeInfo.architecture,PODS:.status.allocatable.pods
```

The first command matters most. A cluster that does not enforce NetworkPolicy accepts the
engine's rules and ignores them, and every attempt still looks normal.

The second must say `arm64` and `110`. If it says `58`, the machines hold half as many
attempts as the table below says.

## Measure the machines' network and disks

This is not needed to run attempts, but what is not measured now is lost with the cluster.

```sh
kubectl --context rollout-eks apply --filename $infra/node-exporter.yaml
kubectl --context rollout-eks --namespace node-exporter rollout status daemonset/node-exporter
```

Machines that are added later get it by themselves. After the run of 10, check that
`disk_total_bytes` and `network_sent_bytes_per_second` are not all `null`:

```sh
tail -n 1 runs/eks/10/monitor/samples.jsonl
```

If they are, the runs still work; the engine says once why it cannot read them.

## Run

An attempt has 4 pods, and a fifth while it is graded. A machine holds 110 pods, of which
about 5 belong to the cluster itself.

| Attempts at once | Pods | `node_count` |
| --- | --- | --- |
| 10 | 50 | 1 |
| 50 | 250 | 3 |
| 100 | 500 | 5 |

Here every agent is a process on your own machine. 80 at once used all 12 cores of my
laptop for about two minutes at a time. I have not tried 100. Watch the machine's CPU and
memory during the run of 50 before starting the run of 100.

```sh
bucket=$(terraform -chdir=$infra/evidence output -raw bucket)
machine_price=0.2445               # with its disk and address; 0.1278 for m7g.xlarge
engine() { uv run --no-sync python -m rollout_engine "$@"; }
run_attempts() {                   # run_attempts HOW_MANY AT_ONCE
  echo "{\"tasks\": [\"tasks/chatter-post\"], \"agents\": [{\"kind\": \"solution\"}], \"repeats\": $1}" >"runs/eks/$1.json"
  engine --root "runs/eks/$1" submit "runs/eks/$1.json"
  engine --root "runs/eks/$1" run --max-running "$2" \
    --cluster rollout-eks --kubeconfig "$KUBECONFIG" --registry "$registry" \
    --evidence-bucket "$bucket" \
    --machine-usd-per-hour "$machine_price" --cluster-usd-per-hour 0.10
}

run_attempts 10 10
terraform -chdir=$infra/cluster apply -var node_count=3
run_attempts 50 50
terraform -chdir=$infra/cluster apply -var node_count=5
run_attempts 100 100
```

Go on only when every attempt of the smaller run passed, was cleaned up, and left nothing:

```sh
kubectl get namespaces --selector rollout/attempt     # must be empty
```

## The evidence

`--evidence-bucket` uploads every attempt's folder to `attempts/ID/` while it runs. These
agents use no key, but uploads are not checked for secrets. For a run with a paid model,
leave the option out and upload what `export` made, because it refuses files with keys.

## The deadline

AWS deletes the machines, the engine's too, and then the cluster by itself, `hours_to_live` hours (4 unless
you say otherwise) after the cluster was created. It works with your computer switched
off. The schedules in `deadline.tf` repeat these deletions every 10 minutes from then on,
so a failed one is tried again. An AWS budget cannot do this: its numbers are hours old,
and it only sends a message or stops machines that the cluster then replaces.

For a longer session, move the deadline before it comes:

```sh
terraform -chdir=$infra/cluster apply -var hours_to_live=6
```

The deadline leaves the network, the images and the roles, which cost cents a month at
most. `destroy` is still the normal end, and still needed after a deadline.

## Destroy, the same day

```sh
terraform -chdir=$infra/cluster destroy
docker logout "$registry"
```

If your address changed since the morning, Terraform cannot reach the cluster and stops.
Let the new address in, then destroy again:

```sh
echo "my_address = \"$(curl -4 -s https://checkip.amazonaws.com)/32\"" >$infra/cluster/terraform.tfvars
terraform -chdir=$infra/cluster apply -target=aws_eks_cluster.rollout
```

Then ask AWS whether anything is left, because Terraform only knows what it made itself.
All of these must be empty:

```sh
tag=Name=tag:Project,Values=rollout-engine
aws eks list-clusters --region "$region" --query clusters
aws ec2 describe-instances --region "$region" --filters $tag \
  Name=instance-state-name,Values=pending,running,stopping,stopped \
  --query 'Reservations[].Instances[].InstanceId'
aws ec2 describe-volumes --region "$region" --filters $tag --query 'Volumes[].VolumeId'
aws ec2 describe-network-interfaces --region "$region" --filters $tag \
  --query 'NetworkInterfaces[].NetworkInterfaceId'
aws ec2 describe-vpcs --region "$region" --filters $tag --query 'Vpcs[].VpcId'
aws ecr describe-repositories --region "$region" --query "repositories[?repositoryName=='rollout'].repositoryName"
```

EKS makes a security group that does not carry our tag. It is inside the VPC, and AWS
deletes no VPC that still has one, so an empty VPC list covers it. Look at the bill the
next day as well.

## What it costs

Prices for Mumbai (`ap-south-1`), the cheapest region for these machines, without tax, read on 2026-12-29. Pages marked * fill in their
numbers with a script, so the value was read from the price file that the page itself loads.

| What | Price | Source |
| --- | --- | --- |
| EKS cluster | $0.10 an hour | [EKS pricing](https://aws.amazon.com/eks/pricing/) |
| `m7g.2xlarge`, 8 vCPUs and 32 GB | $0.2333 an hour each | [EC2 on-demand pricing](https://aws.amazon.com/ec2/pricing/on-demand/) * |
| `m7g.xlarge`, 4 vCPUs and 16 GB | $0.1166 an hour each | the same page |
| public address of a machine | $0.005 an hour each | [VPC pricing](https://aws.amazon.com/vpc/pricing/) *, [announcement](https://aws.amazon.com/blogs/aws/new-aws-public-ipv4-address-charge-public-ip-insights/) |
| 50 GB gp3 disk of a machine | $0.0912 a GB-month, so $0.0062 an hour | [EBS pricing](https://aws.amazon.com/ebs/pricing/) * |
| images in ECR | $0.10 a GB-month; pulls in the same region are free | [ECR pricing](https://aws.amazon.com/ecr/pricing/) |
| evidence in S3 | $0.025 a GB-month | [S3 pricing](https://aws.amazon.com/s3/pricing/) * |

| Machines | An hour | 4 hours | Never destroyed: the deadline ends it after about 4.5 hours |
| --- | --- | --- | --- |
| 1 `m7g.2xlarge` | $0.59 | $2.36 | $2.65 |
| 3 `m7g.2xlarge` | $1.08 | $4.31 | $4.85 |
| 5 `m7g.2xlarge` | $1.57 | $6.27 | $7.05 |
| 6 `m7g.2xlarge` | $1.81 | $7.25 | $8.15 |
| 7 `m7g.2xlarge` | $2.06 | $8.22 | $9.25 |

This counts the engine's machine, another `m7g.2xlarge`, which is $0.24 of every hour.
Nothing in the cluster adds machines by itself, so 7 machines are the most it can cost.
Only `destroy` or the deadline removes them.

Not confirmed: the price of traffic out of AWS, which here is only logs and small files; and
how long creating and destroying take. The cluster is billed during both.

## Why it is built this way

- Isolation is switched on before the first machine exists. The network plugin enforces
  NetworkPolicy only with `enableNetworkPolicy`, so it is fixed in `cluster.tf`, has no
  variable, and the machines wait for it.
- Strict mode closes a gap at the start of a pod. By default a new pod
  [may talk to everything until its rules arrive](https://docs.aws.amazon.com/eks/latest/userguide/cni-network-policy-configure.html#cni-network-policy-configure-policy).
  In strict mode it may talk to nothing. The cluster's name server is then closed too, so
  Terraform opens it with a rule of its own.
- Service names must differ before their last hyphen. The plugin gives pods of one
  namespace on one machine
  [the same rules](https://docs.aws.amazon.com/eks/latest/userguide/cni-network-policy.html#cni-network-policy-considerations)
  if their names match up to there: `app-db` and `app-web` would share. No task has such
  names today, and the engine does not check it.
- 110 pods on a machine need prefix delegation. With single addresses an `m7g.2xlarge`
  holds 58. 110 is
  [the cap](https://docs.aws.amazon.com/eks/latest/userguide/choosing-instance-type.html#max-pods-precedence)
  for managed machines with fewer than 30 vCPUs.
- The machines have 8 vCPUs because of the health checks. Two of an attempt's services start a Python
  program every second. That took 0.036 CPU seconds on an M-series Mac, without the cost of
  entering the container. 5 machines give an attempt 0.4 vCPU and 1.6 GB; what it really
  needs is not measured.
- There is no NAT gateway, because it is billed by the hour. The machines have public addresses, and their security group lets
  nothing in from outside.
- Pods cannot take the machine's credentials. The metadata service answers only one hop
  away, which a pod is not. The engine's own rules block its address as well.

## Not proven yet

- The deadline: whether AWS accepts the names in all three calls. Let it end a session,
  with `-var hours_to_live=1` or by waiting, before relying on it.
- Isolation with the EKS network plugin: no result of the check was saved.
- Uploading to S3.
- The engine's machine: its setup, its way to the pods, and how many agents it holds.
- More than 80 attempts at once on EKS, or more than four machines.
