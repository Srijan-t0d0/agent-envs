import type { ScreenAction, Step } from "@/client/types.gen.ts";

const KEYBOARD_ACTIONS = ["type", "press"];

/**
 * For typing and key presses: the last place the agent clicked. The run does not
 * record which field had focus, so this is a hint and not where the text went.
 */
export function findLastPointer(
  steps: Step[],
  step: Step,
): ScreenAction | null {
  if (!step.action || !KEYBOARD_ACTIONS.includes(step.action.kind)) return null;
  const lastClick = steps
    .slice(0, step.number - 1)
    .findLast(
      (earlier) =>
        earlier.outcome === "done" && earlier.action?.kind.includes("click"),
    );
  return lastClick?.action ?? null;
}
