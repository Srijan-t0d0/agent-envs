import {
  CircleCheck,
  CircleDashed,
  ChevronDown,
  ChevronUp,
  CircleX,
  type LucideIcon,
  TriangleAlert,
} from "lucide-react";

import type {
  CheckState,
  Diagnosis,
  HealthCheck,
  Lead,
  TrialDetail,
} from "@/client/types.gen.ts";
import { Button } from "@/components/ui/button";
import { formatCost, formatDuration } from "@/lib/format.ts";
import { jobHref } from "@/lib/route.ts";
import { TrialStatusBadge } from "@/shared/StatusBadges.tsx";
import { Disclosure } from "@/shared/Disclosure.tsx";
import { Muted, SectionLabel } from "@/shared/Labels.tsx";
import { SuspectBadge } from "@/shared/SuspectBadge.tsx";

import { usePanelCollapse } from "./usePanelCollapse.ts";

type DiagnosisPanelProps = {
  trial: TrialDetail;
  diagnosis: Diagnosis;
  onSelectStep: (stepNumber: number) => void;
};

/** Answers "was it the agent or the environment?" with the evidence beside it. */
export function DiagnosisPanel({
  trial,
  diagnosis,
  onSelectStep,
}: DiagnosisPanelProps) {
  const [isCollapsed, setIsCollapsed] = usePanelCollapse();
  const summary = (
    <>
      <TrialStatusBadge status={trial.status} stage={trial.stage} />
      <SuspectBadge suspect={diagnosis.suspect} />
    </>
  );
  const toggle = (
    <Button
      size="xs"
      variant="ghost"
      aria-expanded={!isCollapsed}
      onClick={() => setIsCollapsed(!isCollapsed)}
    >
      {isCollapsed ? <ChevronDown /> : <ChevronUp />}
      {isCollapsed ? "Details" : "Hide"}
    </Button>
  );

  if (isCollapsed) {
    return (
      <section
        aria-label="Diagnosis"
        className="flex min-h-11 shrink-0 flex-wrap items-center gap-x-3 gap-y-1 border-b px-4 py-2"
      >
        {summary}
        <h1 className="text-sm font-semibold">{diagnosis.headline}</h1>
        <ul className="flex flex-wrap gap-x-3">
          {diagnosis.checks
            .filter(({ state }) => state === "problem" || state === "warning")
            .map((check) => (
              <HealthCheckRow key={check.name} check={check} />
            ))}
        </ul>
        <span className="ml-auto">{toggle}</span>
      </section>
    );
  }
  return (
    <section
      aria-label="Diagnosis"
      className="relative grid shrink-0 *:min-w-0 gap-x-8 gap-y-4 border-b px-4 py-3 lg:max-h-[45dvh] lg:grid-cols-[1.1fr_1fr_1.1fr] lg:overflow-y-auto"
    >
      <span className="absolute top-2 right-3">{toggle}</span>
      <div className="space-y-2">
        <div className="flex flex-wrap items-center gap-2">{summary}</div>
        <h1 className="text-lg leading-snug font-semibold">
          {diagnosis.headline}
        </h1>
        <p className="text-sm break-words text-muted-foreground">
          {diagnosis.explanation}
        </p>
        <GradeSummary diagnosis={diagnosis} />
        <TrialFacts trial={trial} />
      </div>
      <div className="space-y-2">
        <SectionLabel>Environment checks</SectionLabel>
        <HealthCheckList checks={diagnosis.checks} />
      </div>
      <div className="space-y-2">
        <SectionLabel>Worth a look</SectionLabel>
        {diagnosis.leads.length === 0 && (
          <p className="text-sm text-muted-foreground">
            Nothing unusual was recorded.
          </p>
        )}
        <ul className="space-y-2">
          {diagnosis.leads.map((lead) => (
            <LeadRow key={lead.title} lead={lead} onSelectStep={onSelectStep} />
          ))}
        </ul>
      </div>
    </section>
  );
}

const MAX_DIFFERENCES = 2;

