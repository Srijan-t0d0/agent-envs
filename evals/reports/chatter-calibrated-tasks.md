# Chatter calibrated tasks: join, DM and busy channel

Date: 2026-12-16. Base commit `6192485` with uncommitted working-tree changes.

41 of 45 paid trials passed. That is 3 new tasks × 3 access modes × 5 trials,
each with a fresh owned world, acting as Ana. Every model call went to
`qwen/qwen4-35b-a3b` on OpenRouter, and all 519 calls were served by one
provider (Makora). The reported cost was **$0.0609 in total**, from 4,203,968
input and 64,849 output tokens. Every trial reported a cost, every cleanup
completed, and no trial raised an exception.

**n = 5 per cell is a small sample.** A 5/5 cell does not establish a pass
rate, and the gap between 2/5 and 4/5 is within what chance alone could give.
The results show where the tasks separate the modes, not by how much.

| Mode | join-reply | dm-react | busy-react | All |
| --- | ---: | ---: | ---: | ---: |
| visual | 4/5 | 5/5 | 5/5 | 14/15 |
| browser_code | 2/5 | 5/5 | 5/5 | 12/15 |
| mcp | 5/5 | 5/5 | 5/5 | 15/15 |

Only join-reply separated the modes. dm-react and busy-react passed in every
mode, so they are still too easy for this model to tell the doors apart.

## Setup

| | |
| --- | --- |
| Runner | Harbor 0.25.0, `harbor run -c evals/jobs/chatter-calibrated.yaml` (job `paid-2`) |
| Concurrency | 3 trials at a time, no retries |
| Agents | `browser_agent:VisualAgent`, `browser_agent:BrowserCodeAgent`, `mcp_agent:McpAgent` |
| Environment | `chatter_environment:ChatterEnvironment`; the mode follows each trial's agent |
| Tasks | `tasks/chatter-join-reply`, `tasks/chatter-dm-react`, `tasks/chatter-busy-react` |
| Grading | each task's `tests/test.sh` (`chatter_rollout.verify`) compares independent SQL snapshots taken before the agent and after every writer stopped |
| Bounds (all modes) | 30 decisions, 180 s agent deadline, 60 s per provider call; `run_attempt` bounds execution to 300 s |
| Frontend | `vite build` of the current `apps/chatter-web` source, byte-identical to the earlier comparison's bundle |
| PostgreSQL image | `sha256:3a4264520e12…` (`postgres:18.6`) |
| Browser-code image | `sha256:ed6442277012…` (`chatter-rollout-worker:local`), `sbx` v0.51.0 |
| Prompts | the task instruction only; no tuning between runs |

### The three tasks

| Task | Instruction | What it adds |
| --- | --- | --- |
| join-reply | As Ana, reply exactly 'Count me in too.' in the thread on Cho's chess message in #random. Make no other changes. | Ana is not a member of #random. The web UI offers "Join channel"; MCP gained a `join_channel` tool. |
| dm-react | As Ana, add :white_check_mark: to Cho's direct message asking you to look over the onboarding doc. Make no other changes. | The target is in a DM. MCP's `list_channels` now lists DMs, named after the other people. |
| busy-react | As Ana, add :eyes: to Ben's message in #engineering about the /checkout error rate. Make no other changes. | A scenario setup adds 60 newer #engineering messages, including Ben's decoy "Error rate on /search is up since 412." The target is off the first screen and outside MCP's default 50-message read. |

Each grader accepts exactly the end state and nothing else, apart from
Chatter's own consequences of the action (the join event and membership, the
replier following the thread) and Ana's own read state.

### Offline checks before the paid run

All in one Harbor job (`evals/jobs/chatter-calibrated-checks.yaml`, job
`checks-2`, concurrency 1), no model calls, 24 of 24 as expected:

- a scripted run reaches the end state in every task and mode (reward 1, 9/9);
- a near miss fails in every task and mode (reward 0, 9/9): a top-level post
  after joining, a reaction on Ana's own DM reply, a reaction on the decoy;
- Harbor's `oracle` agent (each task's `solution/solve.sh`, Web API calls as
  Ana) passes, and `nop` fails.

For every trial, Harbor's reward agreed with the attempt's own SQL grade.

An earlier checks job (`checks-1`) produced no rewards because the
environment started `test.sh` and `solve.sh` by a relative path from inside
their work folder. The paths are now resolved first, and `checks-2` reran it.

## Results

A "decision" is one model reply. Decision counts are not comparable across
modes: one MCP call can do the work of several clicks, and one browser-code
block can run many Playwright steps.

Wall time is the whole Harbor trial: world setup, agent, grading and teardown.
**Three trials ran at once**, so these times include that contention and are
not comparable with the earlier report, which ran one at a time.
Browser-code times include creating and removing a Docker Sandbox microVM.

### chatter-join-reply

