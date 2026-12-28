import { useSyncExternalStore } from "react";

export type RolloutFilter = "all" | "failed" | "no_result" | "passed";

export type Route =
  | { page: "environments"; environment: string | null }
  | {
      page: "task";
      environment: string;
      taskName: string;
      filter: RolloutFilter;
    }
  | {
      page: "rollout";
      jobId: string;
      trialName: string;
      stepNumber: number;
      filter: RolloutFilter;
    }
  | { page: "jobs" }
  | { page: "job"; jobId: string; filter: RolloutFilter };

// Routes live after the "#", so the server only ever has one page to serve.
// "?show=failed" is a list's filter; a rollout keeps it for previous and next.

export const HOME_HREF = "#/";
export const JOBS_HREF = "#/jobs";

export function environmentHref(environment: string): string {
  return buildHref(["env", environment]);
}

export function taskHref(
  environment: string,
  taskName: string,
  filter: RolloutFilter = "all",
): string {
  return buildHref(["env", environment, taskName], filter);
}

export function jobHref(jobId: string, filter: RolloutFilter = "all"): string {
  return buildHref(["jobs", jobId], filter);
}

export function rolloutHref(
  jobId: string,
  trialName: string,
  { stepNumber = 1, filter = "all" as RolloutFilter } = {},
): string {
  return buildHref(["rollout", jobId, trialName, `${stepNumber}`], filter);
}

/** The address changes at once; components using useRoute follow a moment later. */
export function currentRoute(): Route {
  return parseRoute(window.location.hash);
}

export function useRoute(): Route {
  return parseRoute(
    useSyncExternalStore(subscribeToHash, () => window.location.hash),
  );
}

function buildHref(segments: string[], filter: RolloutFilter = "all"): string {
  const path = segments.map(encodeURIComponent).join("/");
  return `#/${path}${filter === "all" ? "" : `?show=${filter}`}`;
}

function parseRoute(hash: string): Route {
  const [path, query] = hash.replace(/^#\/?/, "").split("?");
  const filter = parseFilter(new URLSearchParams(query).get("show"));
  const [page, first, second, third] = decodeSegments(path);
  if (page === "env" && first) {
    return second
      ? { page: "task", environment: first, taskName: second, filter }
      : { page: "environments", environment: first };
  }
  if (page === "jobs")
    return first ? { page: "job", jobId: first, filter } : { page: "jobs" };
  if (page === "rollout" && first && second) {
    const stepNumber = Math.max(1, Number.parseInt(third, 10) || 1);
    return {
      page: "rollout",
      jobId: first,
      trialName: second,
      stepNumber,
      filter,
    };
  }
  return { page: "environments", environment: null };
}

function decodeSegments(path: string): string[] {
  try {
    return path.split("/").map(decodeURIComponent);
  } catch {
    return [];
  }
}

function parseFilter(text: string | null): RolloutFilter {
  return text === "failed" || text === "no_result" || text === "passed"
    ? text
    : "all";
}

function subscribeToHash(onHashChange: () => void): () => void {
  window.addEventListener("hashchange", onHashChange);
  return () => window.removeEventListener("hashchange", onHashChange);
}
