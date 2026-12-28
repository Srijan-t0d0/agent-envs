import type { OutgoingTab } from "./Drafts";

// What the page URL says should be open.
export function outgoingTabFromUrl(): OutgoingTab {
  const tab = new URLSearchParams(window.location.search).get("tab");
  return tab === "sent" || tab === "scheduled" ? tab : "drafts";
}

/** "todos" for ?view=todos (and the legacy ?view=later), "saved" for ?view=saved. */
export function laterFromUrl(): "todos" | "saved" | null {
  const url = new URL(window.location.href);
  const view = url.searchParams.get("view");
  if (view === "later") {
    // Old links keep working: redirect ?view=later to ?view=todos in place.
    url.searchParams.set("view", "todos");
    window.history.replaceState(window.history.state, "", url);
    return "todos";
  }
  return view === "todos" || view === "saved" ? view : null;
}
export function searchFromUrl(): string | null {
  const params = new URLSearchParams(window.location.search);
  return params.get("view") === "search" ? (params.get("q") ?? "") : null;
}
export function selectedFromUrl(): string | null {
  return new URLSearchParams(window.location.search).get("channel");
}
