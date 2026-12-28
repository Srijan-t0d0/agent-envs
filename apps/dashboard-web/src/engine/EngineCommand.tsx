type EngineCommandProps = { root: string; command: string };

/** A command for the reader to run: this page never runs the engine itself. */
export function EngineCommand({ root, command }: EngineCommandProps) {
  return (
    <code className="block overflow-x-auto rounded-md bg-code p-2 font-mono text-xs whitespace-nowrap text-foreground">
      uv run --no-sync python -m rollout_engine --root {quoteForShell(root)}{" "}
      {command}
    </code>
  );
}

function quoteForShell(path: string): string {
  if (/^[\w./-]+$/.test(path)) return path;
  return `'${path.replaceAll("'", `'\\''`)}'`;
}
