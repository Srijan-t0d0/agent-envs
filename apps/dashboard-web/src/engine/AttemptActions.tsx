import { cancelAttempt, retryAttempt } from "@/client/sdk.gen.ts";
import type { AttemptReference, AttemptSummary } from "@/client/types.gen.ts";
import { Button } from "@/components/ui/button";
import { useSend } from "@/lib/useSend.ts";

import { isUnfinished } from "./attemptStatus.ts";

type AttemptActionsProps = {
  attempt: AttemptSummary;
  onCancelled: () => void;
  onRetried: (newAttemptId: string) => void;
};

/** Cancel what has not ended, or run again what has. */
export function AttemptActions({
  attempt,
  onCancelled,
  onRetried,
}: AttemptActionsProps) {
  const { isSending, problem, send } = useSend<AttemptReference>();
  // The engine refuses a retry while something of the attempt may still run.
  if (attempt.status === "needs_attention") return null;
  const canCancel = isUnfinished(attempt.status);
  const body = { attempt_id: attempt.id };
  const cancel = async () => {
    if (await send(() => cancelAttempt({ body }))) onCancelled();
  };
  const retry = async () => {
    const newAttempt = await send(() => retryAttempt({ body }));
    if (newAttempt) onRetried(newAttempt.attempt_id);
  };
  return (
    <span className="inline-flex items-center gap-2">
      <Button
        size="xs"
        variant="outline"
        aria-label={`${canCancel ? "Cancel" : "Retry"} ${attempt.task} ${attempt.id.slice(0, 8)}`}
        disabled={isSending || (canCancel && attempt.is_cancel_requested)}
        onClick={canCancel ? cancel : retry}
      >
        {canCancel ? "Cancel" : "Retry"}
      </Button>
      {problem && (
        <span role="alert" className="text-xs whitespace-normal text-bad">
          {problem}
        </span>
      )}
    </span>
  );
}
