import { type ComponentProps, lazy, Suspense } from "react";

import { EmptyState } from "@/shared/Notices.tsx";

const PerformanceReport = lazy(async () => ({
  default: (await import("./PerformanceReport.tsx")).PerformanceReport,
}));

/** Loaded when its tab opens, because the chart library is large. */
export function LazyPerformanceReport(
  props: ComponentProps<typeof PerformanceReport>,
) {
  return (
    <Suspense fallback={<EmptyState>Loading…</EmptyState>}>
      <PerformanceReport {...props} />
    </Suspense>
  );
}
