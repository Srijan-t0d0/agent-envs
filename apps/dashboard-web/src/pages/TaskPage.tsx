import { getTask } from "@/client/sdk.gen.ts";
import {
  HOME_HREF,
  type RolloutFilter,
  environmentHref,
  taskHref,
} from "@/lib/route.ts";
import { useDocumentTitle } from "@/lib/useDocumentTitle.ts";
import { useRequest } from "@/lib/useRequest.ts";
import { ResultGroupTable } from "@/rollouts/ResultGroupTable.tsx";
import { RolloutSection } from "@/rollouts/RolloutSection.tsx";
import { RolloutTable } from "@/rollouts/RolloutTable.tsx";
import { Disclosure } from "@/shared/Disclosure.tsx";
import { ListPage } from "@/shared/ListPage.tsx";
import { EmptyState, RequestNotice } from "@/shared/Notices.tsx";
import { CheckCount } from "@/shared/StatusBadges.tsx";

type TaskPageProps = {
  environment: string;
  taskName: string;
  filter: RolloutFilter;
};

/** One task: how each model did, then every rollout, then the scripted checks. */
export function TaskPage({ environment, taskName, filter }: TaskPageProps) {
  const {
    body: task,
    problem,
    reload,
  } = useRequest(
    `${environment}/${taskName}`,
    () => getTask({ path: { environment, task_name: taskName } }),
    { isLive: true }, // a rollout may start or finish while the page is open
  );
  useDocumentTitle(`${environment}/${taskName}`);
  return (
    <ListPage
      section="environments"
      title={taskName}
      parents={[
        { label: "Environments", href: HOME_HREF },
        { label: environment, href: environmentHref(environment) },
      ]}
    >
      <RequestNotice
        subject="task"
        isLoaded={!!task}
        problem={problem}
        onRetry={reload}
      />
      {task && (
        <>
          {task.groups.length > 1 && (
            <section className="space-y-2">
              <h2 className="text-base font-semibold">By agent and model</h2>
              <ResultGroupTable groups={task.groups} />
            </section>
          )}
          {task.rollouts.length > 0 ? (
            <RolloutSection
              rollouts={task.rollouts}
              filter={filter}
              buildFilterHref={(newFilter) =>
                taskHref(environment, taskName, newFilter)
              }
            />
          ) : (
            <EmptyState>No model has tried this task yet.</EmptyState>
          )}
          {task.check_rollouts.length > 0 && (
            <Disclosure
              title="Scripted checks"
              summary="No model takes part. They test that good work passes and bad work fails."
              aside={<CheckCount checks={task.checks} />}
              isOpenAtFirst={task.rollouts.length === 0}
            >
              <RolloutTable rollouts={task.check_rollouts} filter="all" />
            </Disclosure>
          )}
        </>
      )}
    </ListPage>
  );
}
