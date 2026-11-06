import { readFileSync } from "node:fs";

const ports: Record<string, unknown> = JSON.parse(
  readFileSync(
    new URL(
      "../../packages/chatter/src/chatter/dev_config.json",
      import.meta.url,
    ),
    "utf8",
  ),
);
function port(name: string): number {
  const value = ports[name];
  if (
    typeof value !== "number" ||
    !Number.isInteger(value) ||
    value < 1 ||
    value > 65535
  ) {
    throw new Error(`Invalid ${name} in chatter/dev_config.json`);
  }
  return value;
}

export const host = "127.0.0.1";
export const webPort = port("frontend_port");
export const backendPort = port("backend_port");
export const origin = `http://${host}:${webPort}`;
export const backend = `http://${host}:${backendPort}`;
