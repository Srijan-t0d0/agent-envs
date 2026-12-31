# Browser code worker

In this mode the model writes Python that drives a browser with Playwright. That code
can be anything, so it never runs on the host. Each attempt gets its own small virtual
machine (a Docker Sandbox), deleted at the end.

```text
this machine                     microVM, one per attempt
model calls, API key, evidence ──> worker: the model's Python + Chromium
                                     └── can reach only the task's app
```

- **No network:** the worker reaches the task's app and nothing else.
- **No secrets:** it gets no API key, and no folder from the host.
- **No fallback:** if a check of the isolation fails, the attempt ends before any of the
  model's code runs.

It does not force the model to use the page. Python can also call the app's own HTTP
addresses, so read the saved code before you count a pass.

## Try it

This calls no model. It needs Docker, uv, and
[Docker Sandboxes](https://docs.docker.com/ai/sandboxes/install/) (`sbx` 0.51.0) after
`sbx login`. From the repository root:

```sh
sbx ls                       # starts its background service, if it is not running
uv sync --all-packages --extra browser
uv run --no-sync playwright install chromium
docker build -t harness-browser-code:c4b packages/harness/browser_worker
IMAGE="$(docker image inspect harness-browser-code:c4b --format '{{.Id}}')"
uv run --no-sync python packages/harness/examples/browser_pair_demo.py \
  /tmp/browser-pair-new --image "$IMAGE"
```

It fills in one form twice, with screenshots and then with code, and saves both runs in
the new folder.

[DETAILS.md](DETAILS.md) has the [isolation checks](DETAILS.md#isolation-boundary),
[limits and evidence](DETAILS.md#bounds-protocol-and-evidence), and
[paid runs](DETAILS.md#paid-attempt-explicit-operator-gate).
