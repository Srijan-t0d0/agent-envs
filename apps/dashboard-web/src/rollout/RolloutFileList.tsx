import type { TrialDetail } from "@/client/types.gen.ts";
import { trialFileUrl } from "@/lib/trialFileUrl.ts";

export function RolloutFileList({ trial }: { trial: TrialDetail }) {
  return (
    <ul className="space-y-1 font-mono text-xs">
      {trial.files.map((file) => (
        <li key={`${file.folder}/${file.path}`}>
          <a
            className="hover:underline"
            href={trialFileUrl(trial.job_id, trial.name, file)}
            target="_blank"
            rel="noreferrer"
          >
            {file.path}
          </a>
          {file.folder === "attempt" && (
            <span className="text-muted-foreground">
              {" "}
              (from the attempt folder)
            </span>
          )}
        </li>
      ))}
    </ul>
  );
}
