import type { TrialFile } from "@/client/types.gen.ts";
import type { BuildFileUrl } from "@/lib/fileUrl.ts";

type RolloutFileListProps = {
  files: TrialFile[];
  buildFileUrl: BuildFileUrl;
};

export function RolloutFileList({ files, buildFileUrl }: RolloutFileListProps) {
  return (
    <ul className="space-y-1 font-mono text-xs">
      {files.map((file) => (
        <li key={`${file.folder}/${file.path}`}>
          <a
            className="hover:underline"
            href={buildFileUrl(file)}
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
