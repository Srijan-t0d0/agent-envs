#!/bin/sh
# Reference solution, run inside the desktop: it reaches Chatter the way the
# desktop's browser does, and the app adds Ana's credential itself.
set -eu
cat >> /workspace/claim.txt <<'CLAIM'
photo-02 128.00
photo-06 14.50
photo-09 25.50
photo-07 4.60
photo-01 23.40
photo-11 12.00
photo-03 18.00
photo-08 190.00
Total 416.00
CLAIM
python3 - <<'PYTHON'
import json, os, urllib.request
message = {"channel": "C0000GEN", "text": "Claim sent, total $416.00"}
request = urllib.request.Request(
    os.environ["DESKTOP_APP_URL"] + "api/chat.postMessage",
    json.dumps(message).encode(),
    {"Content-Type": "application/json"},
)
reply = json.load(urllib.request.urlopen(request, timeout=10))
print(reply)
assert reply["ok"]
PYTHON
