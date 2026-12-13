# Chatter access modes: visual, browser code and MCP

Date: 2026-12-14. Base commit `1fb308b` with uncommitted working-tree changes.

All 27 paid trials passed the independent SQL grade and completed cleanup.
That is 3 tasks × 3 modes × 3 trials, each with a fresh owned world, acting as
Ana. Every model call went to `qwen/qwen4-35b-a3b` on OpenRouter, served by one
provider (Makora). The reported cost was **$0.0127 in total**, from 474,596
input and 12,660 output tokens. Every trial reported a cost.

**n = 3 per cell is a small sample.** Three passes out of three do not
establish a pass rate. They show only that each door can be completed with
this model on these three tasks.

## Setup

| | |
| --- | --- |
| Runner | Harbor 0.25.0 `Trial`, `chatter_environment:ChatterEnvironment` |
| Agents | `browser_agent:VisualAgent`, `browser_agent:BrowserCodeAgent`, `mcp_agent:McpAgent` |
| Tasks | `tasks/chatter-post`, `tasks/chatter-thread-reply`, `tasks/chatter-react` |
| Bounds (all modes) | 30 decisions, 180 s agent deadline, 60 s per provider call; `run_attempt` bounds execution to 300 s |
| Frontend | built from the current `apps/chatter-web` source with `vite build` |
| PostgreSQL image | `sha256:3a4264520e12…` (`postgres:18.6`) |
| Browser-code image | `sha256:ed6442277012…` (`chatter-rollout-worker:local`), `sbx` v0.51.0, global policy `balanced` |
| Prompts | the task instruction only; no tuning between runs |

The MCP mode gives the model six tools: `list_channels`, `read_channel`,
`read_thread`, `search_messages`, `post_message` and `add_reaction`. Each tool
makes one call to Chatter's Web API through the attempt's own app, which adds
Ana's credential exactly as it does for the web UI. Neither the MCP server nor
the model holds a token. A search over all trial and attempt artifacts found no
token.

## Results

A "decision" is one model reply. Decision counts are not comparable across
modes. One MCP call can do the work of several clicks, and one browser-code
block can run many Playwright steps. The counts are given for context only.

### chatter-post

Post exactly 'Owned synthetic rollout message.' in #general.

| Mode | Passes | Median cost (USD) | Median wall time (s) | Model decisions |
| --- | ---: | ---: | ---: | --- |
| visual | 3/3 | 0.000465 | 16.4 | 4, 5, 6 |
| browser_code | 3/3 | 0.000309 | 47.0 | 3, 7, 3 |
| mcp | 3/3 | 0.000155 | 8.9 | 3, 3, 3 |

### chatter-thread-reply

Reply exactly 'See you at 10:30.' in Ben's standup thread in #general.

| Mode | Passes | Median cost (USD) | Median wall time (s) | Model decisions |
| --- | ---: | ---: | ---: | --- |
| visual | 3/3 | 0.000655 | 23.3 | 6, 6, 6 |
| browser_code | 3/3 | 0.000644 | 72.0 | 6, 6, 7 |
| mcp | 3/3 | 0.000213 | 9.6 | 4, 4, 4 |

### chatter-react

Add :eyes: to Ben's #engineering message about the /checkout error rate.

| Mode | Passes | Median cost (USD) | Median wall time (s) | Model decisions |
| --- | ---: | ---: | ---: | --- |
| visual | 3/3 | 0.000667 | 18.1 | 6, 6, 6 |
| browser_code | 3/3 | 0.000728 | 63.8 | 7, 10, 9 |
| mcp | 3/3 | 0.000177 | 7.7 | 3, 3, 3 |

Wall time is the whole Harbor trial: world setup, agent, grading and teardown.
Browser-code times include creating and removing a Docker Sandbox microVM,
which takes about 30 s even for a scripted run. So these times compare the
cost of each door as built here, not only model speed.

## Failed trials

None. No trial in any cell failed, so no failure classification applies.

## Errors the model recovered from

