import { useEffect, useState } from "react";

import {
  getDiagnosis,
  getPerformance,
  getTrial,
  listSteps,
} from "@/client/sdk.gen.ts";
import type { Step, TrialDetail, TrialFile } from "@/client/types.gen.ts";
import { trialFileUrl } from "@/lib/fileUrl.ts";
import {
  HOME_HREF,
  type RolloutFilter,
  environmentHref,
  taskHref,
} from "@/lib/route.ts";
import { useDocumentTitle } from "@/lib/useDocumentTitle.ts";
import { useRequest } from "@/lib/useRequest.ts";
import { Breadcrumbs } from "@/shared/Breadcrumbs.tsx";
import { Notice, RequestNotice } from "@/shared/Notices.tsx";
import { TrialStatusBadge } from "@/shared/StatusBadges.tsx";
import { DiagnosisPanel } from "@/rollout/DiagnosisPanel.tsx";
import { EvidenceTabs } from "@/rollout/EvidenceTabs.tsx";
import { RunSplitView } from "@/rollout/RunSplitView.tsx";
import { Timeline } from "@/rollout/Timeline.tsx";
import { Transcript } from "@/rollout/Transcript.tsx";
import { RolloutSwitcher } from "@/rollout/RolloutSwitcher.tsx";
import { useFollowLatestStep } from "@/rollout/useFollowLatestStep.ts";
import { useAllSteps } from "@/rollout/useAllSteps.ts";
import { useStepNavigation } from "@/rollout/useStepNavigation.ts";

const NO_STEPS: Step[] = [];

type RolloutPageProps = {
  jobId: string;
  trialName: string;
  requestedStep: number;
  filter: RolloutFilter;
};

export function RolloutPage({
  jobId,
  trialName,
  requestedStep,
  filter,
}: RolloutPageProps) {
  useDocumentTitle(trialName);
  const path = { job_id: jobId, trial_name: trialName };
  const [isRunning, setIsRunning] = useState(false);
  const trialRequest = useRequest("trial", () => getTrial({ path }), {
    isLive: isRunning,
  });
  const status = trialRequest.body?.status;
  useEffect(() => setIsRunning(status === "running"), [status]);
  const diagnosisRequest = useRequest(
    "diagnosis",
    () => getDiagnosis({ path }),
    { isLive: isRunning },
  );
  const performanceRequest = useRequest(
    "performance",
    () => getPerformance({ path }),
    { isLive: isRunning },
  );
  const stepsRequest = useAllSteps(
    "steps",
    (query) => listSteps({ path, query }),
    isRunning,
  );
  const buildFileUrl = (file: TrialFile) =>
    trialFileUrl(jobId, trialName, file);
  const steps = stepsRequest.body?.steps ?? NO_STEPS;
  const navigation = useStepNavigation(steps);
  useFollowLatestStep(isRunning, steps.length, requestedStep, navigation);

  const trial = trialRequest.body;
  const task = splitTaskName(trial?.task);
  const diagnosis = diagnosisRequest.body;
  // The panel above takes height, so wait for it: the selected step stays in view.
  const isDiagnosisSettled = !!diagnosis || !!diagnosisRequest.problem;
  const selectedStep = Math.min(requestedStep, Math.max(steps.length, 1));
  const isReady = trial && stepsRequest.body && isDiagnosisSettled;
  const transcript = isReady && (
    <Transcript
      instruction={trial.instruction}
      isRunning={isRunning}
      ending={<RolloutEnding trial={trial} />}
      steps={steps}
      selectedStep={selectedStep}
      onSelectStep={navigation.selectStep}
    />
  );
  const evidence = isReady && (
    <div className="flex h-full min-h-0 flex-col">
      <div className="min-h-0 flex-1">
        <EvidenceTabs
          trial={trial}
          diagnosis={diagnosis}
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
  );
  return (
    <main className="flex min-h-dvh flex-col lg:h-dvh lg:min-h-160">
      <header className="flex min-h-11 shrink-0 flex-wrap items-center justify-between gap-4 border-b px-4">
        <Breadcrumbs
          parents={[
            { label: "Environments", href: HOME_HREF },
            ...(task
              ? [
                  {
                    label: task.environment,
                    href: environmentHref(task.environment),
                  },
                  {
                    label: task.name,
                    href: taskHref(task.environment, task.name, filter),
                  },
                ]
              : []),
          ]}
          current={trialName.split("__").at(-1) ?? trialName}
        />
        {task && (
          <RolloutSwitcher
            task={task}
            jobId={jobId}
            trialName={trialName}
            filter={filter}
          />
        )}
      </header>
      {[
        { subject: "rollout", request: trialRequest },
        { subject: "diagnosis", request: diagnosisRequest },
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
      {trial && diagnosis && (
        <DiagnosisPanel
          trial={trial}
          diagnosis={diagnosis}
          onSelectStep={navigation.selectStep}
        />
      )}
      {stepsRequest.body?.has_unreadable_lines && (
        <Notice>
          Some lines of this trajectory could not be read, so steps may be
          missing.
        </Notice>
      )}
      {transcript && evidence && (
        <RunSplitView transcript={transcript} evidence={evidence} />
      )}
    </main>
  );
}

function RolloutEnding({ trial }: { trial: TrialDetail }) {
  return (
    <>
      <TrialStatusBadge status={trial.status} stage={trial.stage} />
      {trial.stop_reason && (
        <span>Stopped: {trial.stop_reason.replaceAll("_", " ")}</span>
      )}
      {trial.exception && <span>{trial.exception.type}</span>}
    </>
  );
}

/** An unfinished rollout has no "environment/task" name yet, so it has no parents. */
function splitTaskName(
  fullName: string | undefined,
): { environment: string; name: string } | null {
  const [environment, name] = fullName?.split("/") ?? [];
  return environment && name ? { environment, name } : null;
}
