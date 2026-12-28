import {
  Hand,
  Hourglass,
  Keyboard,
  type LucideIcon,
  MousePointerClick,
  Move,
  ScrollText,
  SquareCheck,
} from "lucide-react";

import type { ScreenAction } from "@/client/types.gen.ts";

import { describeScreenAction } from "./describeAction.ts";

const ACTION_ICONS: Record<string, LucideIcon> = {
  click: MousePointerClick,
  double_click: MousePointerClick,
  right_click: MousePointerClick,
  drag: Move,
  scroll: ScrollText,
  type: Keyboard,
  press: Keyboard,
  wait: Hourglass,
  done: SquareCheck,
};

/** One mouse or keyboard action in plain words. */
export function ScreenActionChip({ action }: { action: ScreenAction }) {
  const Icon = ACTION_ICONS[action.kind] ?? Hand;
  return (
    <span className="inline-flex max-w-full items-center gap-2 rounded-md bg-muted px-2 py-1 font-mono text-xs">
      <Icon className="size-3 shrink-0 text-muted-foreground" />
      <span className="min-w-0 break-words">
        {describeScreenAction(action)}
      </span>
    </span>
  );
}