These happened inside passing trials. They are recorded because they show
where each door gave the model friction. Line numbers refer to
`agent/browser/trajectory.jsonl` in each trial directory under
`.local/chatter-access-modes/trials/`.

- **Browser code: placeholder selectors (tool/UI affordance).** The composers are
  contenteditable editors with an accessible name (`Message #general`, `Reply to
  thread`) and visible hint text, but no `placeholder` attribute. Four trials
  first tried a placeholder locator, which timed out after 10 s, and then
  recovered. The failed attempts:
  - `post-browser_code-980a95f3`, L6: `get_by_placeholder("Message #general")`
  - `thread-reply-browser_code-b665153c`, L8: `textarea[placeholder='Reply...']`
  - `thread-reply-browser_code-85c617af`, L8: `get_by_placeholder("Reply...")`
  - `thread-reply-browser_code-eb4a45e5`, L8: `get_by_placeholder("Reply...")`

  Each timeout cost one decision plus the 10 s wait. This explains most of the
  extra browser-code wall time on the thread-reply task.
- **Browser code: protocol (model choice).** In `react-browser_code-fe30a338`
  at L18, the runner rejected one reply because it was not exactly one tool call
  ("exactly one execute_browser_code or finish call is required"). The next
  decision complied.
- **Browser code: Python error (model choice).** In
  `react-browser_code-af057fb9` at L4, the model indexed an un-awaited coroutine
  (`TypeError: 'coroutine' object is not subscriptable`) and fixed it on the
  next decision.
- **Visual and MCP.** No execution errors were reported. In MCP mode no tool
  returned `{"ok": false}`. The model found each target in one or two reads:
  `list_channels` then `read_channel`, `search_messages` or `read_thread`, and
  then made exactly one write.

## Grading and environment notes

- **The graders allow two kinds of change beyond the target.** First, Chatter's
  own consequence of a thread reply: the poster follows the thread
  (`chat_post_message` → `auto_follow`). Second, changes to the acting user's own
  read state (`read_marker`, `activity_mark`). The web UI writes that state
  when a conversation is viewed and when Activity is first loaded. Posting
  writes it too. The API door writes neither. Without this allowance, a correct
  visual post failed in an offline scripted trial (an `activity_mark` row only).
  Other users' read state, drafts, messages and reactions are still checked
  exactly.
- **Offline checks before the paid run.** Nine scripted trials, one per task
  and mode, passed. One scripted wrong-target trial per task failed the grade
  as intended. Tests show that a do-nothing run fails for every scenario.
- **The first scripted browser-code trial failed for an environment reason.**
  `sbx` had no global network policy, so sandbox creation failed. The operator
  initialized it to `balanced`, the policy recorded in
  `packages/harness/reports/docker-sandboxes.md`. The retained PostgreSQL
  container from that attempt was removed by its exact ID after checking its
  label and confirming no processes remained. The removal is recorded in the
  attempt's `operator-recovery.json`.
- **Frontend typecheck.** The committed frontend fails `tsc --noEmit` with
  pre-existing errors (`ChannelView.tsx`, `Profile.tsx`, `RichEditor.tsx` and
  others). The bundle was built with `vite build` only.
- **Resource audit after the paid run.** No rollout containers, no sandboxes
  and no rollout or MCP server processes remained. Every receipt reports
  cleanup `complete` with no residual resources.

## Evidence

All under `.local/chatter-access-modes/`, which is git-excluded:

- `model.jsonl`: one row per paid trial
- `scripted-2.jsonl`, `scripted-browser_code.jsonl`, `wrong.jsonl`: offline trials
- `scripted.jsonl`: the first run, including the failed browser-code attempt
- `trials/`: Harbor trial directories
- `worlds/`: owned attempt receipts, baselines and final states
- `run_trials.py`: the runner

Command used for the paid run, with only `OPENROUTER_API_KEY` exported from `.env`:

```
PYTHONPATH=evals .venv/bin/python .local/chatter-access-modes/run_trials.py \
  model .local/chatter-access-modes/model.jsonl qwen/qwen4-35b-a3b 3
```
