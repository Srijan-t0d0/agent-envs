import { getJob } from "@/client/sdk.gen.ts";
import type { JobDetail } from "@/client/types.gen.ts";
import { ResultGroupTable } from "@/rollouts/ResultGroupTable.tsx";
import { RolloutSection } from "@/rollouts/RolloutSection.tsx";
import { formatTime } from "@/lib/format.ts";
import { JOBS_HREF, type RolloutFilter, jobHref } from "@/lib/route.ts";
import { useDocumentTitle } from "@/lib/useDocumentTitle.ts";
import { useJobEvents } from "@/lib/useJobEvents.ts";
import { useRequest } from "@/lib/useRequest.ts";
import { ListPage } from "@/shared/ListPage.tsx";
import { Notice, RequestNotice } from "@/shared/Notices.tsx";
import { JobStateBadge } from "@/shared/StatusBadges.tsx";

type JobPageProps = { jobId: string; filter: RolloutFilter };

export function JobPage({ jobId, filter }: JobPageProps) {
  const {
    body: job,
    problem,
    reload,
  } = useRequest(jobId, () => getJob({ path: { job_id: jobId } }));
  useDocumentTitle(job?.name ?? "Job");
  const isRunning = job?.state === "running";
  const isLive = useJobEvents(jobId, isRunning, reload);
  return (
    <ListPage
      section="jobs"
      title={job?.name ?? "Job"}
      parents={[{ label: "Jobs", href: JOBS_HREF }]}
      aside={
        job && (
          <>
            <JobStateBadge state={job.state} />
            <span className="text-sm text-muted-foreground">
              Started {formatTime(job.started_at)}
              {isRunning && (isLive ? " · updating live" : " · reconnecting…")}
            </span>
          </>
        )
      }
    >
      <RequestNotice
        subject="job"
        isLoaded={!!job}
        problem={problem}
        onRetry={reload}
      />
      {job && (
        <>
          <MissingRolloutsNotice job={job} />
          <section className="space-y-2">
            <h2 className="text-base font-semibold">Results</h2>
            <ResultGroupTable groups={job.groups} />
            <p className="text-xs text-muted-foreground">
              “Passed” counts graded rollouts only. A rollout with no result
              says nothing about the agent.
            </p>
          </section>
          <RolloutSection
            rollouts={job.trials}
            filter={filter}
            buildFilterHref={(newFilter) => jobHref(jobId, newFilter)}
          />
        </>
      )}
    </ListPage>
  );
}

function MissingRolloutsNotice({ job }: { job: JobDetail }) {
  const missingCount = (job.planned_trials ?? 0) - job.counts.trials;
  if (missingCount <= 0) return null;
  return (
    <Notice>
      {job.state === "running"
        ? `${missingCount} of ${job.planned_trials} rollouts have not started yet.`
        : `${missingCount} of ${job.planned_trials} planned rollouts have no folder, so they are not counted below.`}
    </Notice>
  );
}
