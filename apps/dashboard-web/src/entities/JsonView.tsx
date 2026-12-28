import { ChevronRight } from "lucide-react";
import { useState } from "react";

import { cn } from "@/lib/utils";

import {
  type JsonContainer,
  isContainer,
  isEmptyValue,
  listEntries,
  previewJson,
} from "./json.ts";
import { LongText } from "./LongText.tsx";

/** A container this short is easier to read open than as a preview. */
const SHORT_JSON_LENGTH = 100;

/** JSON as a tree. The first level is open; larger values inside open on a click. */
export function JsonView({ value }: { value: unknown }) {
  if (!isContainer(value)) return <JsonScalar value={value} />;
  const entries = listEntries(value);
  const filled = entries.filter(([, item]) => !isEmptyValue(item));
  const empty = entries.filter(([, item]) => isEmptyValue(item));
  if (entries.length === 0) return <JsonScalar value={value} />;
  return (
    <div className="space-y-1 font-mono text-xs">
      <JsonEntries entries={filled} />
      {empty.length > 0 && (
        <p className="break-words text-muted-foreground">
          Empty: {empty.map(([name]) => name).join(", ")}
        </p>
      )}
    </div>
  );
}

function JsonEntries({ entries }: { entries: [string, unknown][] }) {
  return (
    <ul className="space-y-1">
      {entries.map(([name, value]) => (
        <li key={name}>
          {isContainer(value) && listEntries(value).length > 0 ? (
            <JsonBranch name={name} value={value} />
          ) : (
            <div className="flex gap-2 pl-4">
              <JsonName name={name} />
              <div className="min-w-0 flex-1">
                <JsonScalar value={value} />
              </div>
            </div>
          )}
        </li>
      ))}
    </ul>
  );
}

function JsonBranch({ name, value }: { name: string; value: JsonContainer }) {
  const [isOpen, setIsOpen] = useState(
    () => JSON.stringify(value).length <= SHORT_JSON_LENGTH,
  );
  return (
    <>
      <button
        type="button"
        aria-expanded={isOpen}
        onClick={() => setIsOpen(!isOpen)}
        className="flex w-full min-w-0 items-center gap-1 rounded-sm text-left outline-none hover:bg-muted focus-visible:ring-2 focus-visible:ring-focus"
      >
        <ChevronRight
          className={cn(
            "size-3 shrink-0 text-muted-foreground",
            isOpen && "rotate-90",
          )}
        />
        <JsonName name={name} />
        <span className="ml-1 truncate text-muted-foreground">
          {isOpen ? describeSize(value) : previewJson(value)}
        </span>
      </button>
      {isOpen && (
        <div className="mt-1 ml-1 border-l pl-2">
          <JsonEntries entries={listEntries(value)} />
        </div>
      )}
    </>
  );
}

function JsonName({ name }: { name: string }) {
  return <span className="shrink-0 text-syntax-name">{name}</span>;
}

function JsonScalar({ value }: { value: unknown }) {
  if (typeof value === "string")
    return (
      <LongText text={value || "(empty)"} className="text-syntax-string" />
    );
  if (typeof value === "number")
    return <span className="text-syntax-number">{value}</span>;
  return (
    <span className="text-syntax-keyword">{JSON.stringify(value) ?? "–"}</span>
  );
}

function describeSize(value: JsonContainer): string {
  const count = listEntries(value).length;
  const noun = Array.isArray(value) ? "item" : "field";
  return `${count} ${noun}${count === 1 ? "" : "s"}`;
}
