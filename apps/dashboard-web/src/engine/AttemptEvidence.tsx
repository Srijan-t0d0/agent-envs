import type {
  AttemptDetail,
  AttemptPerformance,
  Step,
  TrialFile,
} from "@/client/types.gen.ts";
import { Tabs, TabsTrigger } from "@/components/ui/tabs";
import type { BuildFileUrl } from "@/lib/fileUrl.ts";
import { AttemptTimeline } from "@/performance/AttemptTimeline.tsx";
import { LazyPerformanceReport } from "@/performance/LazyPerformanceReport.tsx";
import { EvidenceTab, EvidenceTabsList } from "@/rollout/EvidenceTab.tsx";
import { RolloutFileList } from "@/rollout/RolloutFileList.tsx";
import { ScreenViewer } from "@/rollout/ScreenViewer.tsx";
import { StepDetail } from "@/rollout/StepDetail.tsx";

import { AttemptOutput } from "./AttemptOutput.tsx";
import { isUnfinished } from "./attemptStatus.ts";

type AttemptEvidenceProps = {
  attempt: AttemptDetail;
  performance: AttemptPerformance | undefined;
  steps: Step[];
  step: Step | undefined;
  onSelectStep: (stepNumber: number) => void;
  buildFileUrl: BuildFileUrl;
};

/** A rollout's tabs, for what the engine saves. */
export function AttemptEvidence({
  attempt,
  performance,
  steps,
  step,
  onSelectStep,
  buildFileUrl,
}: AttemptEvidenceProps) {
  const hasScreens = attempt.screenshots === "available";
  const files = attempt.files.map(
    (path): TrialFile => ({ folder: "trial", path }),
  );
  return (
    <Tabs
      defaultValue={hasScreens ? "screen" : step ? "step" : "output"}
      className="h-full min-h-0 gap-0"
    >
      <EvidenceTabsList>
        {hasScreens && <TabsTrigger value="screen">Screen</TabsTrigger>}
        {step && <TabsTrigger value="step">Step detail</TabsTrigger>}
        <TabsTrigger value="output">Output</TabsTrigger>
        <TabsTrigger value="performance">Performance</TabsTrigger>
        <TabsTrigger value="files">Files {files.length}</TabsTrigger>
      </EvidenceTabsList>
      {hasScreens && step && (
        <EvidenceTab name="screen">
          <ScreenViewer buildFileUrl={buildFileUrl} steps={steps} step={step} />
        </EvidenceTab>
      )}
      {step && (
        <EvidenceTab name="step">
          <StepDetail step={step} />
        </EvidenceTab>
      )}
      <EvidenceTab name="output">
        <AttemptOutput attempt={attempt} />
      </EvidenceTab>
      <EvidenceTab name="performance">
        {performance && (
          <LazyPerformanceReport
            performance={performance}
            time={
              <AttemptTimeline
                timeline={performance.timeline}
                isFinished={!isUnfinished(attempt.status)}
              />
            }
            steps={steps}
            selectedStep={step?.number}
            onSelectStep={onSelectStep}
          />
        )}
      </EvidenceTab>
      <EvidenceTab name="files">
        <RolloutFileList files={files} buildFileUrl={buildFileUrl} />
      </EvidenceTab>
    </Tabs>
  );
}
