import type { StepPage } from "@/client/types.gen.ts";
import {
  type ApiReply,
  type RequestState,
  useRequest,
} from "@/lib/useRequest.ts";

const STEPS_PER_REQUEST = 100;

export type LoadStepPage = (query: {
  offset: number;
  limit: number;
}) => Promise<ApiReply<StepPage>>;

/** The whole trajectory: the transcript and the timeline both need every step. */
export function useAllSteps(
  requestKey: string,
  loadPage: LoadStepPage,
  isLive: boolean,
): RequestState<StepPage> {
  const loadAllSteps = async () => {
    const firstReply = await loadPage({ offset: 0, limit: STEPS_PER_REQUEST });
    if (!firstReply.data) return firstReply;
    const steps = [...firstReply.data.steps];
    while (steps.length < firstReply.data.total_steps) {
      const reply = await loadPage({
        offset: steps.length,
        limit: STEPS_PER_REQUEST,
      });
      if (!reply.data) return reply;
      if (reply.data.steps.length === 0) break;
      steps.push(...reply.data.steps);
    }
    return { data: { ...firstReply.data, steps } };
  };
  return useRequest(requestKey, loadAllSteps, { isLive });
}
