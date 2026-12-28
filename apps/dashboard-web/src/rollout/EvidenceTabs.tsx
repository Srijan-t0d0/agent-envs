import { lazy, Suspense, type ReactNode } from "react";

import type {
  Diagnosis,
  Performance,
  Step,
  TrialDetail,
} from "@/client/types.gen.ts";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { EmptyState, Notice } from "@/shared/Notices.tsx";

import { GradeReport } from "./GradeReport.tsx";
import { ScreenViewer } from "./ScreenViewer.tsx";
import { StepDetail } from "./StepDetail.tsx";
import { RolloutFileList } from "./RolloutFileList.tsx";
import { WorldChangeList } from "./WorldChangeList.tsx";

/** Loaded when its tab opens, because the chart library is large. */
const PerformanceReport = lazy(async () => ({
  default: (await import("@/performance/PerformanceReport.tsx"))
    .PerformanceReport,
}));

type EvidenceTabsProps = {
  trial: TrialDetail;
  diagnosis: Diagnosis | undefined;
  performance: Performance | undefined;
  steps: Step[];
  step: Step | undefined;
  onSelectStep: (stepNumber: number) => void;
};

/** The first two tabs follow the selected step; the others are about the whole run. */
export function EvidenceTabs({
  trial,
  diagnosis,
  performance,
  steps,
  step,
  onSelectStep,
}: EvidenceTabsProps) {
  const hasScreens = trial.screenshots !== "none";
  const changeCount = diagnosis?.world_changes?.length;
  return (
    <Tabs
      defaultValue={hasScreens ? "screen" : step ? "step" : "grade"}
      className="h-full min-h-0 gap-0"
    >
      <TabsList
        variant="line"
        className="w-full justify-start overflow-x-auto overflow-y-hidden border-b px-2 *:flex-none"
      >
        {hasScreens && <TabsTrigger value="screen">Screen</TabsTrigger>}
        <TabsTrigger value="step">Step detail</TabsTrigger>
        <TabsTrigger value="world">
          World changes{changeCount === undefined ? "" : ` ${changeCount}`}
        </TabsTrigger>
        <TabsTrigger value="grade">Grade</TabsTrigger>
        <TabsTrigger value="performance">Performance</TabsTrigger>
        <TabsTrigger value="files">Files {trial.files.length}</TabsTrigger>
      </TabsList>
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
                jobId={trial.job_id}
                trialName={trial.name}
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
          <Suspense fallback={<EmptyState>Loading…</EmptyState>}>
            <PerformanceReport
              performance={performance}
              steps={steps}
              selectedStep={step?.number}
              onSelectStep={onSelectStep}
            />
          </Suspense>
        )}
      </EvidenceTab>
      <EvidenceTab name="files">
        <RolloutFileList trial={trial} />
      </EvidenceTab>
    </Tabs>
  );
}

function EvidenceTab({
  name,
  children,
}: {
  name: string;
  children: ReactNode;
}) {
  return (
    <TabsContent value={name} className="min-h-0 overflow-y-auto p-3">
      {children}
    </TabsContent>
  );
}
