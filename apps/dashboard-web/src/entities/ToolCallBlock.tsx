import { Code, Wrench } from "lucide-react";

import type { ToolCall } from "@/client/types.gen.ts";
import { formatDuration } from "@/lib/format.ts";
import { Disclosure } from "@/shared/Disclosure.tsx";
import { SectionLabel } from "@/shared/Labels.tsx";

import { CodeBlock } from "./CodeBlock.tsx";
import { isContainer, isEmptyValue, previewJson } from "./json.ts";
import { JsonView } from "./JsonView.tsx";

type ToolCallBlockProps = {
  toolCall: ToolCall;
  isOpenAtFirst?: boolean;
};

/**
 * A tool call in three depths: its name and arguments on one line, then the full
 * arguments and result, then the raw JSON as it was recorded.
 */
export function ToolCallBlock({ toolCall, isOpenAtFirst }: ToolCallBlockProps) {
  const { tool_name: toolName, arguments: toolArguments, result } = toolCall;
  const { code, otherArguments } = splitOffCode(toolArguments);
  return (
    <Disclosure
      title={<span className="font-mono">{toolName}</span>}
      Icon={code === null ? Wrench : Code}
      summary={
        <span className="font-mono">{previewJson(code ?? toolArguments)}</span>
      }
      aside={
        toolCall.seconds === null ? undefined : (
          <span className="tabular-nums">
            {formatDuration(toolCall.seconds)}
          </span>
        )
      }
      isOpenAtFirst={isOpenAtFirst}
    >
      <div className="space-y-4">
        {code !== null && (
          <div className="space-y-2">
            <SectionLabel>Code</SectionLabel>
            <CodeBlock code={code} language="python" />
          </div>
        )}
        {!isEmptyValue(otherArguments) && (
          <div className="space-y-2">
            <SectionLabel>Arguments</SectionLabel>
            <JsonView value={otherArguments} />
          </div>
        )}
        <div className="space-y-2">
          <SectionLabel>Result</SectionLabel>
          {toolCall.has_result ? (
            <JsonView value={result} />
          ) : (
            <p className="text-xs">No result was saved.</p>
          )}
        </div>
        <Disclosure look="plain" title="Raw JSON">
          <CodeBlock
            code={JSON.stringify(
              { name: toolName, arguments: toolArguments, result },
              null,
              2,
            )}
            language="json"
          />
        </Disclosure>
      </div>
    </Disclosure>
  );
}

/** Our browser agents send Python in an argument called "code". */
function splitOffCode(toolArguments: unknown): {
  code: string | null;
  otherArguments: unknown;
} {
  if (isContainer(toolArguments) && !Array.isArray(toolArguments)) {
    const { code, ...otherArguments } = toolArguments;
    if (typeof code === "string") return { code, otherArguments };
  }
  return { code: null, otherArguments: toolArguments };
}
