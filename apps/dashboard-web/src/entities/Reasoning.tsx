import { Brain } from "lucide-react";

import { Disclosure } from "@/shared/Disclosure.tsx";

import { previewJson } from "./json.ts";
import { LongText } from "./LongText.tsx";

/** The model's own notes, folded: they are long, and what it did matters more. */
export function Reasoning({ text }: { text: string }) {
  return (
    <Disclosure title="Reasoning" Icon={Brain} summary={previewJson(text)}>
      <LongText text={text.trim()} className="text-sm" />
    </Disclosure>
  );
}
