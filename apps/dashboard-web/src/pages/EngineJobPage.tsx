import { useEffect, useState } from "react";

import { getEngineJob } from "@/client/sdk.gen.ts";
import type { EngineJobReport } from "@/client/types.gen.ts";
import { AttemptTable } from "@/engine/AttemptTable.tsx";
import { isUnfinished } from "@/engine/attemptStatus.ts";
import { StepSummaryTable } from "@/engine/StepSummaryTable.tsx";
import { formatShare } from "@/lib/format.ts";
import { QUEUE_HREF } from "@/lib/route.ts";
import { useDocumentTitle } from "@/lib/useDocumentTitle.ts";
import { useRequest } from "@/lib/useRequest.ts";
import { FactList } from "@/performance/FactList.tsx";
import { ListPage } from "@/shared/ListPage.tsx";
import { EmptyState, RequestNotice } from "@/shared/Notices.tsx";

/** One job of the engine: how fast it went, and where its time went. */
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
    >
      <RequestNotice
        subject="job"
        isLoaded={!!job}
        problem={problem}
        onRetry={reload}
      />
      {job && (
        <>
          <section className="space-y-2">
            <h2 className="text-base font-semibold">Speed</h2>
            <JobFacts job={job} />
          </section>
          <section className="space-y-2">
            <h2 className="text-base font-semibold">Where the time went</h2>
            {job.steps.length === 0 ? (
              <EmptyState>No finished attempt has saved its steps.</EmptyState>
            ) : (
              <StepSummaryTable steps={job.steps} />
            )}
            <p className="text-xs text-muted-foreground">
              Finished attempts only, without steps that failed. Nine of ten
              attempts were faster than the slowest tenth. With fewer than 10
              attempts, it shows the slowest one.
            </p>
          </section>
          <section className="space-y-2">
            <h2 className="text-base font-semibold">Attempts</h2>
            <AttemptTable attempts={job.attempts} onChange={reload} />
          </section>
        </>
      )}
    </ListPage>
  );
}

function JobFacts({ job }: { job: EngineJobReport }) {
  return (
    <FactList
      facts={[
        {
          name: "Agent was working",
          value:
            job.working_share === null
              ? "not recorded"
              : `${formatShare(job.working_share)} of the time, from leaving the queue to the end`,
        },
        {
          name: "Graded per hour",
          value:
            job.graded_per_hour === null
              ? "–"
              : `${Math.round(job.graded_per_hour)} (${job.graded} graded)`,
        },
        { name: "Most at once", value: job.most_running },
        {
          name: "Broken worlds",
          value: `${job.broken_worlds}, not counted as failures`,
        },
      ]}
    />
  );
}
