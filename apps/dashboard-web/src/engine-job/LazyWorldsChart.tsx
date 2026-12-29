import { type ComponentProps, lazy, Suspense } from "react";

const WorldsChart = lazy(async () => ({
  default: (await import("./WorldsChart.tsx")).WorldsChart,
}));

/** Loaded with this page only, because the chart library is large. */
export function LazyWorldsChart(props: ComponentProps<typeof WorldsChart>) {
  return (
    <Suspense fallback={<div className="h-64" />}>
      <WorldsChart {...props} />
    </Suspense>
  );
}
