import { test, expect } from "./world";
import type { Page } from "@playwright/test";

test("confirmed reply remains visible when refresh fails", async ({
  page,
  world,
}) => {
  await page.goto("/");
  const panel = await open(page, "Lunch order closes at noon.");
  await expect(panel.getByText("Lunch order closes at noon.")).toBeVisible();
  let writes = 0;
  await page.route("**/ui/draft-send", async (route) => {
    writes++;
    await route.continue();
  });
  await page.route("**/ui/replies**", (route) =>
    route.fulfill({ status: 503 }),
  );
  await page
    .getByLabel("Reply to thread")
    .fill("Confirmed despite failed refresh");
  const response = page.waitForResponse((res) =>
    res.url().includes("/ui/draft-send"),
  );
  await page.getByRole("button", { name: "Send reply" }).click();
  const body = (await (await response).json()) as { ts: string };
  await expect(panel.getByRole("alert")).toContainText("Could not load thread");
  await expect(
    panel.getByText("Confirmed despite failed refresh"),
  ).toBeVisible();
  await expect(panel.locator(`[data-thread-ts="${body.ts}"]`)).toHaveCount(1);
  await expect(page.getByLabel("Reply to thread")).toHaveValue("");
  expect(writes).toBe(1);
  expect(
    (await world.snapshot()).message
      .filter((m) => m.text === "Confirmed despite failed refresh")
      .map((m) => String(m.ts)),
  ).toEqual([body.ts.replace(".", "")]);
});

test("late successful reply remains scoped after switching channel and thread", async ({
  page,
  world,
}) => {
  await page.goto("/");
  await open(page, "Lunch order closes at noon.");
  let release!: () => void;
  let arrived!: () => void;
  let finished!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  const received = new Promise<void>((resolve) => {
    arrived = resolve;
  });
  const completed = new Promise<void>((resolve) => {
    finished = resolve;
  });
  let writes = 0;
  await page.route("**/ui/draft-send", async (route) => {
    writes++;
    const response = await route.fetch();
    arrived();
    await held;
    await route.fulfill({ response });
    finished();
  });
  try {
    await page.getByLabel("Reply to thread").fill("Late successful reply");
    await page.getByRole("button", { name: "Send reply" }).click();
    await received;
    await page.getByRole("link", { name: "#engineering", exact: true }).click();
    await open(page, "Deploy 412 finished");
    await page.getByLabel("Reply to thread").fill("Engineering thread draft");
    release();
    await completed;
    await expect(page.getByLabel("Reply to thread")).toHaveValue(
      "Engineering thread draft",
    );
    await page.getByRole("link", { name: "#general", exact: true }).click();
    const row = page
      .locator(".message-row")
      .filter({ hasText: "Lunch order closes at noon." });
    await expect(row.getByRole("button", { name: "1 reply" })).toBeVisible();
    const panel = await open(page, "Lunch order closes at noon.");
    await expect(panel.getByText("Late successful reply")).toBeVisible();
    await expect(page.getByLabel("Reply to thread")).toHaveValue("");
    const snapshot = await world.snapshot();
    const parent = snapshot.message.find(
      (m) => m.text === "Lunch order closes at noon.",
    )!;
    const replies = snapshot.message.filter(
      (m) => m.text === "Late successful reply",
    );
    expect(replies).toHaveLength(1);
    expect(replies[0].thread_ts).toBe(parent.ts);
    expect(writes).toBe(1);
    await page.getByRole("link", { name: "#engineering", exact: true }).click();
    await open(page, "Deploy 412 finished");
    await expect(page.getByLabel("Reply to thread")).toHaveValue(
      "Engineering thread draft",
    );
  } finally {
    release();
  }
});

