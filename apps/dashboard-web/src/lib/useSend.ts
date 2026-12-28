import { useState } from "react";

import { type ApiReply, describeProblem } from "./useRequest.ts";

export type SendState<Body> = {
  isSending: boolean;
  problem: string | undefined;
  /** Resolves to the answer, or to undefined when it was refused. */
  send: (
    sendRequest: () => Promise<ApiReply<Body>>,
  ) => Promise<Body | undefined>;
};

/** Sends a request that changes something, once, when the reader asks for it. */
export function useSend<Body>(): SendState<Body> {
  const [isSending, setIsSending] = useState(false);
  const [problem, setProblem] = useState<string>();
  const send = async (sendRequest: () => Promise<ApiReply<Body>>) => {
    setIsSending(true);
    setProblem(undefined);
    try {
      const { data, error } = await sendRequest();
      if (data === undefined) setProblem(describeProblem(error));
      return data;
    } catch (error) {
      setProblem(describeProblem(error));
      return undefined;
    } finally {
      setIsSending(false);
    }
  };
  return { isSending, problem, send };
}
