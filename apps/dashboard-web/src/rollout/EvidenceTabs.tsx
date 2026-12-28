import type {
  Diagnosis,
  Performance,
  Step,
  TrialDetail,
} from "@/client/types.gen.ts";
import { Tabs, TabsTrigger } from "@/components/ui/tabs";
import type { BuildFileUrl } from "@/lib/fileUrl.ts";
import { LazyPerformanceReport } from "@/performance/LazyPerformanceReport.tsx";
import { EmptyState, Notice } from "@/shared/Notices.tsx";

import { EvidenceTab, EvidenceTabsList } from "./EvidenceTab.tsx";
import { GradeReport } from "./GradeReport.tsx";
import { ScreenViewer } from "./ScreenViewer.tsx";
import { StepDetail } from "./StepDetail.tsx";
import { RolloutFileList } from "./RolloutFileList.tsx";
import { WorldChangeList } from "./WorldChangeList.tsx";

type EvidenceTabsProps = {
  trial: TrialDetail;
  diagnosis: Diagnosis | undefined;
  performance: Performance | undefined;
  steps: Step[];
  step: Step | undefined;
  onSelectStep: (stepNumber: number) => void;
  buildFileUrl: BuildFileUrl;
};

/** The first two tabs follow the selected step; the others are about the whole run. */
export function EvidenceTabs({
  trial,
  diagnosis,
  performance,
  steps,
  step,
  onSelectStep,
  buildFileUrl,
}: EvidenceTabsProps) {
  const hasScreens = trial.screenshots !== "none";
  const changeCount = diagnosis?.world_changes?.length;
  return (
    <Tabs
      defaultValue={hasScreens ? "screen" : step ? "step" : "grade"}
      className="h-full min-h-0 gap-0"
    >
      <EvidenceTabsList>
        {hasScreens && <TabsTrigger value="screen">Screen</TabsTrigger>}
        <TabsTrigger value="step">Step detail</TabsTrigger>
        <TabsTrigger value="world">
          World changes{changeCount === undefined ? "" : ` ${changeCount}`}
        </TabsTrigger>
        <TabsTrigger value="grade">Grade</TabsTrigger>
        <TabsTrigger value="performance">Performance</TabsTrigger>
        <TabsTrigger value="files">Files {trial.files.length}</TabsTrigger>
      </EvidenceTabsList>
      {hasScreens && (
        <EvidenceTab name="screen">
          {trial.screenshots === "missing" ? (
            <Notice>
              This run took screenshots, but they are not in the job folder.
              Start the dashboard with --evidence and the folder that holds its
              attempts to see them.
            </Notice>
          ) : (
            step && (
              <ScreenViewer
                buildFileUrl={buildFileUrl}
                steps={steps}
                step={step}
              />
            )
          )}
        </EvidenceTab>
      )}
      <EvidenceTab name="step">
        {step ? (
          <StepDetail step={step} />
        ) : (
          <EmptyState>This run saved no steps.</EmptyState>
        )}
      </EvidenceTab>
      <EvidenceTab name="world">
        {diagnosis && <WorldChangeList changes={diagnosis.world_changes} />}
      </EvidenceTab>
      <EvidenceTab name="grade">
        <GradeReport
          trial={trial}
          differences={diagnosis?.grade_differences ?? []}
          gradeGap={diagnosis?.grade_gap ?? null}
        />
      </EvidenceTab>
      <EvidenceTab name="performance">
        {performance && (
          <LazyPerformanceReport
            performance={performance}
            steps={steps}
            selectedStep={step?.number}
            onSelectStep={onSelectStep}
          />
        )}
      </EvidenceTab>
      <EvidenceTab name="files">
        <RolloutFileList files={trial.files} buildFileUrl={buildFileUrl} />
      </EvidenceTab>
    </Tabs>
  );
}
