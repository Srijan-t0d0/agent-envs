import type { ScheduleClock, Workspace } from "./api";
import { Forwarding } from "./Forwarding";
import { ForwardLinkUnavailable } from "./ForwardLinkUnavailable";
import type { useForwarding } from "./useForwarding";

/** The forward dialog and the "can't open this link" dialog. */
export function ForwardingLayer({
  forwarding,
  workspace,
  clock,
}: {
  forwarding: ReturnType<typeof useForwarding>;
  workspace: Workspace | undefined;
  clock?: ScheduleClock;
}) {
  const { forward, linkError } = forwarding;
  const unknown = forward && forwarding.unknownOutcome(forward);
  return (
    <>
      {forward && workspace && forwarding.isCurrent(forward) ? (
        <Forwarding
          snapshot={forward.snapshot}
          sourceChannel={forward.sourceChannel}
          sourceTs={forward.sourceTs}
          sourceThreadTs={forward.sourceThreadTs}
          sourceKind={forward.sourceKind}
          sourcePrivate={forward.sourcePrivate}
          users={workspace.users}
          channels={workspace.channels}
          currentUserId={workspace.userId}
          unknown={Boolean(unknown)}
          unknownDestination={unknown?.destination}
          initialText={unknown?.text}
          initialBlocks={unknown?.blocks}
          unknownScheduledId={unknown?.schedule?.id}
          clock={clock}
          onSchedule={(destination, text, blocks, when, id) =>
            forwarding.schedule(forward, destination, text, blocks, when, id)
          }
          onClose={() => forwarding.close(forward)}
          onCheck={(id) => forwarding.check(forward, id)}
          onSend={(destination, text, blocks) =>
            forwarding.send(forward, destination, text, blocks)
          }
        />
      ) : null}
      {linkError && forwarding.isCurrent(linkError) ? (
        <ForwardLinkUnavailable
          onClose={forwarding.dismissLinkError}
          onRetry={
            linkError.retry
              ? () => {
                  const { retry, opener } = linkError;
                  if (!retry || !opener) return;
                  forwarding.dismissLinkError();
                  void forwarding.openSource(retry, opener);
                }
              : undefined
          }
          onRestoreFocus={() => {
            if (
              linkError.opener?.isConnected &&
              forwarding.isCurrent(linkError)
            )
              linkError.opener.focus();
          }}
        />
      ) : null}
    </>
  );
}