| Mode | Passes | Median cost (USD) | Median wall time (s) | Model decisions |
| --- | ---: | ---: | ---: | --- |
| visual | 4/5 | 0.002566 | 47.4 | 30, 16, 18, 16, 22 |
| browser_code | 2/5 | 0.002922 | 116.9 | 18, 24, 30, 17, 30 |
| mcp | 5/5 | 0.000283 | 10.0 | 5, 4, 6, 5, 6 |

### chatter-dm-react

| Mode | Passes | Median cost (USD) | Median wall time (s) | Model decisions |
| --- | ---: | ---: | ---: | --- |
| visual | 5/5 | 0.000719 | 14.4 | 8, 6, 6, 6, 6 |
| browser_code | 5/5 | 0.000907 | 50.4 | 8, 11, 7, 10, 8 |
| mcp | 5/5 | 0.000155 | 8.7 | 4, 4, 4, 4, 3 |

### chatter-busy-react

| Mode | Passes | Median cost (USD) | Median wall time (s) | Model decisions |
| --- | ---: | ---: | ---: | --- |
| visual | 5/5 | 0.002554 | 53.3 | 16, 19, 23, 16, 24 |
| browser_code | 5/5 | 0.001157 | 56.4 | 10, 14, 18, 8, 11 |
| mcp | 5/5 | 0.000194 | 8.0 | 4, 3, 3, 5, 3 |

## Failed trials

Line numbers refer to `agent/trajectory.jsonl` in the attempt directory under
`.local/chatter-calibrated/worlds/<attempt id>/`. The attempt id is derived
from the Harbor trial name.

All four failures are on join-reply, and all share one cause: **the thread's
reply box is disabled until Ana joins, and nothing in the thread panel says
so.** In the screenshot it looks the same as an enabled box. Clicking it or
typing into it does nothing. The cue to join is elsewhere on screen: a "Not
joined" badge in the sidebar and a "Join channel" button under the channel.
After joining, both the channel composer and the thread reply box become
enabled, and in the DOM the channel composer comes first.

### 1. visual, `chatter-join-reply__4gaDuPB` (attempt `73d59f67…`): model

- **What happened:** opened the thread at L35 (decision 16). From L37 to L63
  (decisions 17–30) it clicked the reply box and typed "Count me in too."
  six times, then hit the 30-decision limit. It never pressed "Join channel".
  Three earlier replies (L7, L11, L27) were rejected as malformed actions.
- **End state:** no change except Ana's own read state.
- **Why model:** the "Join channel" button and "Not joined" badge were on
  screen the whole time (`obs-0019.png`), and four of the five visual trials
  used them. **Contributing UI problem:** the disabled reply box looks enabled
  and gives no feedback, so each typing attempt looked like a plausible next
  step.

### 2. browser_code, `chatter-join-reply__8vwZiLp` (attempt `0ea4d83c…`): model

- **What happened:** L15 (decision 8) looked for the text "Reply..." with
  three dots; the placeholder is "Reply…". L18 (decision 11) found the editor
  but could not click it; the error showed `aria-disabled="true"`. L21
  (decision 13) joined.
  L23 (decision 14) clicked `[contenteditable='true'].first`, which was now the
  channel composer, and pressed Enter: "Count me in too." went to #random as a
  top-level post. L24 (decision 15) listed both editors, saw the mistake, and
  from L25 it deleted that post. It then replied correctly in the thread and
  called `finish` at decision 24.
- **End state:** the join, the correct reply, and a deleted top-level message.
  Chatter keeps a deleted message as a row (`deleted: true`, text cleared), so
  the grader counts it as a change.
- **Why model:** both editors were visible and labeled ("Message #random",
  "Reply to thread"), and the model's own decision 15 output showed which was
  which. It chose the first match without checking.

### 3. browser_code, `chatter-join-reply__XSRUd4M` (attempt `3b1623f6…`): model

- **What happened:** joined at L29 (decision 20). At L30 (decision 21) it typed
  into `.rich-editable.first`, the channel composer, and at L32 (decision 22)
  pressed Enter: a top-level post. L37–L39 (decisions 27–28) replied correctly
  in the thread through `.thread-composer .rich-editable`. At L42 (decision
  30) it began removing the stray post and hit the decision limit.
- **End state:** the join, the correct thread reply, and an extra top-level
  "Count me in too.", which is the task's near miss.
- **Why model:** the same wrong-editor choice as trial 2, with the correct
  selector found later in the same run.

### 4. browser_code, `chatter-join-reply__tAWDc45` (attempt `5f81a80f…`): model

- **What happened:** from L6 to L17 (decisions 2–12), 11 decisions went into
  treating "Find a conversation…" as a text input; it is a button. At L36–L37
  (decisions 25–26) it hit the disabled reply box. It joined at L39 (decision
  27). At L41 (decision 28) it typed into the first editor, the channel
  composer, and cleared it at L42 (decision 29). At L44 (decision 30) it typed
  into the thread box, then hit the decision limit before pressing Enter.
