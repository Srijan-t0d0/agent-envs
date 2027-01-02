#!/bin/bash
# Do a desktop task yourself, in your browser, on the same desktop that the agent gets.
#   evals/try_desktop.sh start tasks/desktop-expense-claim
#   evals/try_desktop.sh grade tasks/desktop-expense-claim    # stops the desktop, prints the result
#   evals/try_desktop.sh stop  tasks/desktop-expense-claim    # removes it without grading
# Unlike the agent's desktop, this one is on a network that reaches the internet.
set -euo pipefail
command=$1 task=$(cd "$2" && pwd)
name=try-$(basename "$task")
override=$(mktemp) && trap 'rm -f "$override"' EXIT
cat >"$override" <<YAML
services:
  main:
    build: $task/environment
    networks: [person]
    ports: ["127.0.0.1:6090:6090"]
  app:
    image: ${CHATTER_IMAGE:-chatter-world:dev}
networks:
  person: {}
YAML
compose() {
  docker compose --project-name "$name" --file "$task/environment/docker-compose.yaml" \
    --file "$override" "$@"
}

case $command in
start)
  compose up --build --detach --wait --quiet-pull
  password=$(openssl rand -hex 4)
  # The desktop's own viewer cannot click, so this starts a second one that can.
  compose exec --detach main x11vnc -display :99 -localhost -rfbport 5901 \
    -passwd "$password" -forever -shared -noxdamage
  compose exec --detach main websockify --web /usr/share/novnc 6090 127.0.0.1:5901
  echo "http://127.0.0.1:6090/vnc.html#autoconnect=true&resize=scale&password=$password"
  ;;
grade)
  evidence=$(mktemp -d)
  compose exec -T main python -m harness.desktop_trial finish
  compose exec -T app python -m chatter_tasks.world finish --no-tools
  compose cp main:/desktop-evidence "$evidence/desktop-evidence"
  compose cp app:/evidence "$evidence/evidence"
  docker build --quiet --tag "$name-grader" "$task/tests" >/dev/null
  docker run --rm --network none --volume "$evidence/desktop-evidence:/desktop-evidence:ro" \
    --volume "$evidence/evidence:/evidence:ro" "$name-grader" \
    bash -c 'bash /tests/test.sh && echo "reward: $(cat /logs/verifier/reward.txt)"'
  compose down --volumes
  echo "The final files are in $evidence"
  ;;
stop) compose down --volumes ;;
*) echo "start, grade or stop" >&2 && exit 2 ;;
esac
