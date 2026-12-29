import type { ReactNode } from "react";

import type { Performance, Step } from "@/client/types.gen.ts";
import { ReportSection } from "@/performance/ReportSection.tsx";

import { ResourceReport } from "./ResourceReport.tsx";
import { SetupFacts } from "./SetupFacts.tsx";
import { TimeBreakdown } from "./TimeBreakdown.tsx";
import { TokenReport } from "./TokenReport.tsx";
import { ToolLatencyTable } from "./ToolLatencyTable.tsx";

type PerformanceReportProps = {
  performance: Performance;
  /** Where the time went, for a run that knows more than its stages. */
  time?: ReactNode;
  steps: Step[];
  selectedStep: number | undefined;
  onSelectStep: (stepNumber: number) => void;
};

/** What ran, and what it took: time, tokens, money, processor, memory and network. */
export function PerformanceReport({
  performance,
  time,
  steps,
  selectedStep,
  onSelectStep,
}: PerformanceReportProps) {
  return (
    <div className="space-y-6">
      <ReportSection title="What ran">
        <SetupFacts setup={performance.setup} />
      </ReportSection>
      <ReportSection title="Where the time went">
        {time ?? <TimeBreakdown performance={performance} />}
      </ReportSection>
      <ReportSection title="Tool calls">
        <ToolLatencyTable tools={performance.tools} />
      </ReportSection>
      <ReportSection title="Tokens and price">
        <TokenReport performance={performance} turnCount={steps.length} />
      </ReportSection>
      <ReportSection title="Processor, memory and network">
        <ResourceReport
          resources={performance.resources}
          steps={steps}
          selectedStep={selectedStep}
          onSelectStep={onSelectStep}
        />
      </ReportSection>
    </div>
  );
}