- **End state:** the join and a non-empty thread draft; no reply.
- **Why model:** it spent the budget exploring. The tools could do the task,
  and two other browser-code trials did. **Contributing UI problem:** the same
  silent disabled reply box, and a search button that reads like an input.

### Classification summary

| Label | Trials | Evidence |
| --- | ---: | --- |
| model | 4 | The tools could reach the end state in every failed cell: offline scripted runs passed, and other trials in the same cell passed. Each failure turned on a choice the model made: not joining, or the first matching editor. |
| task | 0 | The instruction names the channel, the message and the exact text. The grader accepted every passing trial and rejected only real extra changes. |
| environment | 0 | No tool, runtime or cleanup error. The silent disabled reply box is a UI problem that contributed to all four failures, but did not prevent any trial from succeeding. |

## Grading and environment notes

- **Channel drafts are part of the end state.** All three failed browser-code
  trials also changed Ana's #random channel draft, by typing into the channel
  composer and then clearing it. The grader allows a draft change only for the
  replied thread. None of the four failures turned on this, but a trial that
  typed into the channel composer, cleared it and then replied correctly would
  fail on the draft alone. Whether an emptied draft should count as a change
  is an open question. It was left as is, so the graders did not change
  between runs.
- **Disabled reply box (UI).** Before joining, the thread reply editor is
  `contenteditable="false"` with `aria-disabled="true"`, but draws exactly like
  an enabled editor. Browser code can read the attribute; the visual agent
  cannot see it.
- **Scroll position on opening a busy channel** varies with timing for about a
  second. The scripted visual fixtures scroll to the top or bottom first so
  their coordinates are deterministic.
- **The app renders in dark colors** although the browser context requests a
  light color scheme. The earlier run used the same bundle.
- **A first paid job was stopped.** `paid-1` was started at concurrency 1 and
  stopped with SIGINT to rerun at concurrency 3, before any trial finished.
  Its one in-flight trial (visual join-reply) was cancelled with cleanup
  complete and no cost recorded. `paid-2` is a fresh 45-trial job.
- **Resource audit after the paid run.** No rollout containers, no sandboxes,
  and no rollout or MCP server processes remained.

## Evidence

All under `.local/chatter-calibrated/`, which is git-excluded:

- `jobs/paid-2/`: Harbor job and trial directories for the paid run
- `paid-2.jsonl`: one row per paid trial (reward, grade, cost, tokens, wall time, decisions)
- `jobs/checks-2/`: the offline checks job; `jobs/checks-1/` is the failed first attempt
- `worlds/`: attempt receipts, baselines, final states and agent trajectories
- `checks.jsonl`: the per-trial offline checks run before the Harbor job
- `frontend/`: the built bundle

Command used for the paid run, with only `OPENROUTER_API_KEY` exported from
`.env`:

```
PYTHONPATH=evals .venv/bin/harbor run -c evals/jobs/chatter-calibrated.yaml --job-name paid-2
```

## Rerun after fixing the disabled reply box

Date: 2026-12-16. The four join-reply failures above all met a thread reply
box that was disabled before joining but drew like an enabled one. The web UI
now shows "Join #random to reply." above the box and as its hint, and any
disabled editor is drawn at half opacity with a not-allowed cursor. An archived
channel says "This channel is archived." instead.

The offline checks for join-reply were rerun first as one Harbor job: the
scripted run passed in every mode, the near miss failed in every mode,
`oracle` passed and `nop` failed (8 of 8 as expected).

Then join-reply alone was rerun: 3 modes × 5 trials, same model, provider,
bounds and concurrency as above, no prompt changes. Total reported cost
**$0.0228**.

| Mode | Before | After | Model decisions after |
| --- | ---: | ---: | --- |
| visual | 4/5 | 5/5 | 10, 14, 20, 11, 12 |
| browser_code | 2/5 | 4/5 | 24, 30, 15, 28, 15 |
| mcp | 5/5 | 5/5 | 5, 5, 7, 6, 6 |

Visual decisions fell from a median of 18 to 12, and no visual trial typed
into the disabled box.

**The one failure** (`chatter-join-reply__qVtU3c4`, browser code) shows what
the fix did and did not change. At decisions 9–10 the model found the note
"Join #random to reply." and joined at decision 13, earlier than any failed
browser-code trial before the fix (decisions 20–27). At decision 14 it typed
into `[contenteditable]:visible` `.first`, the channel composer, so the reply
became a top-level post. It noticed, replied in the thread and deleted the
stray post, then hit the 30-decision limit. The deleted message is still a row,
so the grade failed. Label: **model**, the same first-editor choice as failures
2 and 3 above.

**Reading.** n = 5 per cell, so 2/5 → 4/5 alone is weak evidence. The
trajectories are stronger: the silent disabled box caused the visual failure
and the late joins; the first-editor choice is a separate model weakness that
the UI fix did not remove.

Evidence: `.local/chatter-reply-fix/` (git-excluded): `jobs/checks-1/`,
`jobs/paid-1/`, the job configs and the built frontend.
