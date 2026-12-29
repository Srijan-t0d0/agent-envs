import { useEffect, useState } from "react";

import { getEngineJob } from "@/client/sdk.gen.ts";
import type { EngineJobReport } from "@/client/types.gen.ts";
import { Badge } from "@/components/ui/badge";
import { AttemptTable } from "@/engine/AttemptTable.tsx";
import { isUnfinished } from "@/engine/attemptStatus.ts";
import { AttemptWaterfall } from "@/engine-job/AttemptWaterfall.tsx";
import { ColorLegend } from "@/engine-job/ColorLegend.tsx";
import { JobHeadline } from "@/engine-job/JobHeadline.tsx";
import { JobSection } from "@/engine-job/JobSection.tsx";
import { LazyWorldsChart } from "@/engine-job/LazyWorldsChart.tsx";
import { MachineUsage } from "@/engine-job/MachineUsage.tsx";
import { describeLongestWait } from "@/engine-job/machineViews.ts";
import { NetworkTables } from "@/engine-job/NetworkTables.tsx";
import { PodTables } from "@/engine-job/PodTables.tsx";
import {
  AttemptProblemTable,
  WarningTable,
} from "@/engine-job/ProblemTables.tsx";
import { StageShares } from "@/engine-job/StageShares.tsx";
import { POD_PHASE_COLORS, STAGE_COLORS } from "@/engine-job/stageStyle.ts";
import { StepSummaryTable } from "@/engine-job/StepSummaryTable.tsx";
import { countOf, formatShare } from "@/lib/format.ts";
import { QUEUE_HREF } from "@/lib/route.ts";
import { useDocumentTitle } from "@/lib/useDocumentTitle.ts";
import { useRequest } from "@/lib/useRequest.ts";
import { NotRecorded } from "@/performance/ReportSection.tsx";
import { ListPage } from "@/shared/ListPage.tsx";
import { RequestNotice } from "@/shared/Notices.tsx";

/** One job of the engine: how it goes, where its time goes, and what it costs. */
export function EngineJobPage({ jobId }: { jobId: string }) {
  const title = `Job ${jobId.slice(0, 8)}`;
  useDocumentTitle(title);
  const [isChanging, setIsChanging] = useState(false);
  const {
    body: job,
    problem,
    reload,
  } = useRequest(jobId, () => getEngineJob({ path: { job_id: jobId } }), {
    isLive: isChanging,
  });
  useEffect(
    () =>
      setIsChanging(!!job?.attempts.some(({ status }) => isUnfinished(status))),
    [job],
  );
  return (
    <ListPage
      section="queue"
      title={title}
      parents={[{ label: "Queue", href: QUEUE_HREF }]}
      aside={job && <JobSubject job={job} />}
      isWide
    >
      <RequestNotice
        subject="job"
        isLoaded={!!job}
        problem={problem}
        onRetry={reload}
      />
      {job && <JobReport job={job} onChange={reload} />}
    </ListPage>
  );
}

function JobSubject({ job }: { job: EngineJobReport }) {
  const { attempts, window } = job;
  const tasks = [...new Set(attempts.map(({ task }) => task))].sort();
  return (
    <>
      {window?.is_running ? (
        <Badge className="bg-focus/12 text-focus">
          <span className="size-2 animate-pulse rounded-full bg-focus motion-reduce:animate-none" />
          Running
        </Badge>
      ) : (
        <Badge className="bg-muted text-muted-foreground">
          {attempts.some(({ status }) => status === "queued")
            ? "Waiting"
            : "Finished"}
        </Badge>
      )}
      <span className="min-w-0 text-sm text-muted-foreground">
        {tasks.join(", ")}
      </span>
    </>
  );
}

type JobReportProps = { job: EngineJobReport; onChange: () => void };

