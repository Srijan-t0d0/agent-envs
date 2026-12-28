import { listEnvironments } from "@/client/sdk.gen.ts";
import type { EnvironmentSummary } from "@/client/types.gen.ts";
import { TaskTable } from "@/environments/TaskTable.tsx";
import { HOME_HREF, environmentHref } from "@/lib/route.ts";
import { useDocumentTitle } from "@/lib/useDocumentTitle.ts";
import { useRequest } from "@/lib/useRequest.ts";
import { LiveRollouts } from "@/rollouts/LiveRollouts.tsx";
import { ListPage } from "@/shared/ListPage.tsx";
import { EmptyState, RequestNotice } from "@/shared/Notices.tsx";

type EnvironmentsPageProps = {
  /** Only this environment, or all of them. */
  environmentName: string | null;
};

export function EnvironmentsPage({ environmentName }: EnvironmentsPageProps) {
  const {
    body: environments,
    problem,
    reload,
  } = useRequest("environments", () => listEnvironments(), {
    isLive: true,
  });
  const title = environmentName ?? "Environments";
  useDocumentTitle(title);
  const shownEnvironments = (environments ?? []).filter(
    ({ name }) => environmentName === null || name === environmentName,
  );
  return (
    <ListPage
      section="environments"
      title={title}
      parents={
        environmentName === null
          ? undefined
          : [{ label: "Environments", href: HOME_HREF }]
      }
    >
      <RequestNotice
        subject="environments"
        isLoaded={!!environments}
        problem={problem}
        onRetry={reload}
      />
      {environments && shownEnvironments.length === 0 && (
        <EmptyState>
          {environmentName === null
            ? "The folders given to the dashboard hold no rollouts."
            : "This environment has no rollouts."}
        </EmptyState>
      )}
      {environmentName === null && <LiveRollouts />}
      {shownEnvironments.map((environment) => (
        <EnvironmentSection
          key={environment.name}
          environment={environment}
          isTitled={environmentName === null}
        />
      ))}
    </ListPage>
  );
}

function EnvironmentSection({
  environment,
  isTitled,
}: {
  environment: EnvironmentSummary;
  isTitled: boolean;
}) {
  return (
    <section className="space-y-2">
      {isTitled && (
        <h2 className="text-base font-semibold">
          <a
            className="hover:underline"
            href={environmentHref(environment.name)}
          >
            {environment.name}
          </a>
        </h2>
      )}
      <TaskTable tasks={environment.tasks} />
    </section>
  );
}
