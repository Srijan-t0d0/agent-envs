#!/bin/sh
# Fails when our own components use a spacing step outside the scale in styles.css.
# src/components/ui is shadcn's code and keeps its own spacing.
if grep -rnE '[" :](gap|gap-x|gap-y|space-x|space-y|[pm][xytblr]?)-([0-9]+\.5|5|7|9|1[0-9]|\[)' \
  src/pages src/environments src/rollouts src/rollout src/engine src/engine-job src/performance src/shared src/entities; then
  echo "Use a step of the spacing scale: 1, 2, 3, 4, 6 or 8." >&2
  exit 1
fi