function JobReport({ job, onChange }: JobReportProps) {
  const { window, pods, machines, warnings, problems } = job;
  const lastSecond = Math.max(window?.seconds ?? 0, 1);
  return (
    <>
      <JobHeadline job={job} />
      <JobSection
        title="Worlds over time"
        summary={
          window
            ? `At most ${job.most_running} ran at once.`
            : "Nothing has started yet."
        }
        legend={
          <ColorLegend
            colors={{ Running: "bg-series", Waiting: "bg-stage-queue" }}
          />
        }
      >
        {window && (
          <LazyWorldsChart worlds={job.worlds} lastSecond={lastSecond} />
        )}
      </JobSection>
      {window && (
        <JobSection
          title="Every attempt"
          summary="One row each, in the order they started. Open a row to read the attempt."
          legend={<ColorLegend colors={STAGE_COLORS} />}
          isHeaderSticky
        >
          <AttemptWaterfall
            waterfall={job.waterfall}
            attempts={job.attempts}
            lastSecond={lastSecond}
          />
        </JobSection>
      )}
      <JobSection
        title="Pods"
        summary={describePods(job)}
        legend={pods && <ColorLegend colors={POD_PHASE_COLORS} />}
      >
        {pods && <PodTables pods={pods} />}
        {job.network ? (
          <NetworkTables network={job.network} />
        ) : (
          pods && <NotRecorded>Network: not measured.</NotRecorded>
        )}
      </JobSection>
      <JobSection title="Machines" summary={describeMachines(job)}>
        {machines && (
          <MachineUsage
            report={machines}
            machinePods={pods?.machines ?? []}
            lastSecond={lastSecond}
          />
        )}
      </JobSection>
      <JobSection
        title="Where the time went"
        summary={describeWork(job)}
        legend={
          job.stages.length > 0 && (
            <ColorLegend
              colors={Object.fromEntries(
                job.stages.map(({ stage }) => [stage, STAGE_COLORS[stage]]),
              )}
            />
          )
        }
      >
        {job.stages.length > 0 && <StageShares stages={job.stages} />}
        {job.steps.length > 0 && <StepSummaryTable steps={job.steps} />}
      </JobSection>
      <JobSection title="Problems" summary={describeProblems(job)}>
        {!!warnings?.length && <WarningTable warnings={warnings} />}
        {problems.length > 0 && (
          <AttemptProblemTable problems={problems} attempts={job.attempts} />
        )}
      </JobSection>
      <section className="space-y-2">
        <h2 className="text-base font-semibold">Attempts</h2>
        <AttemptTable attempts={job.attempts} onChange={onChange} />
      </section>
    </>
  );
}

function describePods({ pods, machines }: EngineJobReport): string {
  if (!pods) return "No attempt has saved its pods. Only a cluster has them.";
  const total = pods.services.reduce((sum, service) => sum + service.pods, 0);
  const most = machines?.most_pods_running;
  return `How long ${total} pods took to become ready.${
    most == null ? "" : ` At most ${most} ran at once in the cluster.`
  }`;
}

function describeMachines({ machines }: EngineJobReport): string {
  if (!machines)
    return "Not measured: the monitor saved no samples of this job.";
  return (
    describeLongestWait(machines) ?? "How busy they were over the job’s time."
  );
}

function describeWork({ stages, working_share }: EngineJobReport): string {
  if (stages.length === 0) return "No attempt has finished yet.";
  const share =
    working_share === null
      ? ""
      : ` The agent was working for ${formatShare(working_share)} of it.`;
  return `The time of all finished attempts together, without the queue.${share}`;
}

function describeProblems({ warnings, problems }: EngineJobReport): string {
  const attempts =
    problems.length === 0
      ? "No attempt broke."
      : `Broke or run again: ${countOf(problems.length, "attempt")}. A broken one is not counted as failed.`;
  if (warnings === null)
    return `${attempts} Kubernetes warnings were not recorded.`;
  return warnings.length === 0
    ? `${attempts} Kubernetes gave no warnings.`
    : attempts;
}
