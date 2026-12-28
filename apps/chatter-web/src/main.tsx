import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource/lato/latin-400.css";
import "@fontsource/lato/latin-700.css";
import "@fontsource/lato/latin-900.css";
import { App } from "./App";
import "./style.css";

// Slack-style permalinks (/archives/<channel>/p<ts>[?thread_ts=..]) open the
// exact message through the app's own ?channel=&message=&thread= route.
const permalink = /^\/archives\/([A-Z0-9]+)(?:\/p([0-9]{7,}))?\/?$/.exec(
  window.location.pathname,
);
if (permalink) {
  const [, channel, packed] = permalink;
  const target = new URL("/", window.location.origin);
  target.searchParams.set("channel", channel);
  if (packed) {
    target.searchParams.set(
      "message",
      `${packed.slice(0, -6)}.${packed.slice(-6)}`,
    );
    const thread = new URLSearchParams(window.location.search).get("thread_ts");
    if (thread && /^[0-9]+\.[0-9]{6}$/.test(thread))
      target.searchParams.set("thread", thread);
  }
  window.history.replaceState(null, "", target);
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
