#!/bin/sh
# Reference solution: reach the end state through Chatter's Web API as Ana.
# ChatterEnvironment sets CHATTER_API to the attempt's app, which adds Ana's
# credential itself, so this script holds no token.
set -eu

call() {
  reply=$(curl -sS --fail --max-time 10 -H 'Content-Type: application/json' \
    -d "$2" "$CHATTER_API/api/$1")
  echo "$1: $reply"
  case "$reply" in *'"ok":true'*) ;; *) exit 1 ;; esac
}

call conversations.join '{"channel":"C0000RND"}'
call chat.postMessage '{"channel":"C0000RND","text":"Count me in too.","thread_ts":"1793439000.000100"}'
