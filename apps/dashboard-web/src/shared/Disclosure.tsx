import { ChevronRight, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";

import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from "@/components/ui/collapsible";
import { cn } from "@/lib/utils";

type DisclosureProps = {
  title: ReactNode;
  Icon?: LucideIcon;
  /** One line that says enough to decide whether to open it. */
  summary?: ReactNode;
  /** Shown at the right edge, such as a size or a status. */
  aside?: ReactNode;
  /** "card" stands on its own; "plain" sits inside something else. */
  look?: "card" | "plain";
  isOpenAtFirst?: boolean;
  className?: string;
  children: ReactNode;
};

/** The one way this page folds detail away: a line that opens in place. */
export function Disclosure({
  title,
  Icon,
  summary,
  aside,
  look = "card",
  isOpenAtFirst = false,
  className,
  children,
}: DisclosureProps) {
  const isCard = look === "card";
  return (
    <Collapsible
      defaultOpen={isOpenAtFirst}
      className={cn(isCard && "rounded-lg border bg-card", className)}
    >
      <CollapsibleTrigger
        className={cn(
          "group flex w-full min-w-0 items-center gap-2 rounded-lg text-left text-xs outline-none hover:bg-muted/60 focus-visible:ring-2 focus-visible:ring-focus focus-visible:ring-inset",
          isCard ? "px-3 py-2" : "py-1",
        )}
      >
        <ChevronRight className="size-3 shrink-0 text-muted-foreground group-data-[state=open]:rotate-90" />
        {Icon && <Icon className="size-4 shrink-0 text-muted-foreground" />}
        <span className="shrink-0 font-medium">{title}</span>
        <span className="min-w-0 flex-1 truncate text-muted-foreground group-data-[state=open]:invisible">
          {summary}
        </span>
        {aside && (
          <span className="shrink-0 text-muted-foreground">{aside}</span>
        )}
      </CollapsibleTrigger>
      <CollapsibleContent className={isCard ? "border-t p-3" : "pt-1 pl-4"}>
        {children}
      </CollapsibleContent>
    </Collapsible>
  );
}
