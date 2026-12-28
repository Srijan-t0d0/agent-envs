#!/bin/sh
# Build step: start an empty Gitea, fill it, stop it, then set the dates.
set -eu
world=$1  # a name from WORLDS in tasks.py
gitea="gitea -c /world/app.ini"
mkdir -p /world/data /secrets

$gitea migrate
$gitea admin user create --admin --username seed-admin --email seed@harbourline.example \
    --random-password > /dev/null
token() { $gitea admin user generate-access-token --raw --username "$1" --token-name seed --scopes "$2"; }
token seed-admin all > /tmp/admin

$gitea web & server=$!
for _ in $(seq 60); do
    curl -fsS -o /dev/null http://localhost:3000/api/healthz 2>/dev/null && break
    sleep 0.5
done
python3 -m gitea_world.seed_server http://localhost:3000 /tmp/admin "$world"
token mara write:issue,read:repository > /secrets/agent
kill "$server"
wait "$server" || true
python3 -m gitea_world.seed_dates /world/data/gitea.db "$world"
