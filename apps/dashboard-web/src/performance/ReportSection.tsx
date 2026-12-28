import type { ReactNode } from "react";

type ReportSectionProps = { title: string; children: ReactNode };

export function ReportSection({ title, children }: ReportSectionProps) {
  return (
    <section className="space-y-2">
      <h2 className="text-sm font-semibold">{title}</h2>
      {children}
    </section>
  );
}

/** Says why a part of the report is empty: it is not the same as zero. */
export function NotRecorded({ children }: { children: ReactNode }) {
  return <p className="text-sm text-muted-foreground">{children}</p>;
}
