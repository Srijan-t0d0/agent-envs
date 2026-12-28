import { TooltipProvider } from "@/components/ui/tooltip";
import { EngineConnectionProvider } from "@/engine/EngineConnection.tsx";
import { useRoute } from "@/lib/route.ts";
import { AttemptPage } from "@/pages/AttemptPage.tsx";
import { EngineJobPage } from "@/pages/EngineJobPage.tsx";
import { EnvironmentsPage } from "@/pages/EnvironmentsPage.tsx";
import { JobListPage } from "@/pages/JobListPage.tsx";
import { JobPage } from "@/pages/JobPage.tsx";
import { QueuePage } from "@/pages/QueuePage.tsx";
import { RolloutPage } from "@/pages/RolloutPage.tsx";
import { SubmitJobPage } from "@/pages/SubmitJobPage.tsx";
import { TaskPage } from "@/pages/TaskPage.tsx";

export function App() {
  return (
    <TooltipProvider>
      <EngineConnectionProvider>
        <CurrentPage />
      </EngineConnectionProvider>
    </TooltipProvider>
  );
}

function CurrentPage() {
  const route = useRoute();
  switch (route.page) {
    case "environments":
      return <EnvironmentsPage environmentName={route.environment} />;
    case "task":
      return (
        <TaskPage
          environment={route.environment}
          taskName={route.taskName}
          filter={route.filter}
        />
      );
    case "rollout":
      return (
        <RolloutPage
          key={`${route.jobId}/${route.trialName}`}
          jobId={route.jobId}
          trialName={route.trialName}
          requestedStep={route.stepNumber}
          filter={route.filter}
        />
      );
    case "jobs":
      return <JobListPage />;
    case "job":
      return <JobPage jobId={route.jobId} filter={route.filter} />;
    case "queue":
      return <QueuePage />;
    case "submit-job":
      return <SubmitJobPage />;
    case "engine-job":
      return <EngineJobPage jobId={route.jobId} />;
    case "attempt":
      return (
        <AttemptPage
          key={route.attemptId}
          attemptId={route.attemptId}
          requestedStep={route.stepNumber}
        />
      );
  }
}
