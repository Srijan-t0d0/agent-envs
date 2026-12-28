# Gitea tasks, 2026-12-28

Four issue-tracker tasks on a real Gitea server, through seven MCP tools. Unless a
table says otherwise the model is `qwen/qwen4-35b-a3b`, with no pinned provider.
Jobs: `evals/jobs/gitea-qwen.yaml` and `evals/jobs/gitea-weekly-review-qwen.yaml`.

## Results

| Task | Model | Passed | Median turns | Median time | Cost |
| --- | --- | ---: | ---: | ---: | ---: |
| `gitea-close-stale-issues` | Qwen | 11 of 11 | 5 | 14 s | $0.014 |
| `gitea-assign-owners` | Qwen | 10 of 11 | 4 | 8 s | $0.004 |
| `gitea-triage-new-issues`, current wording | Qwen | 5 of 5 | 5 | 13 s | $0.007 |
| `gitea-weekly-review` | Qwen | 7 of 10 | 16 | 80 s | $0.116 |
| `gitea-weekly-review` | `deepseek/deepseek-v4.1-flash` | 3 of 5 | 23 | 166 s | $0.086 |

The samples are small: 7 of 10 fits a true rate anywhere from about 35% to 93%, and
3 of 5 from about 15% to 95%. They do not show that either model is better.

All Gitea model runs, including the earlier versions below, cost $0.30.

## Making a task that is hard for the right reason

| Version of the review | Qwen passed |
| --- | ---: |
| The three single jobs together, as seen in the old triage runs | 11 of 11 did all three correctly |
| More rules: duplicates, returning problems, answers that change a priority | 5 of 5 |
| Rules that depend on each other: at most three urgent bugs per person, duplicates that make an older bug urgent | 7 of 10 |

More rules did not make the task harder while each one needed a single look at a
single issue. It became harder when the right owner of one bug depended on all others.

## How the reviews failed

| Trial | Model | What happened |
| --- | --- | --- |
| `98tGX3Y` | Qwen | Labelled a bug urgent, then left it off its own list of bugs to assign. |
| `zP77heE` | Qwen | Called lost data low priority because the customer wrote "no big deal". The policy says high, and no bug may be low. |
| `NVcd2hY` | Qwen | Read a leave that ended in September as current in October. |
| `EMgdabW`, `qGEAnfJ` | DeepSeek | Knew a bug belonged to Yuki, but treated it as unassigned once it became urgent. That also gave Yuki's last free place to the wrong bug. |

Every failure was read in the transcript and checked against the written policy. The two
DeepSeek failures are the same, so that rule was checked for a second reading: it says
a bug stays with an assignee who is here, and Yuki is.

## Problems the runs found in the environment

- **Triage wording.** The first instruction asked to triage "following CONTRIBUTING.md",
  which also covers closing and assigning. Qwen did all three jobs and failed 16 of 16
  for the extra edits. The task now asks for labels only, and passes 5 of 5.
- **Tool replies.** Each edit tool used to read the whole issue back. The model edits
  one issue several times in parallel, so a reply could show a value from before
  another edit landed. No edit was lost and no score changed. Tools now reply only with
  what they changed.

## Limits

- In some transcripts the model wrote about "the intended design of this exercise". The
  made-up issues look enough like a test to be noticed, which may change its behaviour.
- One person wrote the policy and the answers. A test works out the stale issues and
  the assignees from the rules separately; the labels are a judgement.
- No strong model was tried, so nothing here shows that better models score higher.
