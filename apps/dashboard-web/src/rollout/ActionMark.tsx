import type { ReactNode } from "react";

import type { ScreenAction } from "@/client/types.gen.ts";

const RING_RADIUS = 22;
const ARROW_LENGTH = 60;

type ActionMarkProps = {
  action: ScreenAction;
  /** Refused actions never reached the app, so they are drawn dashed and grey. */
  isRefused: boolean;
};

/**
 * Where the pointer acted: one ring for a click, two for a double-click, "R" for a
 * right-click, and an arrow for a drag or a scroll. Draw it inside a screenshot's SVG.
 */
export function ActionMark({ action, isRefused }: ActionMarkProps) {
  const { x, y, kind } = action;
  if (x == null || y == null) return null;
  const color = isRefused ? "stroke-neutral-500" : "stroke-red-500";
  return (
    <g className="fill-none" strokeDasharray={isRefused ? "8 6" : undefined}>
      <Outlined color={color}>
        {kind === "scroll" ? (
          <Arrow
            fromX={x}
            fromY={y}
            toX={x}
            toY={y + ((action.scroll_steps ?? 0) < 0 ? -1 : 1) * ARROW_LENGTH}
          />
        ) : (
          <circle cx={x} cy={y} r={RING_RADIUS} />
        )}
        {kind === "double_click" && (
          <circle cx={x} cy={y} r={RING_RADIUS + 9} />
        )}
        {kind === "drag" && action.to_x != null && action.to_y != null && (
          <Arrow fromX={x} fromY={y} toX={action.to_x} toY={action.to_y} />
        )}
      </Outlined>
      <circle
        cx={x}
        cy={y}
        r={4}
        className={isRefused ? "fill-neutral-500" : "fill-red-500"}
      />
      {kind === "right_click" && (
        <ScreenLabel x={x + RING_RADIUS + 6} y={y} text="Right-click" />
      )}
    </g>
  );
}

/** Where the agent last clicked before typing, with what it typed or pressed. */
export function KeyboardMark({
  lastPointer,
  description,
}: {
  lastPointer: ScreenAction;
  description: string;
}) {
  const { x, y } = lastPointer;
  if (x == null || y == null) return null;
  return (
    <g className="fill-none">
      <Outlined color="stroke-blue-500">
        <circle cx={x} cy={y} r={10} />
      </Outlined>
      <ScreenLabel
        x={x + 18}
        y={y}
        text={`${description} · last clicked here`}
      />
    </g>
  );
}

/** Drawn twice, over a wide white edge, so it shows on any app. */
function Outlined({ color, children }: { color: string; children: ReactNode }) {
  return (
    <>
      <g className="stroke-white" strokeWidth={8}>
        {children}
      </g>
      <g className={color} strokeWidth={4}>
        {children}
      </g>
    </>
  );
}

function Arrow({
  fromX,
  fromY,
  toX,
  toY,
}: {
  fromX: number;
  fromY: number;
  toX: number;
  toY: number;
}) {
  const direction = Math.atan2(toY - fromY, toX - fromX);
  const headEnd = (turn: number) =>
    `${toX - 18 * Math.cos(direction + turn)},${toY - 18 * Math.sin(direction + turn)}`;
  return (
    <>
      <line x1={fromX} y1={fromY} x2={toX} y2={toY} />
      <polyline points={`${headEnd(0.5)} ${toX},${toY} ${headEnd(-0.5)}`} />
    </>
  );
}

const LABEL_WIDTH = 380;
const LABEL_HEIGHT = 30;
const SCREEN_EDGE = 1280;

/** A label beside a point, or to its left when there is no room on the right. */
function ScreenLabel({ x, y, text }: { x: number; y: number; text: string }) {
  const hasRoom = x + LABEL_WIDTH <= SCREEN_EDGE;
  return (
    <foreignObject
      x={hasRoom ? x : x - LABEL_WIDTH - 36}
      y={y - LABEL_HEIGHT / 2}
      width={LABEL_WIDTH}
      height={LABEL_HEIGHT}
    >
      <div className={`flex ${hasRoom ? "" : "justify-end"}`}>
        <span className="truncate rounded-md bg-neutral-900 px-2 py-1 text-[15px] leading-5 text-white">
          {text}
        </span>
      </div>
    </foreignObject>
  );
}