test("narrow pointer opens, closes and reopens a thread without overflow", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  const row = page
    .locator(".message-row")
    .filter({ hasText: "Lunch order closes at noon." });
  await row.hover();
  await row.getByRole("button", { name: "Reply in thread" }).click();
  const panel = page.getByRole("region", { name: "Thread", exact: true });
  await expect(panel).toBeVisible();
  await panel.getByRole("button", { name: "Close thread" }).click();
  await expect(panel).toHaveCount(0);
  await row.hover();
  await row.getByRole("button", { name: "Reply in thread" }).click();
  await expect(panel).toBeVisible();
  for (const locator of [panel, page.getByLabel("Reply to thread")]) {
    const box = await locator.boundingBox();
    expect(box).not.toBeNull();
    expect(box!.x).toBeGreaterThanOrEqual(0);
    expect(box!.x + box!.width).toBeLessThanOrEqual(390);
    expect(box!.y + box!.height).toBeLessThanOrEqual(844);
  }
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
});

test("repeated thread cursors stop and allow retry", async ({ page }) => {
  let continuations = 0;
  await page.route("**/ui/replies**", (route) => {
    if (new URL(route.request().url()).searchParams.get("cursor"))
      continuations++;
    return route.fulfill({
      json: {
        ok: true,
        messages: [],
        has_more: true,
        response_metadata: { next_cursor: "repeat" },
      },
    });
  });
  await page.goto("/");
  await open(page, "Lunch order closes at noon.");
  await expect(page.getByRole("alert")).toContainText("repeated a thread page");
  expect(continuations).toBe(1);
  await page.getByRole("button", { name: "Retry thread" }).click();
  await expect.poll(() => continuations).toBe(2);
  await expect(page.getByRole("alert")).toContainText("repeated a thread page");
});

test("rejection keeps the reply draft and does not write", async ({
  page,
  world,
}) => {
  const before = await world.snapshot();
  await page.goto("/");
  await open(page, "Lunch order closes at noon.");
  await page.route("**/ui/draft-send", (route) =>
    route.fulfill({ json: { ok: false, error: "is_archived" } }),
  );
  await page.getByLabel("Reply to thread").fill("Rejected reply");
  await expect
    .poll(async () => (await world.draftRows())[0]?.text)
    .toBe("Rejected reply");
  const withDraft = await world.snapshot();
  await page.getByRole("button", { name: "Send reply" }).click();
  await expect(page.getByRole("alert")).toContainText("is_archived");
  await expect(page.getByLabel("Reply to thread")).toHaveValue(
    "Rejected reply",
  );
  expect(await world.snapshot()).toEqual(withDraft);
  expect(withDraft.message).toEqual(before.message);
});

test("late thread read cannot replace a different thread", async ({ page }) => {
  await page.goto("/");
  let release!: () => void;
  let arrived!: () => void;
  let finished!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  const received = new Promise<void>((resolve) => {
    arrived = resolve;
  });
  const completed = new Promise<void>((resolve) => {
    finished = resolve;
  });
  await page.route(
    "**/ui/replies**",
    async (route) => {
      const response = await route.fetch();
      arrived();
      await held;
      await route.fulfill({ response }).catch(() => {});
      finished();
    },
    { times: 1 },
  );
  try {
    await open(page, "Lunch order closes at noon.");
    await received;
    await page.getByRole("button", { name: "Close thread" }).click();
    const panel = await open(page, "Welcome to Chatter!");
    await expect(
      panel.getByText("Welcome to Chatter! Say hi in this channel."),
    ).toBeVisible();
    release();
    await completed;
    await expect(panel.getByText("Lunch order closes at noon.")).toHaveCount(0);
  } finally {
    release();
  }
});

