import type { ReactNode } from "react";

type JobSectionProps = {
  title: string;
  /** One line that says what to look for. */
  summary?: ReactNode;
  legend?: ReactNode;
  /** For contents taller than the screen, which cannot be read without the legend. */
  isHeaderSticky?: boolean;
  children: ReactNode;
};

/** One part of the job page's story, in a card. */
export function JobSection({
  title,
  summary,
  legend,
  isHeaderSticky = false,
  children,
}: JobSectionProps) {
  return (
    <section className="space-y-4 rounded-xl border p-4">
      <header
        className={`flex flex-wrap items-end justify-between gap-x-6 gap-y-2 ${isHeaderSticky ? "sticky top-0 z-10 bg-background py-2" : ""}`}
      >
        <div className="space-y-1">
          <h2 className="text-base font-semibold">{title}</h2>
          {summary && (
            <p className="text-sm text-muted-foreground tabular-nums">
              {summary}
            </p>
          )}
        </div>
        {legend}
      </header>
      {children}
    </section>
  );
}
