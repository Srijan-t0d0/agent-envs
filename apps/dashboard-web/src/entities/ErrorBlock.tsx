import { CircleX } from "lucide-react";

import { Disclosure } from "@/shared/Disclosure.tsx";

type ErrorBlockProps = { text: string; title?: string };

/** Python names the exception near the end, sometimes with a log after it. */
const EXCEPTION_LINE = /^[\w.]*(Error|Exception)\b/;

/** The one line that says what went wrong; the full text opens below it. */
export function ErrorBlock({ text, title = "Error" }: ErrorBlockProps) {
  const lines = text.trim().split("\n");
  const mainLine =
    lines.findLast((line) => EXCEPTION_LINE.test(line)) ?? lines.at(-1);
  return (
    <div className="space-y-2 rounded-lg border border-bad/30 bg-bad/6 p-3 text-xs">
      <div className="flex gap-2">
        <CircleX className="size-4 shrink-0 text-bad" />
        <div className="min-w-0 space-y-1">
          <p className="font-medium text-bad">{title}</p>
          <p className="font-mono break-words">{mainLine}</p>
        </div>
      </div>
      {lines.length > 1 && (
        <Disclosure look="plain" title={`All ${lines.length} lines`}>
          <pre className="font-mono break-words whitespace-pre-wrap">
            {text.trim()}
          </pre>
        </Disclosure>
      )}
    </div>
  );
}