async function open(page: Page, text: string) {
  const row = page.locator(".message-row").filter({ hasText: text });
  await row.focus();
  const button = row.getByRole("button", { name: "Reply in thread" });
  await button.focus();
  await button.press("Enter");
  return page.getByRole("region", { name: "Thread", exact: true });
}
test("thread reply box says why it is off until you join", async ({ page }) => {
  await page.goto("/");
  await page.getByText("Add channels", { exact: true }).click();
  await page.getByText("Browse channels", { exact: true }).click();
  await page
    .getByRole("navigation", { name: "Browse channels" })
    .getByRole("link")
    .filter({ hasText: "# random" })
    .click();
  const panel = await open(page, "Anyone up for chess on Friday?");
  const box = panel.getByLabel("Reply to thread");
  await expect(panel.getByRole("note")).toHaveText("Join #random to reply.");
  await expect(box).toHaveAttribute("aria-disabled", "true");
  await expect(box).toHaveAttribute(
    "data-placeholder",
    "Join #random to reply.",
  );
  await expect(box).toHaveCSS("opacity", "0.5");
  await page.getByRole("button", { name: "Join channel", exact: true }).click();
  await expect(panel.getByRole("note")).toHaveCount(0);
  await expect(box).toHaveAttribute("aria-disabled", "false");
  await expect(box).toHaveAttribute("data-placeholder", "Reply…");
});

const stamp = (ts: number) =>
  `${String(ts).slice(0, -6)}.${String(ts).slice(-6)}`;

test("new parent, reply, reload and same-world SDK/SQL", async ({
  page,
  world,
}) => {
  await page.goto("/");
  await page.getByLabel("Message #general").fill("Thread parent browser test");
  await page.getByRole("button", { name: "Send message" }).click();
  const panel = await open(page, "Thread parent browser test");
  await expect(panel.getByText("Thread parent browser test")).toBeVisible();
  await expect(page.getByLabel("Reply to thread")).toBeFocused();
  const initial = await world.snapshot();
  const parent = initial.message.find(
    (m) => m.text === "Thread parent browser test",
  )!;
  await page.getByLabel("Reply to thread").fill("A durable reply");
  await page.getByRole("button", { name: "Send reply" }).click();
  await expect(panel.getByText("A durable reply")).toBeVisible();
  const row = page
    .locator(".message-row")
    .filter({ hasText: "Thread parent browser test" });
  await expect(row.getByRole("button", { name: "1 reply" })).toBeVisible();
  const after = await world.snapshot();
  const reply = after.message.filter((m) => m.text === "A durable reply");
  expect(reply).toHaveLength(1);
  expect(reply[0].thread_ts).toBe(parent.ts);
  const sdk = (await world.sdkReplies(stamp(parent.ts))).flat();
  expect(sdk.map((m) => m.ts.replace(".", ""))).toEqual([
    String(parent.ts),
    String(reply[0].ts),
  ]);
  expect(
    (await world.sdkReplies(stamp(reply[0].ts))).flat().map((m) => m.ts),
  ).toEqual(sdk.map((m) => m.ts));
  expect(sdk[0].reply_count).toBe(1);
  expect(sdk.every((m) => m.thread_ts === stamp(parent.ts))).toBe(true);
  await expect(
    page
      .getByRole("region", { name: "Messages in #general" })
      .getByText("A durable reply"),
  ).toHaveCount(0);
  await page.reload();
  await page
    .locator(".message-row")
    .filter({ hasText: "Thread parent browser test" })
    .getByRole("button", { name: "1 reply" })
    .click();
  await expect(
    page.getByRole("region", { name: "Thread" }).getByText("A durable reply"),
  ).toBeVisible();
  if (process.env.F3_EVIDENCE) {
    await page.evaluate(() => document.fonts.ready);
    await page.screenshot({ path: `${process.env.F3_EVIDENCE}/desktop.png` });
  }
});

