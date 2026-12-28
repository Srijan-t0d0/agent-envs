# Desktop tasks with Qwen, 2026-12-28

`qwen/qwen4-35b-a3b` on the XFCE desktop: 10 Harbor trials per task, screenshots
only, clicks read as pixels, 50 steps, two trials at a time, no pinned provider.
Job: `evals/jobs/desktop-qwen.yaml`.

| Task | Passed | No result | Steps when passed | Median time | Cost |
| --- | ---: | ---: | --- | ---: | ---: |
| `desktop-file-invoice` | 8 of 9 | 1 | 12-33 | 78 s | $0.088 |
| `desktop-invoice-handoff` | 2 of 9 | 1 | 27, 33 | 211 s | $0.141 |

Median time covers every graded trial. Cost includes reruns, but calls that timed
out reported none.

## What the numbers support

Adding Chatter makes the task much harder for this model. Nine graded trials per
task do not give a precise rate: 2 of 9 fits a true rate anywhere from about 3% to
60%.

The 50-step limit decided some of it. Six of the seven failed handoffs ran out of
steps, and two of those had already filed the invoice correctly and had only the
chat message left. With more steps the score might rise by one or two.

## How the handoffs failed

| Trial | What happened |
| --- | --- |
| `6nmMuBj` | Filed and posted correctly, but an earlier click to bring the browser forward hit a hidden hover button and made Dia's lunch message a to-do. |
| `WHgzxAQ`, `tRGr52G` | Files right; out of steps before posting. Cutting and dragging took several tries. |
| `jBfNhg7` | Typed `.txt` into a dialog that already kept it, then damaged the name while fixing it. |
| `pNAeZne` | Copied instead of moving. |
| `qTbinJV` | Clicked one spot in the browser about 20 times, then reopened the same scan until out of steps. |
| `6jAeDpd` | Renamed the wrong scan. |

The one failed file task left a second, renamed copy in the Inbox.

`6nmMuBj` was checked against the database: the to-do is the only unwanted change,
and the task says to change nothing else in Chatter.

## Provider failures

10 of 28 tries ended because one reply took over 60 seconds, at both NextBit and
PrimeIntellect. Harbor reran 8 of them. Two trials failed three times in a row and
have no result. None of these count as model failures. Pinning a steadier provider
(`only:`) should cut the reruns.
