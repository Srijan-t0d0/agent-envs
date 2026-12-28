import type { ReactNode } from "react";

/** Names a part of a panel. Quiet on purpose: what it names should stand out. */
export function SectionLabel({ children }: { children: ReactNode }) {
  return (
    <h3 className="text-xs font-medium text-muted-foreground">{children}</h3>
  );
}

/** Secondary words beside something more important. */
export function Muted({ children }: { children: ReactNode }) {
  return <span className="text-xs text-muted-foreground">{children}</span>;
}
