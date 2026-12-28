import { getJobChoices } from "@/client/sdk.gen.ts";
import { JobForm } from "@/engine/JobForm.tsx";
import { QUEUE_HREF } from "@/lib/route.ts";
import { useDocumentTitle } from "@/lib/useDocumentTitle.ts";
import { useRequest } from "@/lib/useRequest.ts";
import { ListPage } from "@/shared/ListPage.tsx";
import { RequestNotice } from "@/shared/Notices.tsx";

export function SubmitJobPage() {
  useDocumentTitle("Submit a job");
  const {
    body: choices,
    problem,
    reload,
  } = useRequest("job-choices", () => getJobChoices());
  return (
    <ListPage
      section="queue"
      title="Submit a job"
      parents={[{ label: "Queue", href: QUEUE_HREF }]}
    >
      <RequestNotice
        subject="tasks"
        isLoaded={!!choices}
        problem={problem}
        onRetry={reload}
      />
      {choices && (
        <JobForm
          tasks={choices.tasks}
          onQueued={() => {
            window.location.hash = QUEUE_HREF;
          }}
        />
      )}
    </ListPage>
  );
}
