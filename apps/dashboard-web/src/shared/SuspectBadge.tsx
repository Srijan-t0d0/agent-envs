import { Bot, Box, CircleHelp, Cloud, type LucideIcon } from "lucide-react";

import type { Suspect } from "@/client/types.gen.ts";
import { Badge } from "@/components/ui/badge";

const SUSPECTS: Record<
  Exclude<Suspect, "none">,
  { label: string; color: string; Icon: LucideIcon }
> = {
  agent: {
    label: "Look at the agent",
    color: "bg-suspect-agent/10 text-suspect-agent",
    Icon: Bot,
  },
  environment: {
    label: "Look at the environment",
    color: "bg-suspect-environment/10 text-suspect-environment",
    Icon: Box,
  },
  model_provider: {
    label: "Look at the model provider",
    color: "bg-suspect-provider/10 text-suspect-provider",
    Icon: Cloud,
  },
  unclear: {
    label: "Agent or environment",
    color: "border-border bg-background text-foreground",
    Icon: CircleHelp,
  },
};

/** Where to look first; nothing when there is nothing to look into. */
export function SuspectBadge({ suspect }: { suspect: Suspect }) {
  if (suspect === "none") return null;
  const { label, color, Icon } = SUSPECTS[suspect];
  return (
    <Badge className={color}>
      <Icon />
      {label}
    </Badge>
  );
}
