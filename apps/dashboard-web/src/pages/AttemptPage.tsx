import { useEffect, useState } from "react";

import {
  getAttempt,
  getAttemptPerformance,
  listAttemptSteps,
} from "@/client/sdk.gen.ts";
import type { Step, TrialFile } from "@/client/types.gen.ts";
import { AttemptEvidence } from "@/engine/AttemptEvidence.tsx";
import { AttemptHeader } from "@/engine/AttemptHeader.tsx";
import { AttemptStatusBadge } from "@/engine/AttemptStatusBadge.tsx";
import { isUnfinished } from "@/engine/attemptStatus.ts";
import { attemptFileUrl } from "@/lib/fileUrl.ts";
import { engineJobHref, QUEUE_HREF } from "@/lib/route.ts";
import { useDocumentTitle } from "@/lib/useDocumentTitle.ts";
import { useRequest } from "@/lib/useRequest.ts";
import { RunSplitView } from "@/rollout/RunSplitView.tsx";
import { Timeline } from "@/rollout/Timeline.tsx";
import { Transcript } from "@/rollout/Transcript.tsx";
import { useAllSteps } from "@/rollout/useAllSteps.ts";
import { useFollowLatestStep } from "@/rollout/useFollowLatestStep.ts";
import { useStepNavigation } from "@/rollout/useStepNavigation.ts";
import { Breadcrumbs } from "@/shared/Breadcrumbs.tsx";
import { RequestNotice } from "@/shared/Notices.tsx";

const NO_STEPS: Step[] = [];

type AttemptPageProps = { attemptId: string; requestedStep: number };

/** One attempt by the engine, read with the same views as a Harbor rollout. */
export function AttemptPage({ attemptId, requestedStep }: AttemptPageProps) {
  const path = { attempt_id: attemptId };
  const [isChanging, setIsChanging] = useState(false);
  const attemptRequest = useRequest("attempt", () => getAttempt({ path }), {
    isLive: isChanging,
  });
  const attempt = attemptRequest.body;
  const status = attempt?.status;
  useDocumentTitle(attempt?.task ?? "Attempt");
  useEffect(() => setIsChanging(!!status && isUnfinished(status)), [status]);
  const isRunning = status === "running";
  const performanceRequest = useRequest(
    "performance",
    () => getAttemptPerformance({ path }),
    { isLive: isRunning },
  );
  const stepsRequest = useAllSteps(
    "steps",
    (query) => listAttemptSteps({ path, query }),
    isRunning,
  );
  const steps = stepsRequest.body?.steps ?? NO_STEPS;
  const navigation = useStepNavigation(steps);
  useFollowLatestStep(isRunning, steps.length, requestedStep, navigation);
  const selectedStep = Math.min(requestedStep, Math.max(steps.length, 1));
  const buildFileUrl = (file: TrialFile) => attemptFileUrl(attemptId, file);
  return (
    <main className="flex min-h-dvh flex-col lg:h-dvh lg:min-h-160">
      <header className="flex min-h-11 shrink-0 items-center border-b px-4">
        <Breadcrumbs
          parents={[
            { label: "Queue", href: QUEUE_HREF },
            ...(attempt
              ? [
                  {
                    label: `Job ${attempt.job_id.slice(0, 8)}`,
                    href: engineJobHref(attempt.job_id),
                  },
                ]
              : []),
          ]}
          current={attemptId.slice(0, 8)}
        />
      </header>
      {[
        { subject: "attempt", request: attemptRequest },
        { subject: "steps", request: stepsRequest },
        { subject: "performance", request: performanceRequest },
      ].map(({ subject, request }) => (
        <RequestNotice
          key={subject}
          subject={subject}
          isLoaded={!!request.body}
          problem={request.problem}
          onRetry={request.reload}
        />
      ))}
      {attempt && (
        <AttemptHeader attempt={attempt} onChange={attemptRequest.reload} />
      )}
      {attempt && stepsRequest.body && (
        <RunSplitView
          transcript={
            <Transcript
              instruction={attempt.instruction}
              isRunning={isChanging}
              ending={<AttemptStatusBadge attempt={attempt} />}
              steps={steps}
              selectedStep={selectedStep}
              onSelectStep={navigation.selectStep}
            />
          }
          evidence={
            <div className="flex h-full min-h-0 flex-col">
              <div className="min-h-0 flex-1">
                <AttemptEvidence
                  attempt={attempt}
                  performance={performanceRequest.body}
                  steps={steps}
                  step={steps[selectedStep - 1]}
                  onSelectStep={navigation.selectStep}
                  buildFileUrl={buildFileUrl}
                />
              </div>
              {steps.length > 0 && (
                <Timeline
                  buildFileUrl={buildFileUrl}
                  steps={steps}
                  selectedStep={selectedStep}
                  navigation={navigation}
                />
              )}
            </div>
          }
        />
      )}
    </main>
  );
}
