import { test, expect, type Snapshot } from "./world";
import type { Locator } from "@playwright/test";

const history = "**/api/conversations.history**";
async function scrollUp(timeline: Locator) {
  await timeline.hover();
  await timeline.page().mouse.wheel(0, -10000);
}
function sqlIds(snapshot: Snapshot) {
  return snapshot.message
    .filter(
      (m) =>
        m.channel_id === "C0000GEN" &&
        (m.thread_ts === null || m.thread_ts === m.ts),
    )
    .map((m) => String(m.ts))
    .sort();
}
async function domIds(timeline: Locator) {
  return timeline
    .locator("[data-message-ts]")
    .evaluateAll((rows) =>
      rows.map((row) => row.getAttribute("data-message-ts")!.replace(".", "")),
    );
}

test("three pages match SQL and SDK without writes and preserve the current visible anchor", async ({
  page,
  world,
}) => {
  await world.addHistory(205);
  const before = await world.snapshot();
  await page.goto("/");
  const timeline = page.getByRole("region", { name: "Messages in #general" });
  await expect(timeline.locator("[data-message-ts]")).toHaveCount(100);
  let release!: () => void;
  let received!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  const arrived = new Promise<void>((resolve) => {
    received = resolve;
  });
  await page.route(
    history,
    async (route) => {
      const response = await route.fetch();
      received();
      await held;
      await route.fulfill({ response });
    },
    { times: 1 },
  );
  try {
    await scrollUp(timeline);
    await arrived;
    await expect(page.getByRole("status")).toContainText(
      "Loading older messages",
    );
    const position = await timeline.evaluate((el) => {
      el.scrollTop = el.scrollHeight / 2;
      const row = [
        ...el.querySelectorAll<HTMLElement>("[data-message-ts]"),
      ].find(
        (item) =>
          item.getBoundingClientRect().bottom > el.getBoundingClientRect().top,
      )!;
      return {
        ts: row.dataset.messageTs!,
        top: row.getBoundingClientRect().top,
      };
    });
    release();
    await expect(timeline.locator("[data-message-ts]")).toHaveCount(200);
    const top = await timeline
      .locator(`[data-message-ts="${position.ts}"]`)
      .evaluate((el) => el.getBoundingClientRect().top);
    expect(Math.abs(top - position.top)).toBeLessThanOrEqual(1);
    await scrollUp(timeline);
    const expected = sqlIds(before);
    await expect(timeline.locator("[data-message-ts]")).toHaveCount(
      expected.length,
    );
    const actual = await domIds(timeline);
    expect(actual).toEqual(expected);
    expect(new Set(actual).size).toBe(actual.length);
    const sdk = await world.sdkHistory();
    expect(sdk).toHaveLength(3);
    expect(
      sdk
        .flat()
        .map((ts) => ts.replace(".", ""))
        .sort(),
    ).toEqual(expected);
    expect(await world.snapshot()).toEqual(before);
  } finally {
    release();
  }
});

test("older failure retries without losing rows; new posts do not shift cursor pages", async ({
  page,
  world,
}) => {
  await world.addHistory(205);
  await page.goto("/");
  const timeline = page.getByRole("region", { name: "Messages in #general" });
  await expect(timeline.locator("[data-message-ts]")).toHaveCount(100);
  await page.getByLabel("Message #general").fill("A new message between pages");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(timeline.getByText("A new message between pages")).toBeVisible();
  await page.route(history, (route) => route.fulfill({ status: 500 }), {
    times: 1,
  });
  await scrollUp(timeline);
  await expect(page.getByRole("alert")).toContainText(
    "Could not load older messages",
  );
  await expect(timeline.locator("[data-message-ts]")).toHaveCount(101);
  await page.getByRole("button", { name: "Retry older messages" }).click();
  await expect(timeline.locator("[data-message-ts]")).toHaveCount(201);
  await scrollUp(timeline);
  const expected = sqlIds(await world.snapshot());
  await expect(timeline.locator("[data-message-ts]")).toHaveCount(
    expected.length,
  );
  expect(await domIds(timeline)).toEqual(expected);
  const sdk = await world.sdkHistory();
  expect(sdk).toHaveLength(3);
  expect(
    sdk
      .flat()
      .map((ts) => ts.replace(".", ""))
      .sort(),
  ).toEqual(expected);
});