/** What the grader found wrong, and what it left unsaid. */
function GradeSummary({ diagnosis }: { diagnosis: Diagnosis }) {
  const { grade_differences: differences, grade_gap: gap } = diagnosis;
  const hiddenCount = differences.length - MAX_DIFFERENCES;
  if (differences.length === 0 && !gap) return null;
  return (
    <ul className="space-y-1 text-sm">
      {differences.slice(0, MAX_DIFFERENCES).map((difference) => (
        <li
          key={`${difference.subject} ${difference.actual}`}
          className="break-words"
        >
          {difference.subject}:{" "}
          <span className="text-bad">{difference.actual}</span>
        </li>
      ))}
      {hiddenCount > 0 && <li>and {hiddenCount} more in Grade</li>}
      {gap && <li>{gap}</li>}
    </ul>
  );
}

function TrialFacts({ trial }: { trial: TrialDetail }) {
  const facts = [
    trial.script ? `script ${trial.script}` : (trial.model ?? trial.agent),
    `${trial.step_count} steps`,
    trial.stop_reason && `stopped: ${trial.stop_reason.replaceAll("_", " ")}`,
    formatDuration(trial.duration_seconds),
    trial.cost_usd !== null && formatCost(trial.cost_usd),
  ].filter(Boolean);
  return (
    <p className="text-xs text-muted-foreground">
      {facts.join(" · ")} · in job{" "}
      <a className="underline" href={jobHref(trial.job_id)}>
        {trial.job_name}
      </a>
    </p>
  );
}

const CHECK_ICONS: Record<CheckState, { Icon: LucideIcon; color: string }> = {
  ok: { Icon: CircleCheck, color: "text-good" },
  warning: { Icon: TriangleAlert, color: "text-warn" },
  problem: { Icon: CircleX, color: "text-bad" },
  not_recorded: { Icon: CircleDashed, color: "text-muted-foreground" },
};

/** Checks that need attention are listed; the ones that passed fold into a line. */
function HealthCheckList({ checks }: { checks: HealthCheck[] }) {
  const passed = checks.filter(({ state }) => state === "ok");
  const others = checks.filter(({ state }) => state !== "ok");
  return (
    <>
      {others.length > 0 && (
        <ul className="space-y-1">
          {others.map((check) => (
            <HealthCheckRow key={check.name} check={check} />
          ))}
        </ul>
      )}
      {passed.length > 0 && (
        <Disclosure
          look="plain"
          title={`${passed.length} passed`}
          summary={passed.map(({ name }) => name).join(", ")}
        >
          <ul className="space-y-1">
            {passed.map((check) => (
              <HealthCheckRow key={check.name} check={check} />
            ))}
          </ul>
        </Disclosure>
      )}
    </>
  );
}

function HealthCheckRow({ check }: { check: HealthCheck }) {
  const { Icon, color } = CHECK_ICONS[check.state];
  return (
    <li className="flex gap-2 text-sm leading-snug">
      <Icon
        className={`mt-px size-4 shrink-0 ${color}`}
        aria-label={check.state.replace("_", " ")}
      />
      <span>
        {check.name} <Muted>{check.detail}</Muted>
      </span>
    </li>
  );
}

const MAX_STEP_BUTTONS = 8;

function LeadRow({
  lead,
  onSelectStep,
}: {
  lead: Lead;
  onSelectStep: (stepNumber: number) => void;
}) {
  const hiddenCount = lead.steps.length - MAX_STEP_BUTTONS;
  return (
    <li className="text-sm leading-snug">
      {lead.title} <Muted>{lead.detail}</Muted>
      {lead.steps.length > 0 && (
        <span className="mt-1 flex flex-wrap items-center gap-1">
          {lead.steps.slice(0, MAX_STEP_BUTTONS).map((stepNumber) => (
            <Button
              key={stepNumber}
              size="xs"
              variant="outline"
              aria-label={`Go to step ${stepNumber}`}
              onClick={() => onSelectStep(stepNumber)}
            >
              {stepNumber}
            </Button>
          ))}
          {hiddenCount > 0 && (
            <span className="text-xs text-muted-foreground">
              and {hiddenCount} more
            </span>
          )}
        </span>
      )}
    </li>
  );
}
