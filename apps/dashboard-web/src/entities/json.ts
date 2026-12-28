export type JsonContainer = unknown[] | Record<string, unknown>;

export function isContainer(value: unknown): value is JsonContainer {
  return typeof value === "object" && value !== null;
}

/** An object's fields, or a list's items named by their position. */
export function listEntries(value: JsonContainer): [string, unknown][] {
  return Object.entries(value);
}

export function isEmptyValue(value: unknown): boolean {
  if (value === null || value === "") return true;
  return isContainer(value) && listEntries(value).length === 0;
}

/** JSON on one line, without the quotes around names, for a folded value. */
export function previewJson(value: unknown): string {
  if (typeof value === "string") return value.replace(/\s+/g, " ").trim();
  if (!isContainer(value)) return String(value);
  const entries = listEntries(value).filter(([, item]) => !isEmptyValue(item));
  if (Array.isArray(value))
    return `${value.length} items: ${entries.map(([, item]) => (isContainer(item) ? "{…}" : previewJson(item))).join(", ")}`;
  return entries
    .map(
      ([name, item]) =>
        `${name}: ${isContainer(item) ? (Array.isArray(item) ? "[…]" : "{…}") : previewJson(item)}`,
    )
    .join(", ");
}
