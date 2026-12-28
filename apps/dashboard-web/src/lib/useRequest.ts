import { useCallback, useEffect, useRef, useState } from "react";

type ApiReply<Body> = { data?: Body; error?: unknown };
type Outcome<Body> = { body?: Body; problem?: string };

export type RequestState<Body> = Outcome<Body> & { reload: () => void };

/**
 * Sends a request when `requestKey` changes. The body for an earlier key is
 * dropped. During a reload the old body stays, and it stays if the reload fails.
 */
export function useRequest<Body>(
  requestKey: string,
  sendRequest: () => Promise<ApiReply<Body>>,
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
  if (answer.requestKey !== requestKey) return { reload };
  return { body: answer.body, problem: answer.problem, reload };
}

function describeProblem(error: unknown): string {
  if (error instanceof TypeError) return "Cannot reach the dashboard server.";
  if (typeof error === "object" && error && "detail" in error) {
    if (typeof error.detail === "string") return error.detail;
  }
  return "The server could not answer this request.";
}
