import type { ScreenAction, Step } from "@/client/types.gen.ts";

/** What the agent did in this step, in a few words. */
export function describeStep(step: Step): string {
  if (step.action) return describeScreenAction(step.action);
  if (step.tool_calls.length === 0)
    return step.terminal_error ? "No action" : "Final answer";
  return step.tool_calls
    .map(({ tool_name }) => tool_name.replaceAll("_", " "))
    .join(", ");
}

export function describeScreenAction(action: ScreenAction): string {
  const position = `at ${action.x}, ${action.y}`;
  switch (action.kind) {
    case "click":
      return `Click ${position}`;
    case "double_click":
      return `Double-click ${position}`;
    case "right_click":
      return `Right-click ${position}`;
    case "drag":
      return `Drag from ${action.x}, ${action.y} to ${action.to_x}, ${action.to_y}`;
    case "scroll": {
      const amount = action.scroll_steps ?? 0;
      return `Scroll ${amount < 0 ? "up" : "down"} ${Math.abs(amount)} ${position}`;
    }
    case "type":
      return `Type “${showControlCharacters(action.text ?? "")}”`;
    case "press":
      return `Press ${action.text}`;
    case "wait":
      return "Wait";
    case "done":
      return "Say the task is done";
    default:
      return action.kind.replaceAll("_", " ");
  }
}

/** A stray line break in typed text can be the whole bug, so make it visible. */
function showControlCharacters(text: string): string {
  return text.replaceAll("\n", "⏎").replaceAll("\t", "⇥");
}
