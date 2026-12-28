import type { UnpaidAgent } from "@/client/types.gen.ts";

type AgentDescription = { description: string; needsScript: boolean };

const AGENTS: Record<UnpaidAgent, AgentDescription> = {
  solution: {
    description: "The task’s own solution. It should pass.",
    needsScript: false,
  },
  nothing: {
    description: "Does nothing at all. It should fail.",
    needsScript: false,
  },
  python: {
    description: "A fixed Python file, for the Gitea and ticket tasks.",
    needsScript: true,
  },
  tools: {
    description: "Fixed tool calls, for the Chatter tasks.",
    needsScript: true,
  },
  visual: {
    description: "Fixed mouse and keyboard actions in a browser, for Chatter.",
    needsScript: true,
  },
  desktop: {
    description: "Fixed mouse and keyboard actions on a Linux desktop.",
    needsScript: true,
  },
};

export function needsScript(agent: UnpaidAgent): boolean {
  return AGENTS[agent].needsScript;
}

type AgentPickerProps = {
  agent: UnpaidAgent;
  onChoose: (agent: UnpaidAgent) => void;
};

export function AgentPicker({ agent, onChoose }: AgentPickerProps) {
  return (
    <ul className="divide-y rounded-lg border">
      {(Object.keys(AGENTS) as UnpaidAgent[]).map((offeredAgent) => (
        <li key={offeredAgent}>
          <label className="flex items-center gap-3 px-3 py-2 text-sm has-checked:bg-focus/8">
            <input
              type="radio"
              name="agent"
              className="size-4 shrink-0 accent-primary"
              checked={agent === offeredAgent}
              onChange={() => onChoose(offeredAgent)}
            />
            <span className="w-16 shrink-0 font-medium">{offeredAgent}</span>
            <span className="text-muted-foreground">
              {AGENTS[offeredAgent].description}
            </span>
          </label>
        </li>
      ))}
    </ul>
  );
}
