import {
  useEffect,
  useState,
  type KeyboardEvent,
  type PointerEvent,
} from "react";

// Slack-style draggable sidebar edge. The width lives in the `--sidebar-width`
// CSS variable (read by `.workspace-shell`) and persists across reloads.
const KEY = "chatter.sidebarWidth";
const DEFAULT = 260;
const MIN = 220;
const RAIL = 70;

function maxWidth() {
  return Math.max(MIN, Math.min(600, Math.round(window.innerWidth * 0.5)));
}

function clamp(n: number) {
  return Math.min(maxWidth(), Math.max(MIN, Math.round(n)));
}

function stored() {
  const n = Number(window.localStorage.getItem(KEY));
  return Number.isFinite(n) && n > 0 ? clamp(n) : DEFAULT;
}

export function SidebarResizer() {
  const [width, setWidth] = useState(stored);
  const [dragging, setDragging] = useState(false);

  useEffect(() => {
    document.documentElement.style.setProperty("--sidebar-width", `${width}px`);
    window.localStorage.setItem(KEY, String(width));
  }, [width]);

  useEffect(() => {
    const onResize = () => setWidth((w) => clamp(w));
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

  function onPointerDown(event: PointerEvent<HTMLDivElement>) {
    if (event.button !== 0) return;
    event.preventDefault();
    event.currentTarget.setPointerCapture(event.pointerId);
    setDragging(true);
  }

  function onPointerMove(event: PointerEvent<HTMLDivElement>) {
    if (!dragging) return;
    setWidth(clamp(event.clientX - RAIL));
  }

  function onPointerUp(event: PointerEvent<HTMLDivElement>) {
    if (!dragging) return;
    event.currentTarget.releasePointerCapture(event.pointerId);
    setDragging(false);
  }

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const step = event.shiftKey ? 40 : 10;
    if (event.key === "ArrowLeft") setWidth((w) => clamp(w - step));
    else if (event.key === "ArrowRight") setWidth((w) => clamp(w + step));
    else if (event.key === "Home") setWidth(MIN);
    else if (event.key === "End") setWidth(maxWidth());
    else return;
    event.preventDefault();
  }

  return (
    <div
      className={`sidebar-resizer${dragging ? " dragging" : ""}`}
      role="separator"
      aria-orientation="vertical"
      aria-label="Resize sidebar"
      aria-valuemin={MIN}
      aria-valuemax={maxWidth()}
      aria-valuenow={width}
      tabIndex={0}
      title="Drag to resize · double-click to reset"
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      onPointerCancel={onPointerUp}
      onDoubleClick={() => setWidth(DEFAULT)}
      onKeyDown={onKeyDown}
    />
  );
}
