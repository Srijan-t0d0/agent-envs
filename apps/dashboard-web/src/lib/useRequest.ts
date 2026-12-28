import { useCallback, useEffect, useRef, useState } from "react";

export type ApiReply<Body> = { data?: Body; error?: unknown };
type Outcome<Body> = { body?: Body; problem?: string };

export type RequestState<Body> = Outcome<Body> & { reload: () => void };

const REFRESH_INTERVAL_MS = 2000;

/**
 * Sends a request when `requestKey` changes. The body for an earlier key is
 * dropped. During a reload the old body stays, and it stays if the reload fails.
 * While `isLive`, it asks again two seconds after each answer.
 */
export function useRequest<Body>(
  requestKey: string,
  sendRequest: () => Promise<ApiReply<Body>>,
  { isLive = false } = {},
): RequestState<Body> {
  const [answer, setAnswer] = useState<Outcome<Body> & { requestKey: string }>({
    requestKey,
  });
  const [reloadCount, setReloadCount] = useState(0);
  const latestSendRequest = useRef(sendRequest);
  latestSendRequest.current = sendRequest;

  useEffect(() => {
    let isOutdated = false;
    const showOutcome = ({ body, problem }: Outcome<Body>) => {
      if (isOutdated) return;
      setAnswer((previous) => {
        const previousBody =
          previous.requestKey === requestKey ? previous.body : undefined;
        return { requestKey, body: body ?? previousBody, problem };
      });
    };
    latestSendRequest.current().then(
      ({ data, error }) =>
        showOutcome(
          data === undefined
            ? { problem: describeProblem(error) }
            : { body: data },
        ),
      (error: unknown) => showOutcome({ problem: describeProblem(error) }),
    );
    return () => {
      isOutdated = true;
    };
  }, [requestKey, reloadCount]);

  const reload = useCallback(() => setReloadCount((count) => count + 1), []);

  const wasLive = useRef(isLive);
  useEffect(() => {
    // One last look when it ends, since the final part may have come in between.
    if (wasLive.current && !isLive) reload();
    wasLive.current = isLive;
    if (!isLive) return;
    const timer = window.setTimeout(reload, REFRESH_INTERVAL_MS);
    return () => window.clearTimeout(timer);
  }, [isLive, answer, reload]);

  if (answer.requestKey !== requestKey) return { reload };
  return { body: answer.body, problem: answer.problem, reload };
}

export function describeProblem(error: unknown): string {
  if (error instanceof TypeError) return "Cannot reach the dashboard server.";
  if (typeof error === "object" && error && "detail" in error) {
    if (typeof error.detail === "string") return error.detail;
  }
  return "The server could not answer this request.";
}
