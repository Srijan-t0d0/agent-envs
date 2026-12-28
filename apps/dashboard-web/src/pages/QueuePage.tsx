import { useEffect, useState } from "react";

import { getQueue } from "@/client/sdk.gen.ts";
import { AttemptTable } from "@/engine/AttemptTable.tsx";
import { isUnfinished } from "@/engine/attemptStatus.ts";
import { QueueNotices } from "@/engine/QueueNotices.tsx";
import { type ChosenStatus, StatusFilter } from "@/engine/StatusFilter.tsx";
import { useDocumentTitle } from "@/lib/useDocumentTitle.ts";
import { useRequest } from "@/lib/useRequest.ts";
import { ListPage } from "@/shared/ListPage.tsx";
import { EmptyState, RequestNotice } from "@/shared/Notices.tsx";

export function QueuePage() {
  useDocumentTitle("Queue");
  const [chosenStatus, setChosenStatus] = useState<ChosenStatus>("all");
  const [isChanging, setIsChanging] = useState(false);
  const {
    body: queue,
    problem,
    reload,
  } = useRequest("queue", () => getQueue(), { isLive: isChanging });
  useEffect(
    () =>
      setIsChanging(
        !!queue?.attempts.some(({ status }) => isUnfinished(status)),
      ),
    [queue],
  );
  const shownAttempts = queue?.attempts.filter(
    ({ status }) => chosenStatus === "all" || status === chosenStatus,
  );
  return (
    <ListPage section="queue" title="Queue">
      <RequestNotice
        subject="queue"
        isLoaded={!!queue}
        problem={problem}
        onRetry={reload}
      />
      {queue && <QueueNotices {...queue} />}
      {queue && shownAttempts && (
        <section className="space-y-2">
          <StatusFilter
            attempts={queue.attempts}
            chosenStatus={chosenStatus}
            onChooseStatus={setChosenStatus}
          />
          {shownAttempts.length === 0 ? (
            <EmptyState>
              {queue.attempts.length === 0
                ? "Nothing has been queued yet."
                : "No attempt has this status."}
            </EmptyState>
          ) : (
            <AttemptTable attempts={shownAttempts} onChange={reload} />
          )}
          <p className="text-xs text-muted-foreground">
            Only “Failed” is the agent’s own failure. A world that broke, or a
            run that was interrupted, says nothing about the agent.
          </p>
        </section>
      )}
    </ListPage>
  );
}
