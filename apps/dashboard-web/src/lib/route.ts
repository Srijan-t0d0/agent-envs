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
  | { page: "job"; jobId: string; filter: RolloutFilter }
  | { page: "queue" }
  | { page: "submit-job" }
  | { page: "engine-job"; jobId: string }
  | { page: "attempt"; attemptId: string; stepNumber: number };

// Routes live after the "#", so the server only ever has one page to serve.
// "?show=failed" is a list's filter; a rollout keeps it for previous and next.

export const HOME_HREF = "#/";
export const JOBS_HREF = "#/jobs";
export const QUEUE_HREF = "#/queue";
export const SUBMIT_JOB_HREF = "#/queue/new";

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

export function attemptHref(attemptId: string, stepNumber = 1): string {
  return buildHref(["queue", attemptId, `${stepNumber}`]);
}

export function engineJobHref(jobId: string): string {
  return buildHref(["queue", "job", jobId]);
}

/** The address changes at once; components using useRoute follow a moment later. */
export function currentStepNumber(): number {
  const route = parseRoute(window.location.hash);
  return "stepNumber" in route ? route.stepNumber : 1;
}

/** The run on this page, at another step; null on a page that has no steps. */
export function hrefAtStep(stepNumber: number): string | null {
  const route = parseRoute(window.location.hash);
  if (route.page === "attempt") return attemptHref(route.attemptId, stepNumber);
  if (route.page !== "rollout") return null;
  const { jobId, trialName, filter } = route;
  return rolloutHref(jobId, trialName, { stepNumber, filter });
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
    return {
      page: "rollout",
      jobId: first,
      trialName: second,
      stepNumber: parseStepNumber(third),
      filter,
    };
  }
  if (page === "queue") {
    if (first === "new") return { page: "submit-job" };
    if (first === "job" && second) return { page: "engine-job", jobId: second };
    return first
      ? {
          page: "attempt",
          attemptId: first,
          stepNumber: parseStepNumber(second),
        }
      : { page: "queue" };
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

function parseStepNumber(text: string | undefined): number {
  return Math.max(1, Number.parseInt(text ?? "", 10) || 1);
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
