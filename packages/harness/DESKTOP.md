# Desktop

A Linux desktop in a container. The agent sees the screen and uses the mouse and keyboard.
Each attempt gets a new one, which is removed afterwards.

<img alt="A model reads a request in Chatter, opens the scans, renames and moves the right invoice, and posts its total; the grader passes it" src="../../docs/media/desktop-agent-run.gif" width="100%">

*A real run with waiting time removed: the model reads Dia's request, files the invoice and
posts its total, in 27 steps for $0.01. This task is hard for it: 2 of 9 graded runs passed.*

The rest of this page is the detail.

Two desktops share one runtime. This page describes the Openbox one, a bare
screen with a text editor, unless a section says otherwise. The
[XFCE desktop](#xfce-desktop) is the one to use for new tasks.

This is a sibling of the browser visual executor, not a replacement or a Harbor
adapter. A fixed scripted driver uses native X11 input to write and save a note
in Mousepad. No provider/model calls occur. Chatter and rollout queues are not
involved. Engineering evidence stays in this repository.

## Modules

All in `src/harness/`. Each imports only from those above it, except the two
desktops' entry points at the end.

| Module | Job |
| --- | --- |
| `desktop.py` | the actions, and the executor that performs and records them |
| `desktop_files.py` | seed, read and grade the workspace |
| `desktop_firewall.py`, `desktop_observer.py`, `desktop_profiles.py` | network rules; the password-protected view; each desktop's limits and ready check |
| `desktop_runtime.py` | `Desktop`: create, freeze, grade and remove the containers |
| `desktop_isolation.py` | prove a started desktop is confined |
| `desktop_tasks.py` | starting files and the exact expected result |
| `desktop_agent.py` | the model loop |
| `desktop_session.py` | own one XFCE attempt from start to removal; audit what is left |
| `desktop_seed.py`, `desktop_trial.py`, `desktop_verify.py` | inside a Harbor task: write the starting files, start and finish the desktop, grade it |
| `desktop_client.py` | the same agent loop on a task's desktop, which somebody else starts and removes |
| `desktop_check.py`, `desktop_faults.py`, `desktop_probe.py`, `desktop_cli.py` | acceptance, fault cases, coordinate probe, commands |

## Boundary

The host owns Docker administration, action validation, evidence and grading.
The driver receives only the executor's `act` callable: click, literal type,
allowlisted key/chord, scroll and short wait. It has no shell/exec tool, DOM,
selectors, Playwright, navigation or file-writing API. Trusted setup uses window
metadata to position the editor. It never creates the expected note file.

- Native **Linux ARM64** only; tested on macOS ARM64 / Docker Desktop's ARM64 VM.
- Xvfb **1280×720×24**, Openbox, Mousepad, xdotool, scrot, xclip, x11vnc, noVNC.
- Each desktop is UID/GID 1000, read-only root, capabilities dropped,
  no-new-privileges, Docker default seccomp, 256 MiB RAM/no swap, 0.5 CPU, 128 PIDs.
- Fresh tmpfs: home 32 MiB, workspace 16 MiB, `/tmp` 64 MiB. Docker's default
  `/dev/shm` is a separate bounded 64 MiB mount. Container logs rotate at 2×1 MiB.
- No Docker socket, host X server, host home, repository, credentials, expected
  answer or verifier code is mounted into the desktop.
- One dedicated network per attempt. The desktop shares **only the network
  namespace** of a trusted Harbor egress-control sidecar. They do not share PID,
  home, workspace or writable root filesystems.
- The sidecar alone has `NET_ADMIN`/`NET_RAW`; it is **not** a `--privileged`
  container. It also has a read-only root, bounded tmpfs and resource limits.
  Its reviewed config/rootfs fingerprint is checked before capabilities are granted.

This is a bounded synthetic Docker Desktop fixture, **not** hostile-code
containment or one VM per attempt. GUI keyboard control could open a terminal;
network and filesystem restrictions must still hold in that case.

### Harbor network policy

The existing local Harbor 0.25.0 sidecar image supplies its entrypoint,
`network-policy`, GOST and nftables. The small derivative changes its writable
allowlist file into a symlink onto bounded `/tmp`; the installed Harbor package
is unchanged. `desktop_firewall/build.sh` verifies the immutable local base.

Harbor's own `no-network` policy remains active. Because it exempts DNS/ICMP/local
traffic, the fixture adds a small `desktop_guard` nftables table **before the
desktop starts**. Its output hook precedes Harbor's destination-NAT hook:

- Deny new outbound traffic, including DNS, ICMP, arbitrary TCP/UDP and IPv6.
- Permit only the local websockify → VNC connection at `127.0.0.1:5900`.
- Permit replies belonging to incoming noVNC connections and the local VNC flow.
- Drop forwarding. No acting process has network-admin capabilities.

Only sidecar port 6080 is published, on a random **127.0.0.1** port. Private VNC
binds to loopback inside that namespace. noVNC's static assets need no login;
the framebuffer websocket requires a per-attempt VNC password. The server always
uses `-viewonly`. Setup itself (not only acceptance) checks required, wrong and
correct credentials through the published websocket, checks RFB display
dimensions and attempts a key event which must not alter the note; a static
noVNC HTTP 200 alone never counts as ready. No human intervention occurred in
acceptance.

Setup readiness is a contract, not just parsed JSON: display `1280 720`, depth
24, Openbox, one untitled Mousepad window at x=42, y=80, 1000×600 (the layout
the scripted coordinates assume). A mismatch is retried until the setup
deadline and the last reason is kept as `readiness_rejected`. A started desktop
records `state: ready` with `setup_checks` (`layout`, `observer_rfb_auth`) and
`isolation_verified: false`; only `desktop_check.isolation()` sets the latter.
A model-driven attempt must take its executor from `Desktop.verified_executor()`,
which refuses unless all three hold.

Legacy VNC authentication has an eight-byte DES limit. This is suitable only for
this short-lived loopback fixture, not remote or production access. Passwords
are sent to the guest through stdin and stored in a private `.observer-password`
file; do not put them in URLs, shell arguments, reports or version control.

### Coordinates and input

Every observation is a whole-display PNG, including window decorations and
native dialogs. PNG validation reuses the existing bounded 1280×720 validator.
Unexpected dimensions fail; there is **no scaling, crop or zoom** support.
Evidence declares `coordinate_space=desktop_pixels`, dimensions, attempt ID and
sequence. Browser CSS coordinates and browser key permissions remain unchanged.

Actions reject unknown fields and coercion. Coordinates are integers, not
booleans: `x=1279` is valid; `x=1280` is not. Literal text is at most 4000 code
points; quotes, LF newlines, tabs and Unicode use the native clipboard. NUL,
other C0 controls, DEL/C1 controls and invalid UTF-8 surrogates are rejected.
The minimal image lacks some CJK glyphs; Japanese text appears as fallback boxes
but saved UTF-8 bytes are independently verified. No silent encoding substitution.

A normal action is bounded to five seconds, with a fresh screenshot afterward.
A timeout/cancellation has an **unknown input outcome** and stops the executor;
it is never replayed. Release and after-failure image attempts can each use
another five seconds. One deadline covers Docker CLI spawn, stdin and output;
a spawn still pending at the deadline or on cancellation is reaped in the
background instead of extending the caller's deadline.

Every screenshot is of the running desktop (a paused container cannot be
captured), so no image is synchronized with the graded bytes. Observations carry
a `role`: `setup`, `step`, `after_input_failure` (a timed-out guest utility may
still be running) or `pre_freeze` (the last live image). The trajectory then
records a `freeze` event; graded state is the frozen workspace after it. The
receipt keeps `pre_freeze_observation_id` and
`final_image_synchronized_with_grade: false`. Freezing/grading is bounded to 30 seconds, cleanup to 45 seconds plus a
bounded release. Setup defaults to 60 seconds. The scripted CLI execution has a
120-second cap; manual observation lasts at most 300 seconds.

## Build and run on this machine

Use the existing environment without changing it or creating a second project:

```sh
cd "$(git rev-parse --show-toplevel)"
export PYTHONPATH="$PWD/packages/harness/src:$PWD/packages/caseops/src:$PWD/packages/chatter/src"
PY=.venv/bin/python

docker build --platform linux/arm64 -t agent-desktop:local packages/harness/desktop_image
sh packages/harness/desktop_firewall/build.sh
IMAGE=$(docker image inspect agent-desktop:local --format '{{.Id}}')
FIREWALL=$(docker image inspect harness-desktop-firewall:local --format '{{.Id}}')
```

The desktop base is digest-pinned and apt uses signed Debian snapshot
`20261101T000000Z` (`trixie/main`). The image records all resolved package versions
in `/opt/desktop/versions.json`. Snapshot expiry checks are disabled only for the
fixed snapshot; signature verification is not disabled. First build can take
several minutes. See `desktop_image/README.md` for the helper protocol.

The firewall build intentionally requires the already-local, reviewed Harbor
base ID. Do not substitute another image or remove its identity check to make a
build pass. Rebuilding/importing that base elsewhere needs a provenance review;
this milestone is not a portable Harbor installer. Opt-in checks use the
workspace's installed `websockets` and `cryptography` packages, declared by the
`harness[desktop]` optional extra. No package versions were upgraded.

Single scripted proof; always removes its owned runtime resources:

```sh
"$PY" -m harness.desktop_cli scripted --desktop-approved \
  --image "$IMAGE" --firewall-image "$FIREWALL" --artifacts runs/desktop-scripted-new
```

Acceptance, paired worlds, negative controls, failure matrix and final audit:

```sh
"$PY" -m harness.desktop_cli check --desktop-approved \
  --image "$IMAGE" --firewall-image "$FIREWALL" --artifacts runs/desktop-check-new
```

Artifact roots must be new. The approval flag explicitly acknowledges local
containers and the trusted firewall's two capabilities; it does not approve any
Docker restart, admin change, host networking or wider isolation boundary.

### Observe and recover

Start a blank desktop for bounded manual view-only observation:

```sh
"$PY" -m harness.desktop_cli start --desktop-approved \
  --image "$IMAGE" --firewall-image "$FIREWALL" --artifacts runs/desktop-observe-new
```

While it runs, use the printed attempt directory in a second terminal:

```sh
"$PY" -m harness.desktop_cli observe runs/desktop-observe-new/ATTEMPT_ID
```

Open the reported URL locally. Read the password from the private file locally
and enter it in noVNC; the observe command does **not** print it. Ctrl-C triggers
bounded cleanup. A driver killed without `finally` needs explicit recovery:

```sh
"$PY" -m harness.desktop_cli recover runs/desktop-observe-new/ATTEMPT_ID
```

Recovery checks exact name, owner label, immutable image and recorded ID. It
never prunes globally or stops a caller-owned service. If Docker creation was
interrupted, an empty list is **not** proof the daemon finished: the receipt
reports an unknown creation outcome until the exact resource can be reconciled.
Investigate and run explicit recovery again; no competing scheduler is installed.

## Verification and evidence

The acting script focuses editor content at `(200,180)`, types the synthetic
note, presses Ctrl+S, types `/workspace/note.txt` into the native Save As dialog,
clicks the native Save button at `(1047,692)` and waits 500 ms. It does not select an existing document's content
away; a leaked note would cause the exact-byte check to fail.

Before grading, new actions stop and the current action lock is drained. A final
screenshot is attempted, then Docker pauses the entire desktop cgroup, stopping
all possible guest writers. **Paused is not terminated**; the receipt confirms
pause before any file read, and subsequent removal terminates the runtime.

Docker `cp` did not expose the tmpfs file in our first run. Therefore a separate
short-lived trusted reader uses the pinned Python image, no network, non-root,
no capabilities, read-only root, 64 MiB/no swap, 0.5 CPU and 16 PIDs. It joins the
**frozen desktop's PID namespace only**, opens its workspace through `/proc/1/root`
with directory/no-follow checks, and reads only fixed `note.txt`. Regular type
and a 16 KiB bound are checked before reading. The host bounds its tar stream to
64 KiB, rejects extra entries/symlinks/wrong paths/types, saves the copied bytes
privately and compares exact UTF-8 bytes. It never extracts or executes guest
files. Expected bytes and grading remain on the host.

This establishes file correctness, **not** resistance to an adversarial
full-desktop agent. Writer freeze, final evidence, grading availability and
resource removal are separate facts. Missing final evidence is unknown, not an
automatic task/model failure. Failed evidence remains separate from cleanup.

Offline checks need neither Docker nor provider keys:

```sh
"$PY" -m pytest packages/harness/tests/test_desktop.py \
  packages/harness/tests/test_desktop_lifecycle.py \
  packages/harness/tests/test_desktop_cli.py -q
"$PY" -m pytest -q --tb=short
```

Live tests require explicit opt-in and immutable image IDs:

```sh
HARNESS_DESKTOP_TESTS=1 HARNESS_DESKTOP_IMAGE="$IMAGE" \
HARNESS_DESKTOP_FIREWALL_IMAGE="$FIREWALL" \
  "$PY" -m pytest packages/harness/tests/test_desktop_live.py -q \
  --basetemp=runs/desktop-live-new
```

Per-attempt artifacts: durable `attempt.json`, `trajectory.jsonl`, `obs-*.png`,
`runtime.json`, firewall rules/counters, image package versions, `final-file.tar`,
`final-note.txt`, `grade.json`, and independent `cleanup.json`. The hard-killed
driver has no final screenshot or grade; recovery receipt/audit are retained.
Do not publish `.observer-password`. Saved review evidence excludes that file.

## Model-driven attempt

`harness.desktop_agent.run_desktop_agent` drives one attempt through the
`Provider` seam. It takes its executor only from `Desktop.verified_executor()`
(a refusal makes no provider call), offers one `computer_action` tool (click,
type, allowlisted press, scroll, wait, done), sends a fresh whole-desktop
screenshot after every decision in the visual runner's image-message format,
and always runs `freeze_and_grade` and `close` on every stop: done, action
limit, deadline, provider/protocol/executor error or cancellation. Invalid
actions are rejected before dispatch and returned to the model as the tool
result; a timed-out input stops the executor and is never repeated.

On the XFCE desktop one reply may hold up to five actions, such as click, type and
Enter. They run in order and stop at the first refusal. Every action's screenshot is
saved, but the model sees only the last. Each action counts towards the action limit.
The decision row lists them in `actions`; its own fields describe the first one. Turn
this off with `batch_actions: false` in an engine job or `--ak batch_actions=false` in
Harbor. The Openbox desktop always takes one action per reply.

The model's budget is its steps. The time limit (15 minutes by default) only
catches slow infrastructure. So a model fails by finishing wrong, using up its
steps or sending malformed replies. Any other stop sets `infrastructure_failure`
in `summary.json`: rerun that attempt instead of counting it.

The prompt and tool are the same in every coordinate frame. The run declares
how it reads the model's numbers: `pixels` (identity) or `relative_1000`
(`round(x/1000*1280)`, `round(y/1000*720)`). `desktop_agent.to_pixels` is the
only conversion; the executor's existing pixel range check follows it, and
nothing is clamped. `Executor.act` still takes pixels. Decision rows
(`event: agent_decision`) record raw and converted coordinates beside the
executor's own `desktop_pixels` rows, and `summary.json` records the frame,
stop reason, rejected actions, grade and cleanup status separately.

Calibrate a model's frame without a desktop (6 paid calls per model):

```sh
"$PY" -m harness.desktop_probe --cost-approved --model MODEL --out runs/desktop-probe
```

One paid attempt on a fresh, isolation-verified desktop (requires
`OPENROUTER_API_KEY`):

```sh
"$PY" -m harness.desktop_cli model --desktop-approved --cost-approved \
  --image "$IMAGE" --firewall-image "$FIREWALL" --model MODEL \
  --frame relative_1000 --artifacts runs/desktop-model-attempt
```

See [verification report](reports/desktop-executor.md) for the scripted
milestone's exact results, resource IDs, readable trajectory and limitations.

### Model-driven results (2026-12-12/13)

Frame probe, 6 calls per model:

| Model | Frame | Typical miss |
| --- | --- | --- |
| `qwen/qwen4-35b-a3b` | pixels | about 9 px |
| `mistralai/mistral-small-3.2-24b-instruct` | neither fits | about 390 px |

The model family's documented 0–1000 convention did not hold for this model;
only the probe settled it.

Save-a-note task with `qwen/qwen4-35b-a3b`, `--frame pixels`, 30 actions and
4 minutes per attempt, each on a fresh isolation-verified desktop:

| Attempts | Passed | Actions | Rejected actions | Cost |
| ---: | ---: | --- | ---: | ---: |
| 6 | 6 | 6–12 (median 8) | 0 | $0.0062 total |

Every grade comes from the saved file bytes, and every attempt removed its
container and network. Two attempts made a wrong click, saw it in the next
screenshot and recovered. Six passes on one easy task show the loop works;
they do not establish a pass rate. Run outputs stay under the ignored `runs/`.

## XFCE desktop

A full desktop: application menu, launchers, one taskbar button per window, a
file manager (Thunar), a text editor (Mousepad), an image viewer, a calculator
and Firefox. Same pinned base, Debian snapshot, read-only root, dropped
capabilities, firewall sidecar, view-only observer and freeze-then-grade
lifecycle as above. What differs is one `Profile` in `desktop_profiles.py`:

| | Openbox | XFCE |
| --- | --- | --- |
| Memory / CPU / processes | 256 MB / 0.5 / 128 | 1536 MB / 2 / 512 |
| Home / `/tmp` | 32 MB / 64 MB | 256 MB / 128 MB |
| Ready when | one Mousepad window at a fixed place | panel, desktop and a 960x520 file manager are up |
| Agent actions | click, type, press, scroll, wait | also double_click, right_click, drag and 15 more keys |
| Graded from | the bytes of `note.txt` | every path, type and byte in `/workspace` |

The memory limit is a ceiling. XFCE used under 200 MB with two small programs
open, and about 500 MB with Firefox on a blank page.

The Openbox agent's prompt and tool schema are unchanged, so its earlier results
stay comparable. The image has no terminal, so files are moved through the GUI.
There is no `xfce4-session`: `guest.py` starts the window manager, panel and
desktop itself, so an agent cannot log out and end the attempt, and a closed
panel comes back.

Short plain text is typed key by key; anything longer than 200 bytes, multi-line
or non-ASCII is pasted through the clipboard. Pasting everything, as Openbox
does, would drop a file the agent had just cut.

Docker's seccomp profile blocks user namespaces, so Firefox runs with part of
its own sandbox off. The container and the firewall are the boundary.

### File task

`invoice` (in `desktop_tasks.py`): find Northwind's October invoice among four
unhelpfully named scans, move it from Inbox to Archive and rename it. Two of the
other scans are also from Northwind: a quote and an older invoice.

```sh
docker build --platform linux/arm64 -f packages/harness/desktop_image/Dockerfile.xfce \
  -t agent-desktop-xfce:local packages/harness/desktop_image
XFCE=$(docker image inspect agent-desktop-xfce:local --format '{{.Id}}')
"$PY" -m harness.desktop_cli check --task invoice --desktop-approved \
  --image "$XFCE" --firewall-image "$FIREWALL" --artifacts runs/desktop-xfce-new
```

`scripted`, `start` and `model` take `--task invoice` too. The final audit covers
only the attempts under `--artifacts`, so other desktops may run beside it. The
failure matrix runs only for `note`, because both desktops share that lifecycle
code.

### Chatter and files in one task

`invoice-handoff-v1` puts Chatter in the desktop's browser. Dia names an invoice
in #general; the agent finds it in the files, files it, and posts its total.
Files are graded from the frozen desktop and Chatter from SQL snapshots, and the
attempt passes only if both do.

It runs as a Harbor task; see [the adapter guide](../../evals/DETAILS.md#desktop-tasks).
There the desktop has no firewall sidecar: Docker's internal networks connect it to the
app and nothing else.

Model results: [desktop report](../../evals/reports/desktop-qwen.md).

### First XFCE model runs (2026-12-28)

These ran outside Harbor with a 210–240 s time limit, before slow infrastructure
was told apart from model failures.

`qwen/qwen4-35b-a3b`, `--frame pixels`, up to 50 actions, two attempts at a time.
About $0.02 in total; calls that timed out reported no cost.

| Task | Attempt | Result | Steps | Time |
| --- | ---: | --- | ---: | ---: |
| invoice | 1, 2, 3 | all passed | 17, 19, 20 | 68–73 s |
| invoice-handoff-v1 | 1 | failed: model | 37 | 211 s |
| invoice-handoff-v1 | 2 | failed: provider | 9 | 211 s |
| invoice-handoff-v1 | 3 | passed, files and Chatter | 34 | 147 s |

Attempt 1 read Dia's request, then marked her message as a to-do, which the
strict grade would reject anyway, and kept reopening the old invoice in Archive
until time ran out. In attempt 2 the provider's replies went from 7 s to 43 s
each, so it says nothing about the model. Three attempts per task show that both
tasks can be done, not a pass rate.

### Clicking the same place twice

`xdotool mousemove --sync` waits for the pointer to move, so it hung until the
five-second deadline when the pointer was already there, which stopped the
attempt. It affected both desktops and is fixed by dropping `--sync`: X handles
the move and the click in order. The Openbox model runs above predate the fix.
