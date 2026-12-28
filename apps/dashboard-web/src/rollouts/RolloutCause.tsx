import { getDiagnosis } from "@/client/sdk.gen.ts";
import { Skeleton } from "@/components/ui/skeleton";
import { useRequest } from "@/lib/useRequest.ts";
import { SuspectBadge } from "@/shared/SuspectBadge.tsx";

/** One line on why a trial went wrong. The full evidence is on the trial's page. */
export function RolloutCause({
  jobId,
  trialName,
}: {
  jobId: string;
  trialName: string;
}) {
  const { body: diagnosis, problem } = useRequest(
    `${jobId}/${trialName}/diagnosis`,
    () => getDiagnosis({ path: { job_id: jobId, trial_name: trialName } }),
  );
  if (problem) return <span className="text-muted-foreground">–</span>;
  if (!diagnosis) return <Skeleton className="h-4 w-48" />;
  return (
    <span className="flex items-center gap-2">
      <SuspectBadge suspect={diagnosis.suspect} />
      {diagnosis.headline}
    </span>
  );
}
