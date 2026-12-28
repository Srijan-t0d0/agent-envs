import { LongText } from "./LongText.tsx";

/** What the agent said. The most readable text on the page, on purpose. */
export function AgentMessage({ text }: { text: string }) {
  return <LongText text={text.trim()} className="text-sm" />;
}
