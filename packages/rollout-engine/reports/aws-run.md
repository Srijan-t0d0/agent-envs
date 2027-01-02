# 165 attempts on AWS, 80 at a time

On 2 January 2027 I ran the engine against a real EKS cluster in Mumbai, made with the
Terraform in [`infra/`](../infra/README.md). It had four `m7g.2xlarge` machines, with 8 CPUs
each. The engine and the agents ran on my laptop.

The job was every task in this repository, 11 times each, with `qwen/qwen4-35b-a3b`.

<img alt="The dashboard's page for the job: 142 of 151 graded attempts passed, 80 ran at once, and one row for each attempt divided into its stages" src="../../../docs/media/aws-job.png" width="100%">

| | |
| --- | --- |
| Passed | 142 |
| Failed | 9 |
| Broke, so not counted as failed | 14, with no retries |
| At once | 80 at most |
| Whole job | 16 minutes 12 seconds |
| Model cost | $0.22 for all 165 |
| Machines and cluster | about $0.29 for the job, by the dashboard's estimate |
| Pods | 682, at most 237 running at once |
| Busiest machine on AWS | 5.5 of 8 CPUs, 8.6 of 33 GB of memory |
| My laptop | 12 of 12 CPUs |

## What broke

My laptop pushed the images and ran all 80 agents. Twice it used all 12 cores, for one to two
minutes each time. Near the end it lost its connection.

| Attempts | What happened |
| ---: | --- |
| 11 | lost the connection to their world, all in the last minute |
| 1 | a call to the model timed out, in the same minute |
| 2 | ran out of time |

## What failed

| Task | Passed | Failed | Broke |
| --- | ---: | ---: | ---: |
| `gitea-weekly-review` | 4 | 7 | 0 |
| `desktop-expense-claim` | 4 | 1 | 6 |
| `desktop-invoice-handoff` | 5 | 1 | 5 |
| `desktop-file-invoice` | 10 | 0 | 1 |
| `chatter-busy-react` | 10 | 0 | 1 |
| `triage-damaged-box` | 10 | 0 | 1 |
| the other nine tasks | 99 | 0 | 0 |

Desktop attempts take the longest, so most of those still running when the connection was
lost were desktops. That leaves only 5 or 6 graded attempts for two of the desktop tasks.

## Where the time went

| Stage | Share of the attempts' time |
| --- | ---: |
| The agent working | 38% |
| Starting the world | 25% |
| Grading | 21% |
| Preparing the agent | 8% |
| Deleting the world | 8% |

The slowest step of starting a world was pushing its images from the laptop, with a median
of 47 seconds. Creating the pods took 3 seconds.

## The first run: 20 attempts

On 30 December 2026 I ran five Chatter tasks, four times each, on one machine, 6 at a time.
All 20 passed in 251 seconds. These tasks are short, so the agent was working for only 7% of
the time, and deleting the worlds took 28%.

The raw records of both runs are on my machine and not in git, because they name the AWS
account.
