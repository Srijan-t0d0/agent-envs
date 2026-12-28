import { listSteps } from "@/client/sdk.gen.ts";
import type { StepPage } from "@/client/types.gen.ts";
import { type RequestState, useRequest } from "@/lib/useRequest.ts";

const STEPS_PER_REQUEST = 100;

/** The whole trajectory: the transcript and the timeline both need every step. */
export function useAllSteps(
  jobId: string,
  trialName: string,
  isLive: boolean,
): RequestState<StepPage> {
  const loadAllSteps = async () => {
    const loadPage = (offset: number) =>
      listSteps({
        path: { job_id: jobId, trial_name: trialName },
        query: { offset, limit: STEPS_PER_REQUEST },
      });
    const firstReply = await loadPage(0);
    if (!firstReply.data) return firstReply;
    const steps = [...firstReply.data.steps];
    while (steps.length < firstReply.data.total_steps) {
      const reply = await loadPage(steps.length);
      if (!reply.data) return reply;
      if (reply.data.steps.length === 0) break;
      steps.push(...reply.data.steps);
    }
    return { data: { ...firstReply.data, steps } };
  };
  return useRequest(`${jobId}/${trialName}/steps`, loadAllSteps, { isLive });
}
