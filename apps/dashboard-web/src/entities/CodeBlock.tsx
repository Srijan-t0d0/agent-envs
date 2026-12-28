import type { RootContent } from "hast";
import json from "highlight.js/lib/languages/json";
import python from "highlight.js/lib/languages/python";
import { createLowlight } from "lowlight";
import { type ReactNode, useMemo, useState } from "react";

import { Button } from "@/components/ui/button";

const highlighter = createLowlight({ json, python });
const MAX_LINES = 16;

type CodeBlockProps = { code: string; language: "json" | "python" };

/**
 * Highlighted code. The highlighter returns a tree and not HTML, so code written by
 * a model can never become part of the page.
 */
export function CodeBlock({ code, language }: CodeBlockProps) {
  const [isExpanded, setIsExpanded] = useState(false);
  const lines = code.trimEnd().split("\n");
  const isLong = lines.length > MAX_LINES;
  const shownCode = (isExpanded ? lines : lines.slice(0, MAX_LINES)).join("\n");
  const highlighted = useMemo(
    () => highlighter.highlight(language, shownCode).children,
    [language, shownCode],
  );
  return (
    <div className="space-y-2 rounded-md bg-code p-3">
      <pre className="overflow-x-auto font-mono text-xs leading-5">
        <code>{highlighted.map(renderNode)}</code>
      </pre>
      {isLong && (
        <Button
          size="xs"
          variant="outline"
          aria-expanded={isExpanded}
          onClick={() => setIsExpanded(!isExpanded)}
        >
          {isExpanded ? "Show less" : `Show all ${lines.length} lines`}
        </Button>
      )}
    </div>
  );
}

function renderNode(node: RootContent, position: number): ReactNode {
  if (node.type === "text") return node.value;
  if (node.type !== "element") return null;
  const classNames = node.properties.className;
  return (
    <span
      key={position}
      className={Array.isArray(classNames) ? classNames.join(" ") : undefined}
    >
      {node.children.map(renderNode)}
    </span>
  );
}
