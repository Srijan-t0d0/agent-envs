# Native desktop image

Build on an arm64-capable Docker builder:

```sh
docker build --platform linux/arm64 -t agent-desktop:local packages/harness/desktop_image
```

The base is pinned by digest. APT is configured to resolve packages from Debian's
`20261101T000000Z` snapshot of `trixie/main`, with Debian signature verification
enabled and snapshot expiry checks disabled. The image records the snapshot and
full resolved dpkg package versions in `/opt/desktop/versions.json` and
`/opt/desktop/dpkg-packages.txt`. Image source and build identity contain no task
file, credentials, or expected output.

## Runtime contract

The host creates a container with a read-only root filesystem, user 1000:1000,
`/home/desktop` and `/workspace` as **separate fresh tmpfs mounts** owned by
1000:1000, and a writable `/tmp` tmpfs (mode 1777) for X11. Set appropriate
size limits on all mounts. Preserve the image's `HOME`, `DISPLAY`, and
`XDG_RUNTIME_DIR`. Use a private, firewall-controlled shared Harbor network
namespace; do not publish VNC 5900. Entrypoint waits for the password file before
starting Xvfb, Openbox, Mousepad, x11vnc, and websockify. It records named PID
files in the home directory. The host must enforce startup/readiness deadlines
and limit subprocess output; desktop child output is discarded.

After starting the container, send a randomly generated **1–8 printable ASCII
byte** VNC password, without a newline, on stdin, then close stdin:

```text
docker exec -i CONTAINER /usr/bin/python3 /opt/desktop/guest.py password
```

Do not put the secret in argv, environment variables, logs, or a shell command.
This writes an atomic mode-0600 VNC password file under the fresh home tmpfs.
Do not change the password after startup. VNC's legacy password is at most eight
bytes and its authentication is not encryption: put an authenticated TLS proxy
in front of the web endpoint and restrict network access. x11vnc listens only on
loopback 5900 and always uses `-viewonly` and password authentication;
websockify listens on 6080 and proxies that VNC protocol. The static noVNC page
at `/vnc.html` contains no desktop pixels or private data; VNC protocol
password authentication gates the desktop. The host controls exposure of 6080.

## Fixed helper API

All helpers run as `docker exec [-i] CONTAINER /usr/bin/python3
/opt/desktop/guest.py COMMAND`. Close stdin after any input. They use `DISPLAY`
from the container; nonzero exit means failure. The host must bound output and
apply its own total deadline. Helper subprocesses have five-second timeouts.

- `password`: stdin is the exact password bytes, no newline; no stdout.
- `readiness`: JSON object with `display` (e.g. `1280 720`), integer `depth`,
  `wm` (window manager name property), and `editor` (`id`, `title`, `x`, `y`,
  `width`, `height`). It also checks the VNC loopback listener, but not
  websockify. The caller verifies Openbox and the expected geometry
  (40, 40, 1000, 600), and checks websockify separately.
- `screenshot`: stdout is one metadata-free RGB PNG; diagnostics go to stderr.
- `type`: stdin is literal UTF-8, at most 16000 bytes. It pastes to the focused
  application using the X clipboard and clears that clipboard afterwards.
- `release`: releases common modifier keys and mouse buttons 1–5.
- `selftest`: local password-validation assertions; does not need an X server.

The host may use xdotool directly with an argv array, never shell interpolation.
No `stop-writers` command is provided: the trusted verifier should pause the
whole container before copying saved output. Pausing does not save unsaved editor
contents; the agent must explicitly save them first. Stopping the desktop can
lose unsaved content. No helper reads or writes an expected answer.

## XFCE image

`Dockerfile.xfce` builds the fuller desktop from the same base and snapshot:

```sh
docker build --platform linux/arm64 -f packages/harness/desktop_image/Dockerfile.xfce \
  -t agent-desktop-xfce:local packages/harness/desktop_image
```

It keeps the helper API above. `xfce/guest.py` replaces `start` and `readiness`,
types short ASCII text without the clipboard, and takes the rest from `guest.py`
unchanged. `readiness` reports `panel`, `desktop`, `files`, `browser` and
`started` in place of `editor`. The host must unpack any starting files into
`/workspace` **before** it sends the password, which is what starts the desktop.
Set `DESKTOP_APP_URL` to open Firefox on that address at startup.

## Task image

`Dockerfile.task` adds what a Harbor task needs to run the XFCE desktop as its main
container. Build it from the repository root:

```sh
docker build -f packages/harness/desktop_image/Dockerfile.task -t desktop-world:dev .
```
