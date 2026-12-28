import { spawn } from "node:child_process";
import { createInterface } from "node:readline";
import { resolve } from "node:path";
import { test as base, expect } from "@playwright/test";
import { backend } from "../dev-config";
import type { ComposeDraft } from "../src/api";

const root = resolve(import.meta.dirname, "../../..");
const helper = "apps/chatter-web/tests/world.py";

type Message = {
  channel_id: string;
  ts: number;
  user_id: string;
  text: string;
  thread_ts: number | null;
};
export type Snapshot = {
  message: Message[];
  [table: string]: string | Message[];
};

type World = {
  snapshot(): Promise<Snapshot>;
  draftRows(): Promise<
    {
      user_id: string;
      channel_id: string;
      thread_ts: string;
      text: string;
      revision: number;
    }[]
  >;
  composeDraftRows(): Promise<(ComposeDraft & { user_id: string })[]>;
  memberRows(): Promise<{ channel_id: string; user_id: string }[]>;
  addHistory(count?: number): Promise<void>;
  addProfileFixture(): Promise<void>;
  addDirectoryRolesFixture(): Promise<void>;
  addProfileGroupFixtures(): Promise<void>;
  addDisplayNameFixture(): Promise<void>;
  sdkHistory(): Promise<string[][]>;
  addReplies(parent: number, count: number): Promise<void>;
  addEmoji(name: string): Promise<void>;
  reactionRows(): Promise<
    {
      id: number;
      channel_id: string;
      message_ts: number;
      name: string;
      user_id: string;
    }[]
  >;
  sdkAddReaction(ts: string, name: string): Promise<void>;
  sdkReplies(parent: string): Promise<
    {
      ts: string;
      thread_ts: string;
      reply_count?: number;
      reactions?: { name: string; users: string[]; count: number }[];
    }[][]
  >;
  stop(): Promise<void>;
  exists(): Promise<boolean>;
};

function command(
  action: string,
  url: string,
  ...args: (string | number)[]
): Promise<string> {
  return new Promise((resolveResult, reject) => {
    const child = spawn(
      "uv",
      [
        "run",
        "--package",
        "chatter",
        "python",
        helper,
        action,
        ...args.map(String),
      ],
      {
        cwd: root,
        env: { ...process.env, CHATTER_WORLD_URL: url },
        stdio: ["ignore", "pipe", "ignore"],
      },
    );
    let output = "";
    child.stdout.setEncoding("utf8").on("data", (part: string) => {
      output += part;
    });
    child.once("error", () =>
      reject(new Error(`World ${action} could not start`)),
    );
    child.once("close", (code) =>
      code === 0
        ? resolveResult(output)
        : reject(new Error(`World ${action} failed`)),
    );
  });
}

async function startWorld(): Promise<World> {
  const child = spawn(
    "uv",
    ["run", "--package", "chatter", "python", helper, "serve"],
    {
      cwd: root,
      env: { ...process.env, CHATTER_TEST_TOKEN: "xoxp-ana" },
      stdio: ["ignore", "pipe", "pipe"],
      detached: true,
    },
  );
  let stderr = "";
  child.stderr.setEncoding("utf8").on("data", (part: string) => {
    stderr = (stderr + part).slice(-16000);
  });
  const exited = new Promise<void>((resolveExit) =>
    child.once("close", () => resolveExit()),
  );
  let url = "";
  let stopping: Promise<void> | undefined;
  const stop = () =>
    (stopping ??= (async () => {
      if (child.pid) {
        try {
          process.kill(-child.pid, "SIGTERM");
        } catch {
          /* Already exited. */
        }
      }
      await exited;
      if (url) await command("drop", url);
    })());
  try {
    url = await new Promise<string>((resolveUrl, reject) => {
      const timer = setTimeout(
        () => reject(new Error("World startup timed out")),
        30_000,
      );
      const lines = createInterface({ input: child.stdout });
      lines.once("line", (line) => {
        clearTimeout(timer);
        lines.close();
        try {
          resolveUrl((JSON.parse(line) as { url: string }).url);
        } catch {
          reject(new Error("Invalid world startup response"));
        }
      });
      child.once("error", () => {
        clearTimeout(timer);
        reject(new Error("World process could not start"));
      });
      child.once("close", () => {
        clearTimeout(timer);
        reject(
          new Error(
            stderr.includes("address already in use")
              ? `World startup failed: ${backend} is already in use`
              : "World exited during startup (server diagnostics withheld)",
          ),
        );
      });
    });
    const deadline = Date.now() + 15_000;
    while (true) {
      if (child.exitCode !== null || child.signalCode !== null)
        throw new Error("World server exited");
      try {
        // A user's first look at Activity notes which reactions are old. Take it
        // here, so that snapshots show only what a test does.
        await fetch(`${backend}/ui/activity`, {
          headers: { Authorization: "Bearer xoxp-ana" },
        });
        break;
      } catch {
        if (Date.now() > deadline)
          throw new Error("World server did not become ready");
        await new Promise((resolveWait) => setTimeout(resolveWait, 100));
      }
    }
    return {
      snapshot: async () =>
        JSON.parse(await command("snapshot", url)) as Snapshot,
      draftRows: async () => JSON.parse(await command("draft-rows", url)),
      composeDraftRows: async () =>
        JSON.parse(await command("compose-draft-rows", url)),
      memberRows: async () => JSON.parse(await command("member-rows", url)),
      addProfileFixture: async () => {
        await command("profile-fixture", url);
      },
      addDirectoryRolesFixture: async () => {
        await command("directory-roles-fixture", url);
      },
      addProfileGroupFixtures: async () => {
        await command("profile-group-fixtures", url);
      },
      addDisplayNameFixture: async () => {
        await command("display-name-fixture", url);
      },
      addHistory: async (count) => {
        await command("history", url, ...(count === undefined ? [] : [count]));
      },
      sdkHistory: async () =>
        JSON.parse(await command("sdk-history", url)) as string[][],
      addReplies: async (parent, count) => {
        await command("replies", url, parent, count);
      },
      addEmoji: async (name) => {
        await command("add-emoji", url, name);
      },
      reactionRows: async () => JSON.parse(await command("reaction-rows", url)),
      sdkAddReaction: async (ts, name) => {
        await command("sdk-add-reaction", url, ts, name);
      },
      sdkReplies: async (parent) =>
        JSON.parse(await command("sdk-replies", url, parent)) as {
          ts: string;
          thread_ts: string;
          reply_count?: number;
          reactions?: { name: string; users: string[]; count: number }[];
        }[][],
      exists: async () => JSON.parse(await command("exists", url)) as boolean,
      stop,
    };
  } catch (error) {
    await stop();
    throw error;
  }
}

export const test = base.extend<{
  world: World;
  newWorld: () => Promise<World>;
}>({
  newWorld: async ({}, use) => {
    const worlds: World[] = [];
    try {
      await use(async () => {
        const world = await startWorld();
        worlds.push(world);
        return world;
      });
    } finally {
      for (const world of worlds.reverse()) await world.stop();
    }
  },
  world: [
    async ({ newWorld }, use) => {
      await use(await newWorld());
    },
    { auto: true },
  ],
});
export { expect };
