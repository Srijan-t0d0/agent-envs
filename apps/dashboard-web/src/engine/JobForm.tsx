import { type ReactNode, type SubmitEvent, useState } from "react";

import { submitJob } from "@/client/sdk.gen.ts";
import type {
  JobReference,
  TaskChoice,
  UnpaidAgent,
} from "@/client/types.gen.ts";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { countOf } from "@/lib/format.ts";
import { useSend } from "@/lib/useSend.ts";
import { Notice } from "@/shared/Notices.tsx";

import { AgentPicker, needsScript } from "./AgentPicker.tsx";
import { ScriptPicker } from "./ScriptPicker.tsx";
import { TaskPicker } from "./TaskPicker.tsx";

const MAX_REPEATS = 100;

type JobFormProps = { tasks: TaskChoice[]; onQueued: () => void };

/** Tasks, one agent and repeats. The engine later runs every task that many times. */
export function JobForm({ tasks, onQueued }: JobFormProps) {
  const [chosenPaths, setChosenPaths] = useState<string[]>([]);
  const [agent, setAgent] = useState<UnpaidAgent>("solution");
  const [chosenScripts, setChosenScripts] = useState<Record<string, string>>(
    {},
  );
  const [repeats, setRepeats] = useState(1);
  const { isSending, problem, send } = useSend<JobReference>();

  const chosenTasks = tasks.filter(({ path }) => chosenPaths.includes(path));
  // The first script is the good one, so it stands in until the reader picks another.
  const scripts = Object.fromEntries(
    chosenTasks.flatMap(({ path, scripts }) => {
      const offered = scripts[agent] ?? [];
      const chosen = chosenScripts[path];
      const script = offered.includes(chosen) ? chosen : offered[0];
      return script ? [[path, script]] : [];
    }),
  );
  const tasksWithoutScript = needsScript(agent)
    ? chosenTasks.filter(({ path }) => !scripts[path])
    : [];
  const areRepeatsValid =
    Number.isInteger(repeats) && repeats >= 1 && repeats <= MAX_REPEATS;
  const attemptCount = areRepeatsValid ? chosenTasks.length * repeats : 0;
  const obstacle =
    chosenTasks.length === 0
      ? "Choose at least one task."
      : !areRepeatsValid
        ? `Repeats must be a whole number from 1 to ${MAX_REPEATS}.`
        : tasksWithoutScript.length > 0
          ? `This agent has no script for ${tasksWithoutScript.map(({ name }) => name).join(", ")}.`
          : null;

  const queueJob = async (event: SubmitEvent) => {
    event.preventDefault();
    const job = await send(() =>
      submitJob({
        body: {
          tasks: chosenTasks.map(({ path }) => path),
          agent,
          scripts: needsScript(agent) ? scripts : {},
          repeats,
        },
      }),
    );
    if (job) onQueued();
  };

  return (
    <form className="space-y-6" onSubmit={queueJob}>
      <FormSection title="Tasks">
        <TaskPicker
          tasks={tasks}
          chosenPaths={chosenPaths}
          onChoose={setChosenPaths}
        />
      </FormSection>
      <FormSection title="Agent">
        <AgentPicker agent={agent} onChoose={setAgent} />
      </FormSection>
      {needsScript(agent) && chosenTasks.length > 0 && (
        <FormSection title="Scripts">
          <ScriptPicker
            tasks={chosenTasks}
            agent={agent}
            scripts={scripts}
            onChoose={(path, script) =>
              setChosenScripts({ ...chosenScripts, [path]: script })
            }
          />
        </FormSection>
      )}
      <FormSection title="Repeats of each task">
        <Input
          className="w-24"
          type="number"
          min={1}
          max={MAX_REPEATS}
          aria-label="Repeats of each task"
          aria-invalid={!areRepeatsValid}
          value={Number.isNaN(repeats) ? "" : repeats}
          onChange={(event) => setRepeats(event.target.valueAsNumber)}
        />
      </FormSection>
      <div className="space-y-3 border-t pt-4">
        <p className="text-sm" aria-live="polite">
          {obstacle ?? (
            <>
              This creates{" "}
              <strong className="font-semibold">
                {countOf(attemptCount, "attempt")}
              </strong>
              : {countOf(chosenTasks.length, "task")} ×{" "}
              {countOf(repeats, "repeat")}. No model is called.
            </>
          )}
        </p>
        {problem && <Notice>{problem}</Notice>}
        <Button type="submit" disabled={obstacle !== null || isSending}>
          {obstacle ? "Queue" : `Queue ${countOf(attemptCount, "attempt")}`}
        </Button>
        <p className="text-xs text-muted-foreground">
          This only adds work to the queue. The engine does the work, once it is
          started in a terminal.
        </p>
      </div>
    </form>
  );
}

function FormSection({
  title,
  children,
}: {
  title: string;
  children: ReactNode;
}) {
  return (
    <fieldset className="min-w-0 space-y-2">
      <legend className="text-base font-semibold">{title}</legend>
      {children}
    </fieldset>
  );
}
