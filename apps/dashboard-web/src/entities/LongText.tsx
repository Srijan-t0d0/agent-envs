import { useState } from "react";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

const MAX_LINES = 8;
const MAX_CHARACTERS = 600;

/** Text with its line breaks, cut short until the reader asks for the rest. */
export function LongText({
  text,
  className,
}: {
  text: string;
  className?: string;
}) {
  const [isExpanded, setIsExpanded] = useState(false);
  const lines = text.split("\n");
  const isLong = lines.length > MAX_LINES || text.length > MAX_CHARACTERS;
  const shownText =
    isLong && !isExpanded
      ? `${lines.slice(0, MAX_LINES).join("\n").slice(0, MAX_CHARACTERS).trimEnd()}…`
      : text;
  return (
    <>
      <span className={cn("block break-words whitespace-pre-wrap", className)}>
        {shownText}
      </span>
      {isLong && (
        <Button
          size="xs"
          variant="outline"
          className="mt-1 font-sans"
          aria-expanded={isExpanded}
          onClick={() => setIsExpanded(!isExpanded)}
        >
          {isExpanded ? "Show less" : "Show all"}
        </Button>
      )}
    </>
  );
}
