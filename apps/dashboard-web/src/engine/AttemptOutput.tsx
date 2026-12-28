import { Bot, type LucideIcon, Terminal } from "lucide-react";

import type { AttemptDetail } from "@/client/types.gen.ts";
import { previewJson } from "@/entities/json.ts";
import { Disclosure } from "@/shared/Disclosure.tsx";
import { EmptyState } from "@/shared/Notices.tsx";

/** What the agent's program and the grader printed. */
export function AttemptOutput({ attempt }: { attempt: AttemptDetail }) {
  const { agent_output: agentOutput, grader_output: graderOutput } = attempt;
  if (!agentOutput && !graderOutput)
    return <EmptyState>Nothing was printed.</EmptyState>;
  return (
    <div className="space-y-3">
      {graderOutput && (
        <PrintedText title="Grader" Icon={Terminal} text={graderOutput} />
      )}
      {agentOutput && (
        <PrintedText title="Agent" Icon={Bot} text={agentOutput} />
      )}
    </div>
  );
}

type PrintedTextProps = { title: string; Icon: LucideIcon; text: string };

function PrintedText({ title, Icon, text }: PrintedTextProps) {
  return (
    <Disclosure
      title={title}
      Icon={Icon}
      summary={previewJson(text)}
      isOpenAtFirst
    >
      <pre className="font-mono text-xs break-words whitespace-pre-wrap">
        {text}
      </pre>
    </Disclosure>
  );
}
