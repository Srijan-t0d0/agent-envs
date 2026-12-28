import type { TaskChoice, UnpaidAgent } from "@/client/types.gen.ts";

type ScriptPickerProps = {
  tasks: TaskChoice[];
  agent: UnpaidAgent;
  scripts: Record<string, string>; // by task path
  onChoose: (taskPath: string, script: string) => void;
};

/** One script for each task, out of those that the repository has for it. */
export function ScriptPicker({
  tasks,
  agent,
  scripts,
  onChoose,
}: ScriptPickerProps) {
  return (
    <ul className="space-y-2">
      {tasks.map(({ path, name, scripts: scriptsByAgent }) => {
        const offeredScripts = scriptsByAgent[agent] ?? [];
        return (
          <li key={path} className="grid items-center gap-1 sm:grid-cols-3">
            <label htmlFor={`script-${path}`} className="text-sm">
              {name}
            </label>
            {offeredScripts.length === 0 ? (
              <span className="text-sm text-warn">
                no script for this agent
              </span>
            ) : (
              <select
                id={`script-${path}`}
                className="h-8 w-full min-w-0 rounded-lg border border-input bg-background px-2 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 sm:col-span-2"
                value={scripts[path]}
                onChange={(event) => onChoose(path, event.target.value)}
              >
                {offeredScripts.map((script) => (
                  <option key={script}>{script}</option>
                ))}
              </select>
            )}
          </li>
        );
      })}
    </ul>
  );
}
