import type { Performance } from "@/client/types.gen.ts";
import { formatCost, formatShare } from "@/lib/format.ts";

import { type Fact, FactList } from "./FactList.tsx";
import { NotRecorded } from "./ReportSection.tsx";

type TokenReportProps = { performance: Performance; turnCount: number };

export function TokenReport({ performance, turnCount }: TokenReportProps) {
  const { tokens, reasoning_tokens: reasoning, cost_usd: cost } = performance;
  if (!tokens && cost === null)
    return <NotRecorded>This run used no paid model.</NotRecorded>;
  const facts: Fact[] = [{ name: "Turns", value: turnCount }];
  if (tokens) {
    const cachedShare = tokens.input > 0 ? tokens.cached / tokens.input : 0;
    facts.push(
      { name: "Input tokens", value: tokens.input.toLocaleString() },
      {
        name: "of which cached",
        value: `${tokens.cached.toLocaleString()} (${formatShare(cachedShare)}), billed at a lower price`,
      },
      { name: "Output tokens", value: tokens.output.toLocaleString() },
    );
  }
  if (reasoning !== null)
    facts.push({
      name: "of which reasoning",
      value: reasoning.toLocaleString(),
    });
  facts.push({ name: "Price", value: formatCost(cost) });
  if (cost !== null && turnCount > 0)
    facts.push({ name: "Price per turn", value: formatCost(cost / turnCount) });
  return <FactList facts={facts} />;
}
