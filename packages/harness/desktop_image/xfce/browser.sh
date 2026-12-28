#!/bin/sh
# The app URL is set per attempt; without one the browser opens a blank page.
exec firefox-esr "${DESKTOP_APP_URL:-about:blank}"
