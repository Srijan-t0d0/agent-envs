import type { TaskSummary } from "@/client/types.gen.ts";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { formatTime } from "@/lib/format.ts";
import { taskHref } from "@/lib/route.ts";
import { PassBar } from "@/shared/PassBar.tsx";
import { CheckCount, PassCount } from "@/shared/StatusBadges.tsx";

export function TaskTable({ tasks }: { tasks: TaskSummary[] }) {
  return (
    <div className="overflow-hidden rounded-lg border">
      <Table className="min-w-200 table-fixed">
        <TableHeader>
          <TableRow>
            <TableHead className="w-[34%]">Task</TableHead>
            <TableHead className="w-[30%]">Rollouts passed</TableHead>
            <TableHead className="w-[18%]">Checks</TableHead>
            <TableHead className="w-[18%]">Last run</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {tasks.map((task) => (
            <TableRow key={task.name}>
              <TableCell className="truncate">
                <a
                  className="font-medium hover:underline"
                  href={taskHref(task.environment, task.name)}
                >
                  {task.name}
                </a>
                <div className="truncate text-xs text-muted-foreground">
                  {task.models.join(", ") || "no model yet"}
                </div>
              </TableCell>
              <TableCell>
                <span className="flex items-center gap-3">
                  <PassBar counts={task.counts} />
                  <PassCount counts={task.counts} />
                </span>
              </TableCell>
              <TableCell>
                <CheckCount checks={task.checks} />
              </TableCell>
              <TableCell className="text-muted-foreground">
                {formatTime(task.last_started_at)}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}
