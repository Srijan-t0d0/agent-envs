import type { Rollout } from "@/client/types.gen.ts";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import type { RolloutFilter } from "@/lib/route.ts";
import { EmptyState } from "@/shared/Notices.tsx";

import { FILTER_LABELS, selectRollouts } from "./rolloutFilter.ts";
import { RolloutTable } from "./RolloutTable.tsx";

type RolloutSectionProps = {
  rollouts: Rollout[];
  filter: RolloutFilter;
  buildFilterHref: (filter: RolloutFilter) => string;
};

/** The rollouts of a task or a job, with a filter that lives in the address. */
export function RolloutSection({
  rollouts,
  filter,
  buildFilterHref,
}: RolloutSectionProps) {
  return (
    <section className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-base font-semibold">Rollouts</h2>
        <ToggleGroup
          type="single"
          size="sm"
          variant="outline"
          spacing={0}
          aria-label="Show rollouts"
          value={filter}
          onValueChange={(value) => {
            if (value)
              window.location.replace(buildFilterHref(value as RolloutFilter));
          }}
        >
          {Object.entries(FILTER_LABELS).map(([status, label]) => (
            <ToggleGroupItem key={status} value={status}>
              {label} {selectRollouts(rollouts, status as RolloutFilter).length}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
      </div>
      {selectRollouts(rollouts, filter).length === 0 ? (
        <EmptyState>No rollouts to show.</EmptyState>
      ) : (
        <RolloutTable rollouts={rollouts} filter={filter} />
      )}
    </section>
  );
}
