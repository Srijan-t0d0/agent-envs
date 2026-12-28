import { TooltipProvider } from "@/components/ui/tooltip";
import { useRoute } from "@/lib/route.ts";
import { EnvironmentsPage } from "@/pages/EnvironmentsPage.tsx";
import { JobListPage } from "@/pages/JobListPage.tsx";
import { JobPage } from "@/pages/JobPage.tsx";
import { RolloutPage } from "@/pages/RolloutPage.tsx";
import { TaskPage } from "@/pages/TaskPage.tsx";

export function App() {
  return (
    <TooltipProvider>
      <CurrentPage />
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
  }
}
