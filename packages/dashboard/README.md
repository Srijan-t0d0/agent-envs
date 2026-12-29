# Runs dashboard

A local web page for finding out why a run went wrong: the agent, the environment or
the model provider. It shows what the agent said and did at each step,
its screenshots, what it changed in the app, and what the grader objected to. It can also show the [rollout engine's](../rollout-engine/README.md) queue
and add work to it.

## Run

From the repository root, after `uv sync --all-packages --extra browser`:

```sh
uv run --no-sync dashboard jobs runs/desktop-harbor/jobs .local/chatter-calibrated/jobs \
  --evidence runs/desktop-harbor/attempts \
  --evidence .local/chatter-calibrated/worlds
```

Then open <http://127.0.0.1:8090>. Each folder must hold Harbor job folders. The
first run builds the page, which needs Node 22.18 or later; `--build` rebuilds it.
`--port` changes the port. The server listens on this machine only.

`--evidence` names a folder of attempts, which hold what a run kept outside its job:
desktop screenshots, and the Chatter database before and after. Only runs from before
29 December 2026 need it: newer ones keep both inside the trial.

`--engine` names the rollout engine's `--root` folder and adds the "Queue" page. The
folder must exist. Without this option, the dashboard only reads.

## Finding your way

**Environments → tasks → rollouts.** The first page lists each environment's tasks. A
task shows how each model did and every rollout, from all the jobs it ran in. "Jobs"
is the other way in: one batch at a time, updated live while it runs.

A rollout is one try at a task. Harbor calls it a trial, and so do the API and the
folders on disk.

Scripted checks are counted apart from rollouts, because most of them are meant to
fail. "4 of 4 as expected" means that good work passed and bad work failed, the last
time each script ran.
"Not as expected" is worth a look before any model's score: the grader may be wrong.

## Reading a rollout

- **Top:** where to look first, health checks of the environment, and leads that jump
  to the steps where something happened. "Hide" folds it to one line.
- **Left:** the task, then the transcript. "Problems" keeps only the steps worth a look.
- **Right:** the evidence. "Screen" marks what the agent did: a ring for a click, two
  for a double-click, an arrow for a drag or scroll, and a dashed grey ring for an
  action the harness refused. "After" outlines the area that changed.
- **Bottom:** the whole run as one bar, and a filmstrip with a dot where the agent
  acted. Use ← and → to move, space to play, and N for the next problem.

Detail is folded until you open it. A tool call shows its name and arguments on one
line, then its full arguments and result, then the raw JSON.

For typed text, the mark is where the agent *last clicked*. The runs do not record
which field had focus.

"Where to look first" follows these rules, in order:

| What the run recorded | Look at |
|---|---|
| No reward, and the model provider raised an error | Model provider |
| No reward for any other reason | Environment |
| A tool could not reach the app, even if the run was graded | Environment |
| A script that should pass failed, or one that should fail passed | Environment |
| Any other script or no-op run failed | Nothing: that is what such checks are for |
| Five or more inputs changed nothing on screen | Agent or environment |
| It failed and saved no steps | Agent or environment |
| Anything else that failed | Agent |

It is a lead, not a verdict. "Look at the agent" means no recorded sign points at the
environment; an app can still be confusing in a way no check here notices.

A change of fewer than 50 pixels, such as a blinking cursor, counts as no visible
change. A clock or scrollbar can cross that limit, so a dead click is sometimes missed.
Copying and moving the text cursor are not judged, because they show nothing.

"Unlike every passing run" counts the rows each run added to the app's database, and
compares them with passing trials of the same task in the same job.

## Watching a run

The first page lists what is "Running now", with each rollout's stage, turns, tokens
and cost so far. Open one and its transcript grows as the agent works. If you are at
the newest step it moves on with the run; if you are reading an earlier one it stays.

The MCP agent's steps arrive every two seconds. The desktop and Chatter agents save
theirs at the end, so until then only their stage shows.

## Performance

The "Performance" tab says what ran (model, provider, harness and its settings) and
what it took:

- **Time**: each stage, with the agent's time split into waiting for the model and
  running tools. Tool calls in one step overlap, so a step counts its real time once.
- **Tools**: calls, median, slowest and total for each tool.
- **Tokens and price**: input, how much of it was cached, output and reasoning.
- **CPU and memory**: two graphs over the run, divided into the agent's steps, and a
  table of what each step used. Point at either graph to read both at that moment.

CPU and memory need Harbor's plugin option when the job runs:

```sh
PYTHONPATH=evals .venv/bin/harbor run -c evals/jobs/gitea-qwen.yaml \
  --plugin run_recorder:RunRecorder
```

It samples the run's containers on the local Docker once a second, so numbers for a
step shorter than that are estimates. A browser running outside those containers is
not measured. Memory leaves out file cache the kernel can drop, like `docker stats`.

## The rollout engine's queue

```sh
uv run --no-sync dashboard runs/desktop-harbor/jobs --engine runs/engine
```

"Queue" counts the attempts by status and lists them, newest first. Open one to read it
with the same transcript, performance and files views as a rollout. Any file it has not
written yet is left out. The page updates itself while something is queued or running.

| Shown | What it says about the agent |
|---|---|
| Passed, Failed | The grader's verdict. |
| Agent stopped early | Its program ended before it was done, so this is not counted as failed. |
| Run broke | Nothing certain. Its program crashed or ran out of time, and there is no grade. |
| Model call failed | Nothing. The model's server was down or refused the call. |
| World did not start, Not graded | Nothing. The world broke. |
| Interrupted | Nothing. The engine stopped first. |
| Needs attention | Nothing. Part of the attempt may still run, and by default the engine starts no new work until you run `reconcile`. |

### Where an attempt's time went

An attempt's "Performance" tab shows its stages as a timeline, with the steps the engine
timed below them and the longest one marked. The bars start when the attempt leaves the
queue.

- **"Agent works" is from its first turn to its last,** taken from the agent's own log.
  Everything before that is "Prepare agent".
- **"Not measured"** is time that no step covers. It is shown because it can hide a problem.
- **Pods:** in a cluster, a table says when each found a machine, started and was ready.
  Kubernetes gives these in whole seconds.

### One job, live

The "Job" column of the queue opens a job's page. It updates itself until the job ends.

- **Worlds over time:** how many ran and waited, from the queue's own times.
- **Every attempt:** one row each on the same time axis, coloured by stage.
- **Pods:** how long they took to find a machine, pull the image, start and become ready,
  and which services and attempts used the network most.
- **Machines:** CPU and memory, waiting, network and disk of each machine, from the
  engine's `monitor/` folder. Waiting is the clearest sign of an overloaded machine.
- **Where the time went:** the share of each stage, and each step's median and slowest
  tenth. With fewer than 10 values, it shows the slowest one. Failed steps are left out.
- **Agent was working:** the seconds of "Agent works" divided by the seconds from leaving
  the queue to the end, over all finished attempts. `measure_working_share` defines it.
- **Problems:** Kubernetes warnings by reason, and attempts that broke or were run again.
  They are not counted as failures.

**The cost is an estimate:** the machine hours in the monitor's samples times the machine
price, plus the hours times the cluster price. Gaps of more than 30 seconds between
samples are not counted. If another job ran at the same time, the cost covers both. It
leaves out what a model costs. Without prices there is no cost, and a part that was not
measured says so.

"Cancel" stops a queued or running attempt. "Retry" queues a finished one again.
A retry, by you or by the engine, links to the attempt it replaces.
"Submit a job" takes tasks, one agent and up to 100 repeats, and says how many attempts
that makes. It offers only agents that cost nothing: the task's solution, nothing, or a
script in this repository. Use the command line for a paid model.

**The page only queues work.** Attempts run while `python -m rollout_engine ... run` does;
the page shows the command when attempts wait and none is running. It judges that by the
statuses, so after an engine was killed its attempts look as if they still run until the
next `run`.

The dashboard never imports the engine. It uses the engine's command line, and asks for
the status at most once in two seconds, however many pages are open.

## What the numbers mean

| Status | Meaning |
|---|---|
| Passed | The verifier recorded a reward of 1. |
| Failed | The verifier recorded a lower reward. |
| No result | No reward: the trial hit an exception, or ended without a grade. |
| Running | The trial has no result yet and its job is still active. |
| Cancelled | The trial was cancelled. |

- "8 of 9 + 1 no result" is 8 passes in 9 graded trials. A trial with no result is
  never counted as a failure.
- A cost that was not recorded says so. Totals state how many trials they cover.
- Rows group trials by task, agent and model. Scripted checks use the same agent for
  good and bad scripts, so their rows mix the two.
- Harbor leaves `finished_at` empty for both a running job and a killed one. A job
  with no new writes for an hour is shown as "Stopped early".

## Compared with `harbor view`

`harbor view` (0.25.0) also browses jobs and trials, and can start and stop runs,
compare jobs, upload and delete. This page adds four things for the runs here:

- **A diagnosis.** It checks the environment's health and points at suspect steps.
- **Every past run.** Harbor's trajectory view reads `agent/trajectory.json`, which these
  agents write since 29 December 2026. This page reads their own `episode.jsonl` and
  `trajectory.jsonl`, so it also shows older runs and the desktop agent's screenshots.
- **No result kept apart from failure.** For the 10 desktop file trials (8 passed,
  1 failed, 1 no result), Harbor's task list gives an average reward of 0.8, which
  counts the missing result as 0. This page shows 8 of 9 and 1 no result.
- **It cannot change a job.** Nothing here writes to Harbor's folders. Only the rollout
  engine's queue can be changed, and only with `--engine`.

## Modules

Python, in `src/dashboard/`:

| Module | Job |
|---|---|
| `__main__.py` | Reads the command line, builds the page if needed, starts the server. |
| `app.py` | The HTTP routes. |
| `write_protection.py` | Lets only this page change the queue. |
| `engine_routes.py` | The HTTP routes about the rollout engine. |
| `engine_queue.py` | The engine's queue; the only module that runs its command line. |
| `attempt_store.py` | Finds the engine's attempts and their folders. |
| `attempt_reader.py` | Describes one attempt from its queue row and its folder. |
| `attempt_timeline.py` | Lays out one attempt's stages, steps and unmeasured time. |
| `attempt_records.py` | Reads what a job's page needs of each attempt, and a finished one only once. |
| `engine_job.py` | Adds up one job: its speed, and how long each step takes. |
| `job_window.py` | Finds when a job ran, and counts its worlds at each moment. |
| `job_waterfall.py` | Places every attempt's stages on the job's time axis. |
| `job_cost.py` | Estimates what a job's machines and cluster cost. |
| `job_problems.py` | Groups warnings, and lists attempts that broke or were run again. |
| `job_network.py` | Finds which services and attempts used the network most. |
| `pod_report.py` | Adds up how long pods took to start, and where they ran. |
| `machine_report.py` | Lays out what each machine was measured to do. |
| `monitor_files.py` | Reads the samples, warnings and prices that the engine saves. |
| `network_use.py` | Turns network counters into amounts and speeds. |
| `typical_time.py` | Describes many durations by their median and the slow ones. |
| `engine_job_models.py` | The shapes the API returns about one engine job. |
| `job_planner.py` | Offers tasks and scripts, and checks a job before it is queued. |
| `engine_models.py` | The shapes the API returns about the engine. |
| `response_security.py` | Allowed hosts and response security headers. |
| `environments.py` | Groups rollouts by environment and task. |
| `script_checks.py` | Knows which scripts should pass and which should fail. |
| `job_store.py` | Finds jobs and trials in the given folders and reads them. |
| `trial_reader.py` | Reads one trial folder. |
| `evidence.py` | Finds a trial's trajectory, screenshots and attempt folder. |
| `trajectory.py` | Turns both trajectory formats into one list of steps. |
| `step_outcome.py` | Reads what one step did and how it ended. |
| `screen_changes.py` | Compares a step's screenshots. |
| `world_changes.py` | Compares the app's database before and after a run. |
| `grade_differences.py` | Reads what the graders say is wrong. |
| `run_record.py` | What a diagnosis may use about a run, and the facts it rests on. |
| `diagnosis.py` | Decides where to look first, and what the grader left unsaid. |
| `health_checks.py` | Checks the parts around the agent. |
| `leads.py` | Lists what is worth a look, with its steps. |
| `performance.py` | Adds up what a run took. |
| `resources.py` | Reads CPU and memory samples and shares them out over the steps. |
| `progress.py` | Reads which stage a run is in, and when it began. |
| `live.py` | Describes a rollout from the steps saved so far. |
| `status.py` | Decides job states and trial statuses. |
| `totals.py` | Adds up counts, costs and comparison groups. |
| `job_feed.py` | Numbers status changes so a client can resume. |
| `job_event_stream.py` | Follows jobs on disk and yields their changes. |
| `file_response.py` | Sends a run's file so that a browser cannot run it. |
| `errors.py` | Failures that become an answer for the reader. |
| `files.py` | Safe file access: path checks, listing, media types. |
| `json_values.py` | Takes typed values out of untrusted JSON. |
| `models.py` | The shapes the API returns. |
| `openapi.py` | Prints the API schema. |

TypeScript, in `apps/dashboard-web/src/`:

| Module | Job |
|---|---|
| `main.tsx`, `App.tsx` | Start the page and pick what to show for the address. |
| `pages/` | One file per page: environments, task, rollout, jobs, one job, queue, attempt, engine job, submit. |
| `environments/` | The table of tasks. |
| `rollouts/` | Lists of rollouts: table, filter, results by model, likely cause. |
| `rollout/` | One rollout: diagnosis, transcript, evidence tabs, timeline. |
| `engine/` | The engine's queue: statuses, table, one attempt, the job form. |
| `engine-job/` | One engine job: headline, worlds, waterfall, pods, machines, problems. |
| `performance/` | The Performance tab: time, tools, tokens, and the usage graphs. |
| `entities/` | One component for each thing a run records: message, reasoning, tool call, screen action, error, JSON, code. |
| `shared/` | Badges, labels, notices and `Disclosure`, the one way detail folds. |
| `lib/` | Addresses, requests, live updates, formatting and the colour theme. |
| `components/ui/` | shadcn/ui components, added with `npx shadcn add`. |
| `client/` | Generated. Do not edit. |

## Live updates

`GET /api/jobs/{job_id}/events` sends a job's status changes as server-sent events.
Ids increase, and a client that reconnects with `Last-Event-ID` gets what it missed.
If the server restarted or the id is too old, it gets a `snapshot` event instead.
The page treats every event as a cue to read the job again, so the REST answer is
always what is shown.

## Files are untrusted

Agents and tools wrote the text and files, so the page only shows text as text.
File paths cannot leave the trial or its attempt folder, and symlinks are refused.
Hidden files, such as a desktop's VNC password, are not listed or served.
Only images and plain text open in the browser; anything else downloads.

## Who may change the queue

The server has no login, so another website open in your browser could send it requests.
A request that changes something must be a POST with JSON, and its `Origin` must equal
its `Host`, which must be this machine. Attempt ids must be 32 hex characters, and task
and script paths must stay inside the repository. Tokens and owners in the queue are
dropped as soon as a row is read.

## Change it

```sh
uv run --no-sync pytest packages/dashboard/tests
npm --prefix apps/dashboard-web run client        # after an API change
npm --prefix apps/dashboard-web run client:check  # fails if the client is out of date
npm --prefix apps/dashboard-web run spacing:check # one spacing scale, see styles.css
npm --prefix apps/dashboard-web run build
```
