import type { ReactNode } from "react";

/** Names what each colour of a chart stands for, by its background class. */
export function ColorLegend({ colors }: { colors: Record<string, string> }) {
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
      {Object.entries(colors).map(([name, color]) => (
        <li key={name}>
          <ColorKey color={color}>{name}</ColorKey>
        </li>
      ))}
    </ul>
  );
}

type ColorKeyProps = { color: string; children: ReactNode };

export function ColorKey({ color, children }: ColorKeyProps) {
  return (
    <span className="inline-flex items-center gap-2 whitespace-nowrap">
      <span aria-hidden className={`size-2 shrink-0 rounded-xs ${color}`} />
      {children}
    </span>
  );
}
