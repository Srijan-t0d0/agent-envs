import type { TaskChoice } from "@/client/types.gen.ts";
import { Button } from "@/components/ui/button";

type TaskPickerProps = {
  tasks: TaskChoice[];
  chosenPaths: string[];
  onChoose: (paths: string[]) => void;
};

export function TaskPicker({ tasks, chosenPaths, onChoose }: TaskPickerProps) {
  const areAllChosen = chosenPaths.length === tasks.length;
  const toggleTask = (path: string) =>
    onChoose(
      chosenPaths.includes(path)
        ? chosenPaths.filter((chosenPath) => chosenPath !== path)
        : [...chosenPaths, path],
    );
  return (
    <div className="space-y-2">
      <Button
        type="button"
        size="xs"
        variant="outline"
        onClick={() =>
          onChoose(areAllChosen ? [] : tasks.map(({ path }) => path))
        }
      >
        {areAllChosen ? "Choose none" : `Choose all ${tasks.length}`}
      </Button>
      <ul className="grid gap-x-4 gap-y-1 rounded-lg border p-3 sm:grid-cols-2 lg:grid-cols-3">
        {tasks.map(({ path, name }) => (
          <li key={path}>
            <label className="flex items-center gap-2 py-1 text-sm">
              <input
                type="checkbox"
                className="size-4 accent-primary"
                checked={chosenPaths.includes(path)}
                onChange={() => toggleTask(path)}
              />
              {name}
            </label>
          </li>
        ))}
      </ul>
    </div>
  );
}
