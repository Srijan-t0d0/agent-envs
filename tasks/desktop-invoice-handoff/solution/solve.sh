#!/bin/sh
# Reference solution, run inside the desktop: it reaches Chatter the way the
# desktop's browser does, and the app adds Ana's credential itself.
set -eu
mv /workspace/Inbox/scan-003.txt \
  /workspace/Archive/2026-10-northwind-INV-2041.txt
python3 - <<'PYTHON'
import json, os, urllib.request
message = {"channel": "C0000GEN", "text": "Filed INV-2041, total $1,284.50"}
request = urllib.request.Request(
    os.environ["DESKTOP_APP_URL"] + "api/chat.postMessage",
    json.dumps(message).encode(),
    {"Content-Type": "application/json"},
)
reply = json.load(urllib.request.urlopen(request, timeout=10))
print(reply)
assert reply["ok"]
PYTHON
