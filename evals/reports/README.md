# Results

Paid runs used `qwen/qwen4-35b-a3b` on OpenRouter unless a row names another model.
Sample sizes are small (3–11 trials per cell): they can show where agents differ,
but the pass rates are rough.

| Experiment | Result | Report |
| --- | --- | --- |
| Three ways into Chatter (post, thread reply, reaction) | 27/27 passed. MCP was 3–4× cheaper than screenshots or browser code. The tasks were too easy to rank the modes. | [access modes](chatter-access-modes.md) |
| Harder Chatter tasks (join then reply, DM, busy channel) | 41/45. Only join-then-reply separated the modes: MCP 5/5, screenshots 4/5, browser code 2/5. | [calibrated tasks](chatter-calibrated-tasks.md) |
| Same task after fixing a silent disabled reply box | Screenshots 5/5 with fewer steps, browser code 4/5. The remaining failure was the model typing into the wrong box. | [rerun section](chatter-calibrated-tasks.md#rerun-after-fixing-the-disabled-reply-box) |
| Model on the desktop: save a note in a native editor | 6/6 passed, 6–12 actions, $0.0062 total. A probe showed the model clicks in pixels, not the 0–1000 units its family documents. | [desktop](../../packages/harness/DESKTOP.md#model-driven-results-2026-12-1213) |
| Model on the XFCE desktop: file an invoice, alone and with Chatter | File task 8/9, chat and files 2/9. Six of the seven chat failures ran out of steps. Provider timeouts are rerun, not graded. | [desktop tasks](desktop-qwen.md) |
| Desktop executor lifecycle (scripted, no model) | Acceptance and fault cases pass: deadlines, crashes and hard kills still freeze, grade and clean up. | [executor report](../../packages/harness/reports/desktop-executor.md) |
| Rollout lifecycle (scripted) | Concurrency, cancellation and crash recovery leave no containers or sandboxes behind. | [Harbor check](chatter-operational-check.md), [custom queue](custom-rollout-operational-check.md) |
| Gitea issue tracker, three single jobs | 26/27 passed for about $0.0009 each. The runs exposed an unclear instruction and misleading tool replies, both fixed. | [Gitea tasks](gitea-tasks.md) |
| Gitea weekly review, where rules depend on each other | Qwen 7/10, DeepSeek Flash 3/5. Adding more rules had not made it harder (5/5); making them depend on each other did. | [weekly review](gitea-tasks.md#making-a-task-that-is-hard-for-the-right-reason) |
| My own engine on AWS, all 15 tasks, 11 times each | 142 passed, 9 failed and 14 broke, 80 at a time, in 16 minutes. 11 of the 14 broke when my laptop lost its connection. | [AWS run](../../packages/rollout-engine/reports/aws-run.md) |
| Gitea crash check (scripted) | Killing Gitea during a trial gives no reward instead of a 0. | [Gitea world](../../packages/gitea-world/README.md) |
| Synthetic shop data | Blurring postcode and birth year takes unique people from 96.5% to 0%, but 99.1% of orders still stand out by date and amount. | [shop corpus](../../packages/shop-corpus/README.md) |

The paid runs in this table cost about $0.86 in total.
