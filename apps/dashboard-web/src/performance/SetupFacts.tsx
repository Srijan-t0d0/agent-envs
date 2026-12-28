import type { RunSetup } from "@/client/types.gen.ts";
import { JsonView } from "@/entities/JsonView.tsx";
import { Disclosure } from "@/shared/Disclosure.tsx";

import { FactList } from "./FactList.tsx";

export function SetupFacts({ setup }: { setup: RunSetup }) {
  const providers = Object.entries(setup.providers).sort(
    ([, first], [, second]) => second - first,
  );
  return (
    <>
      <FactList
        facts={[
          { name: "Model", value: setup.model ?? "none, a script ran" },
          {
            name: "Served by",
            value:
              providers.length === 0
                ? "not recorded"
                : providers
                    .map(([name, replies]) => `${name} (${replies})`)
                    .join(", "),
          },
          {
            name: "Harness",
            value: [setup.agent, setup.agent_version].filter(Boolean).join(" "),
          },
        ]}
      />
      {Object.keys(setup.settings).length > 0 && (
        <Disclosure look="plain" title="Settings and task version">
          <JsonView
            value={{ ...setup.settings, task_checksum: setup.task_checksum }}
          />
        </Disclosure>
      )}
    </>
  );
}
