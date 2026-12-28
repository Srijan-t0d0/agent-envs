import { useState } from "react";

import { listJobs } from "@/client/sdk.gen.ts";
import type { JobSummary } from "@/client/types.gen.ts";
import { Input } from "@/components/ui/input";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { formatTime, formatTotalCost } from "@/lib/format.ts";
import { jobHref } from "@/lib/route.ts";
import { useDocumentTitle } from "@/lib/useDocumentTitle.ts";
import { useRequest } from "@/lib/useRequest.ts";
import { ListPage } from "@/shared/ListPage.tsx";
import { EmptyState, RequestNotice } from "@/shared/Notices.tsx";
import { JobStateBadge, PassCount } from "@/shared/StatusBadges.tsx";

export function JobListPage() {
  const { body: jobs, problem, reload } = useRequest("jobs", () => listJobs());
  useDocumentTitle("Jobs");
  const [searchText, setSearchText] = useState("");
  const matchingJobs = (jobs ?? []).filter((job) =>
    [job.parent_folder, job.name, ...job.tasks, ...job.models]
      .join(" ")
      .toLowerCase()
      .includes(searchText.toLowerCase()),
  );
  return (
    <ListPage
      section="jobs"
      title="Jobs"
      aside={
        <Input
          className="ml-auto w-64"
          type="search"
          placeholder="Filter by name, task or model"
          aria-label="Filter jobs"
          value={searchText}
          onChange={(event) => setSearchText(event.target.value)}
        />
      }
    >
      <RequestNotice
        subject="jobs"
        isLoaded={!!jobs}
        problem={problem}
        onRetry={reload}
      />
      {jobs && matchingJobs.length === 0 && (
        <EmptyState>
          {jobs.length === 0
            ? "The folders given to the dashboard hold no jobs."
            : "No job matches this filter."}
        </EmptyState>
      )}
      {groupByFolder(matchingJobs).map(([folder, folderJobs]) => (
        <section key={folder}>
          <h2
            className="mb-2 truncate font-mono text-xs text-muted-foreground"
            title={folder}
          >
            {folder.split("/").slice(-3).join("/")}
          </h2>
          <JobTable jobs={folderJobs} />
        </section>
      ))}
    </ListPage>
  );
}

/** Folders come in the order of their newest job, since jobs come newest first. */
function groupByFolder(jobs: JobSummary[]): [string, JobSummary[]][] {
  const jobsByFolder = new Map<string, JobSummary[]>();
  for (const job of jobs) {
    const folderJobs = jobsByFolder.get(job.parent_folder);
    if (folderJobs) folderJobs.push(job);
    else jobsByFolder.set(job.parent_folder, [job]);
  }
  return [...jobsByFolder];
}

function JobTable({ jobs }: { jobs: JobSummary[] }) {
  return (
    <div className="overflow-hidden rounded-lg border">
      <Table className="table-fixed">
        <TableHeader>
          <TableRow>
            <TableHead className="w-[36%]">Job</TableHead>
            <TableHead className="w-[11%]">State</TableHead>
            <TableHead className="w-[18%]">Passed</TableHead>
            <TableHead className="w-[17%]">Cost</TableHead>
            <TableHead className="w-[18%]">Started</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {jobs.map((job) => (
            <TableRow key={job.id}>
              <TableCell className="truncate">
                <a
                  className="font-medium hover:underline"
                  href={jobHref(job.id)}
                >
                  {job.name}
                </a>
                <JobContents job={job} />
              </TableCell>
              <TableCell>
                {job.state !== "finished" && (
                  <JobStateBadge state={job.state} />
                )}
              </TableCell>
              <TableCell>
                <PassCount counts={job.counts} />
              </TableCell>
              <TableCell className="text-muted-foreground tabular-nums">
                {job.cost.total_usd === null
                  ? "–"
                  : formatTotalCost(job.cost, job.counts.trials)}
              </TableCell>
              <TableCell className="text-muted-foreground">
                {formatTime(job.started_at)}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}

/** Job names are often just times, so say which tasks ran and with what. */
function JobContents({ job }: { job: JobSummary }) {
  const ranWith =
    job.models.length > 0 ? job.models.join(", ") : "scripts only";
  const contents = `${job.tasks.join(", ")} · ${ranWith}`;
  return (
    <div className="truncate text-xs text-muted-foreground" title={contents}>
      {contents}
    </div>
  );
}
