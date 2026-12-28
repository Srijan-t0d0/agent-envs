// Checks for single values in a server response, and the error for a refused request.

export type ObjectValue = Record<string, unknown>;

export function object(value: unknown): ObjectValue {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    throw new Error("The server returned an invalid response.");
  }
  return value as ObjectValue;
}

export function string(value: unknown): string {
  if (typeof value !== "string")
    throw new Error("The server returned an invalid response.");
  return value;
}

export function array(value: unknown): unknown[] {
  if (!Array.isArray(value))
    throw new Error("The server returned an invalid response.");
  return value;
}

export function number(value: unknown): number {
  if (typeof value !== "number" || !Number.isFinite(value))
    throw new Error("The server returned an invalid response.");
  return value;
}

export function boolean(value: unknown): boolean {
  if (typeof value !== "boolean")
    throw new Error("The server returned an invalid response.");
  return value;
}

export class ApiRejection extends Error {}
