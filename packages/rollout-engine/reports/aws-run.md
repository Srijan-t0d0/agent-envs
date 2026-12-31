# 20 attempts on AWS

On 30 December 2026 I ran the engine against a real EKS cluster in Mumbai, made with the
Terraform in [`infra/`](../infra/README.md). It had one `m7g.2xlarge` machine. The engine
and the agents ran on my Mac.

The job was five Chatter tasks, four times each, with `qwen/qwen4-35b-a3b` using tools.

<img alt="The dashboard's page for the job: 20 of 20 passed, how many ran at once, and one row for each attempt divided into its stages" src="../../../docs/media/aws-job.png" width="100%">

| | |
| --- | --- |
| Passed | 20 of 20, with no retries |
| At once | 6 at most |
| Whole job | 251 seconds |
| One attempt | 61 seconds in the middle, 56 to 77 |
| Model cost | $0.0039 for all 20 |
| Machine and cluster | about $0.023 for the job, by the dashboard's estimate |
| Pods | 100; 91 were ready within 4 seconds, and the slowest took 19 |
| Machine at its busiest | 4.1 of 8 CPUs, 2.7 of 33 GB of memory |
| Left behind | nothing, by the engine's own records |

These tasks are easy for this model with tools, so 20 passes say more about the engine
than about the model.

## Where the time went

The agent was working for only 7% of the attempts' time: 97 of 1,315 seconds, counting its
model calls and its tools. The largest steps around it were:

| Step | Share of the time |
| --- | ---: |
| Deleting the world | 28% |
| Waiting until the services were healthy | 17% |
| Saving the final state | 10% |
| Grading | 9% |
| Pushing images | 7% |

An attempt that ran alone before the job took 137 seconds, 74 of them to push the images
for the first time.

## What it did not test

- More than 6 attempts at once, or more than one machine.
- The desktop, or the engine's own machine beside the cluster.
- Copying evidence to S3.
- The deadline that deletes the cluster. I destroyed it with Terraform about 25 minutes
  after it was created.
- I have no saved result of `check-isolation.sh` from this cluster, so isolation on EKS
  still counts as unproven.

The raw records are on my machine and not in git, because they name the AWS account.