test("thread cursor pages agree with SDK and SQL", async ({ page, world }) => {
  const before = await world.snapshot();
  const parent = before.message.find(
    (m) => m.text === "Lunch order closes at noon.",
  )!;
  await world.addReplies(parent.ts, 205);
  const snapshot = await world.snapshot();
  await page.goto("/");
  const panel = await open(page, "Lunch order closes at noon.");
  await expect(panel.locator("[data-thread-ts]")).toHaveCount(206);
  const ids = await panel
    .locator("[data-thread-ts]")
    .evaluateAll((nodes) =>
      nodes.map((n) => n.getAttribute("data-thread-ts")!.replace(".", "")),
    );
  const sql = snapshot.message
    .filter((m) => m.ts === parent.ts || m.thread_ts === parent.ts)
    .map((m) => String(m.ts))
    .sort();
  expect(ids).toEqual(sql);
  const pages = await world.sdkReplies(stamp(parent.ts));
  expect(pages).toHaveLength(3);
  expect(pages.flat().map((m) => m.ts.replace(".", ""))).toEqual(sql);
});

test("scoped drafts survive closing and channel changes; narrow keyboard focus", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await open(page, "Lunch order closes at noon.");
  await page.getByLabel("Reply to thread").fill("Draft one");
  if (process.env.F3_EVIDENCE) {
    await page.evaluate(() => document.fonts.ready);
    await page.screenshot({ path: `${process.env.F3_EVIDENCE}/narrow.png` });
  }
  await page.keyboard.press("Escape");
  await expect(
    page.getByRole("region", { name: "Thread", exact: true }),
  ).toHaveCount(0);
  await open(page, "Welcome to Chatter!");
  await expect(page.getByLabel("Reply to thread")).toHaveValue("");
  await page.getByLabel("Reply to thread").fill("Draft two");
  await page.getByRole("link", { name: "#engineering", exact: true }).click();
  await open(page, "Deploy 412 finished");
  await expect(page.getByLabel("Reply to thread")).toHaveValue("");
  await page.getByRole("link", { name: "#general", exact: true }).click();
  await open(page, "Lunch order closes at noon.");
  await expect(page.getByLabel("Reply to thread")).toHaveValue("Draft one");
  await page.keyboard.press("Escape");
  await open(page, "Welcome to Chatter!");
  await expect(page.getByLabel("Reply to thread")).toHaveValue("Draft two");
});

test("one in-flight reply, lost response preserves draft without retry", async ({
  page,
  world,
}) => {
  await page.goto("/");
  await open(page, "Lunch order closes at noon.");
  let release!: () => void;
  let arrived!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  const received = new Promise<void>((resolve) => {
    arrived = resolve;
  });
  let calls = 0;
  await page.route("**/ui/draft-send", async (route) => {
    calls++;
    await route.fetch();
    arrived();
    await held;
    await route.abort();
  });
  try {
    await page.getByLabel("Reply to thread").fill("Uncertain reply");
    const send = page.getByRole("button", { name: "Send reply" });
    await send.dispatchEvent("click");
    await received;
    await send.dispatchEvent("click");
    await page.getByRole("button", { name: "Close thread" }).click();
    await open(page, "Welcome to Chatter!");
    await page.getByLabel("Reply to thread").fill("Unrelated draft");
    release();
    await page.getByRole("button", { name: "Close thread" }).click();
    await open(page, "Lunch order closes at noon.");
    await expect(page.getByRole("alert")).toContainText("Send not confirmed");
    await expect(page.getByRole("alert")).toContainText(
      "Reload or reopen this thread and check its replies before trying again",
    );
    await expect(page.getByRole("alert")).not.toContainText(
      "Check channel history",
    );
    await expect(page.getByLabel("Reply to thread")).toHaveValue(
      "Uncertain reply",
    );
    expect(calls).toBe(1);
    expect(
      (await world.snapshot()).message.filter(
        (m) => m.text === "Uncertain reply",
      ),
    ).toHaveLength(1);
    await page.getByRole("button", { name: "Close thread" }).click();
    await open(page, "Welcome to Chatter!");
    await expect(page.getByLabel("Reply to thread")).toHaveValue(
      "Unrelated draft",
    );
  } finally {
    release();
  }
});