test("a delayed older page cannot affect another channel", async ({
  page,
  world,
}) => {
  await world.addHistory(205);
  await page.goto("/");
  const general = page.getByRole("region", { name: "Messages in #general" });
  await expect(general.locator("[data-message-ts]")).toHaveCount(100);
  let release!: () => void;
  let received!: () => void;
  let finished!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  const arrived = new Promise<void>((resolve) => {
    received = resolve;
  });
  const completed = new Promise<void>((resolve) => {
    finished = resolve;
  });
  await page.route(
    history,
    async (route) => {
      const response = await route.fetch();
      received();
      await held;
      await route.fulfill({ response }).catch(() => {});
      finished();
    },
    { times: 1 },
  );
  try {
    await scrollUp(general);
    await arrived;
    await page.getByRole("link", { name: "#engineering", exact: true }).click();
    release();
    await completed;
    const timeline = page.getByRole("region", {
      name: "Messages in #engineering",
    });
    await expect(
      timeline.getByText("Deploy 412 finished: api, web."),
    ).toBeVisible();
    await expect(timeline.getByText("History fixture 104")).toHaveCount(0);
  } finally {
    release();
  }
});

test("initial empty page follows its cursor before announcing an empty channel", async ({
  page,
}) => {
  let release!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route(history, async (route) => {
    const cursor = new URL(route.request().url()).searchParams.get("cursor");
    if (cursor) await held;
    await route.fulfill({
      json: {
        ok: true,
        messages: [],
        has_more: !cursor,
        response_metadata: { next_cursor: cursor ? "" : "first" },
      },
    });
  });
  try {
    await page.goto("/");
    const timeline = page.getByRole("region", { name: "Messages in #general" });
    await expect(timeline.getByRole("status")).toContainText(
      "Loading older messages",
    );
    const empty = timeline.getByText(
      "This channel has no messages yet. Write the first message below.",
    );
    await expect(empty).toHaveCount(0);
    release();
    await expect(empty).toBeVisible();
  } finally {
    release();
  }
});

test("short initial pages automatically load older messages to the terminal cursor", async ({
  page,
}) => {
  const cursors: string[] = [];
  await page.route(history, (route) => {
    const cursor =
      new URL(route.request().url()).searchParams.get("cursor") || "";
    if (cursor) cursors.push(cursor);
    return route.fulfill({
      json: {
        ok: true,
        messages: [
          {
            ts: cursor ? "1793440000.000001" : "1793440001.000001",
            user: "U0000ANA",
            text: cursor ? "Older short page" : "Newest short page",
          },
        ],
        has_more: !cursor,
        response_metadata: { next_cursor: cursor ? "" : "next" },
      },
    });
  });
  await page.goto("/");
  const timeline = page.getByRole("region", { name: "Messages in #general" });
  await expect(timeline.getByText("Older short page")).toBeVisible();
  await expect(timeline.getByText("Newest short page")).toBeVisible();
  expect(cursors).toEqual(["next"]);
});

test("blank API errors stop underfilled paging until explicit retry", async ({
  page,
}) => {
  let attempts = 0;
  await page.route(history, (route) => {
    const cursor = new URL(route.request().url()).searchParams.get("cursor");
    if (cursor) attempts++;
    return route.fulfill({
      json: cursor
        ? { ok: false, error: "" }
        : {
            ok: true,
            messages: [],
            has_more: true,
            response_metadata: { next_cursor: "first" },
          },
    });
  });
  await page.goto("/");
  await expect(page.getByRole("alert")).toContainText(
    "The server returned an error.",
  );
  expect(attempts).toBe(1);
  await page.getByRole("button", { name: "Retry older messages" }).click();
  await expect.poll(() => attempts).toBe(2);
  await expect(page.getByRole("alert")).toContainText(
    "The server returned an error.",
  );
});

test("empty intermediate pages follow cursors and repeated cursors are rejected", async ({
  page,
}) => {
  let calls = 0;
  await page.route(history, (route) => {
    const cursor = new URL(route.request().url()).searchParams.get("cursor");
    if (cursor) calls++;
    return route.fulfill({
      json: {
        ok: true,
        messages: [],
        has_more: false,
        response_metadata: { next_cursor: cursor ? "same" : "first" },
      },
    });
  });
  await page.goto("/");
  const timeline = page.getByRole("region", { name: "Messages in #general" });
  await expect(page.getByRole("alert")).toContainText(
    "repeated a history page",
  );
  expect(calls).toBe(2);
  await expect(
    timeline.getByText(
      "This channel has no messages yet. Write the first message below.",
    ),
  ).toHaveCount(0);
  await page.getByRole("button", { name: "Retry older messages" }).click();
  await expect.poll(() => calls).toBe(4);
  await expect(page.getByRole("alert")).toContainText(
    "repeated a history page",
  );
});
