import { test, expect } from "./world";
import { tabTo } from "./steps";
import type { Locator, Page } from "@playwright/test";

const parentText = "Lunch order closes at noon.";
async function picker(row: Locator, name: string) {
  await row.focus();
  await row.getByRole("button", { name: "Add reaction" }).click();
  const dialog = row.page().getByRole("dialog", { name: "Choose a reaction" });
  await dialog.getByLabel("Search emoji").fill(name);
  await dialog.getByRole("option", { name: `:${name}:`, exact: true }).click();
}
async function open(page: Page, text = parentText) {
  const row = page.locator(".message-row").filter({ hasText: text });
  await row.focus();
  await row.getByRole("button", { name: "Reply in thread" }).click();
  return page.getByRole("region", { name: "Thread", exact: true });
}
const stamp = (ts: number) =>
  `${String(ts).slice(0, -6)}.${String(ts).slice(-6)}`;

test("parent and reply reactions persist, share state, and match SQL and SDK", async ({
  page,
  world,
}) => {
  const initial = await world.snapshot();
  const parent = initial.message.find((row) => row.text === parentText)!;
  await page.goto("/");
  const row = page.locator(".message-row").filter({ hasText: parentText });
  await world.sdkAddReaction(stamp(parent.ts), "eyes");
  await page.reload();
  await expect(row.getByRole("button", { name: ":eyes: 1" })).toHaveAttribute(
    "aria-pressed",
    "false",
  );
  await row.getByRole("button", { name: ":eyes: 1" }).click();
  await expect(row.getByRole("button", { name: ":eyes: 2" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  const panel = await open(page);
  await expect(
    panel
      .locator(`[data-thread-ts="${stamp(parent.ts)}"]`)
      .getByRole("button", { name: ":eyes: 2" }),
  ).toHaveAttribute("aria-pressed", "true");
  await panel.getByLabel("Reply to thread").fill("Reaction reply");
  await panel.getByRole("button", { name: "Send now" }).click();
  const reply = panel
    .locator(".thread-message")
    .filter({ hasText: "Reaction reply" });
  await expect(reply).toBeVisible();
  await picker(reply, "eyes");
  await expect(reply.getByRole("button", { name: ":eyes: 1" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  if (process.env.F4_EVIDENCE) {
    await page.evaluate(() => document.fonts.ready);
    console.log(
      "desktop capture",
      await page.evaluate(() => ({
        width: innerWidth,
        height: innerHeight,
        dpr: devicePixelRatio,
        locale: navigator.language,
        fonts: document.fonts.status,
      })),
    );
    await page.screenshot({
      path: `${process.env.F4_EVIDENCE}/desktop-reply.png`,
    });
  }
  const rows = await world.reactionRows();
  const sqlReply = (await world.snapshot()).message.find(
    (m) => m.text === "Reaction reply",
  )!;
  const sdk = (await world.sdkReplies(stamp(parent.ts))).flat();
  expect(
    sdk
      .find((m) => m.ts === stamp(parent.ts))
      ?.reactions?.find((r) => r.name === "eyes"),
  ).toEqual({ name: "eyes", users: ["U0000BEN", "U0000ANA"], count: 2 });
  expect(
    rows
      .filter((r) => r.message_ts === sqlReply.ts && r.name === "eyes")
      .map((r) => r.user_id),
  ).toEqual(["U0000ANA"]);
  await page.reload();
  const panel2 = await open(page);
  const reply2 = panel2
    .locator(".thread-message")
    .filter({ hasText: "Reaction reply" });
  await expect(reply2.getByRole("button", { name: ":eyes: 1" })).toBeVisible();
  await reply2.getByRole("button", { name: ":eyes: 1" }).click();
  await expect(reply2.getByRole("button", { name: /:eyes:/ })).toHaveCount(0);
  const threadParent = panel2.locator(`[data-thread-ts="${stamp(parent.ts)}"]`);
  await threadParent.getByRole("button", { name: ":eyes: 2" }).click();
  await expect(row.getByRole("button", { name: ":eyes: 1" })).toHaveAttribute(
    "aria-pressed",
    "false",
  );
  await page.reload();
  await expect(row.getByRole("button", { name: ":eyes: 1" })).toHaveAttribute(
    "aria-pressed",
    "false",
  );
  const after = await world.reactionRows();
  expect(
    after.filter((r) => r.message_ts === sqlReply.ts && r.name === "eyes"),
  ).toEqual([]);
  expect(
    after
      .filter((r) => r.message_ts === parent.ts && r.name === "eyes")
      .map((r) => r.user_id),
  ).toEqual(["U0000BEN"]);
  const end = await world.snapshot();
  // Replying also moves the sender's read marker and follows the thread.
  const changed = [
    "reaction",
    "message",
    "draft",
    "read_marker",
    "thread_subscription",
  ];
  for (const key of Object.keys(initial))
    if (!changed.includes(key)) expect(end[key], key).toEqual(initial[key]);
  expect(await world.draftRows()).toEqual([
    {
      user_id: "U0000ANA",
      channel_id: "C0000GEN",
      thread_ts: stamp(parent.ts),
      text: "",
      blocks: null,
      revision: 2,
      updated_us: expect.any(Number),
    },
  ]);
});

test("uncertain committed write and confirmed refresh failure require read recovery; no retry", async ({
  page,
  world,
}) => {
  await page.goto("/");
  const row = page.locator(".message-row").filter({ hasText: parentText });
  let calls = 0;
  await page.route(
    "**/api/reactions.add",
    async (route) => {
      calls++;
      await route.fetch();
      await route.abort();
    },
    { times: 1 },
  );
  await picker(row, "eyes");
  await expect(row.getByRole("alert")).toContainText("outcome unknown");
  await expect(
    row.getByRole("button", { name: "Add reaction", includeHidden: true }),
  ).toBeDisabled();
  await row.getByRole("button", { name: "Refresh reaction" }).click();
  await expect(row.getByRole("button", { name: ":eyes: 1" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  expect(calls).toBe(1);
  await page.route(
    "**/ui/replies**",
    (route) => route.fulfill({ status: 503 }),
    { times: 1 },
  );
  await row.getByRole("button", { name: ":eyes: 1" }).click();
  await expect(row.getByRole("alert")).toContainText(
    "saved, but refresh failed",
  );
  await expect(row.getByRole("button", { name: ":eyes: 1" })).toBeDisabled();
  await row.getByRole("button", { name: "Refresh reaction" }).click();
  await expect(row.getByRole("button", { name: /:eyes:/ })).toHaveCount(0);
  const parent = (await world.snapshot()).message.find(
    (m) => m.text === parentText,
  )!;
  expect(
    (await world.reactionRows()).filter(
      (r) => r.message_ts === parent.ts && r.name === "eyes",
    ),
  ).toEqual([]);
});

test("picker keyboard escape, registry filter and narrow clamping", async ({
  page,
  world,
}) => {
  await world.addEmoji("custom_local");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  const row = page.locator(".message-row").filter({ hasText: parentText });
  await row.focus();
  const trigger = row.getByRole("button", { name: "Add reaction" });
  await trigger.focus();
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("dialog", { name: "Choose a reaction" });
  await expect(dialog.getByLabel("Search emoji")).toBeFocused();
  await dialog.getByLabel("Search emoji").fill("eyes");
  await expect(dialog.getByRole("option").first()).toHaveAccessibleName(
    ":eyes:",
  );
  const box = (await dialog.boundingBox())!;
  expect(box.x).toBeGreaterThanOrEqual(0);
  expect(box.x + box.width).toBeLessThanOrEqual(390);
  expect(box.y).toBeGreaterThanOrEqual(0);
  expect(box.y + box.height).toBeLessThanOrEqual(844);
  if (process.env.F4_EVIDENCE) {
    await page.evaluate(() => document.fonts.ready);
    console.log(
      "narrow capture",
      await page.evaluate(() => ({
        width: innerWidth,
        height: innerHeight,
        dpr: devicePixelRatio,
        locale: navigator.language,
        fonts: document.fonts.status,
      })),
    );
    await page.screenshot({
      path: `${process.env.F4_EVIDENCE}/narrow-picker.png`,
    });
  }
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(trigger).toBeFocused();
  await page.keyboard.press("Enter");
  await page.mouse.click(5, 5);
  await expect(dialog).toHaveCount(0);
  await row.focus();
  await trigger.focus();
  await page.keyboard.press("Enter");
  await dialog.getByLabel("Search emoji").fill("custom_");
  await expect(dialog.getByRole("option")).toHaveCount(1);
  await tabTo(page, dialog.getByRole("option", { name: ":custom_local:" }));
  await page.keyboard.press("Enter");
  await expect(
    row.getByRole("button", { name: ":custom_local: 1" }),
  ).toHaveAttribute("aria-pressed", "true");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
});

test("pending activation is guarded and rejection preserves state", async ({
  page,
  world,
}) => {
  await page.goto("/");
  const row = page.locator(".message-row").filter({ hasText: parentText });
  let release!: () => void;
  let arrived!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  const received = new Promise<void>((resolve) => {
    arrived = resolve;
  });
  let writes = 0;
  await page.route("**/api/reactions.add", async (route) => {
    writes++;
    arrived();
    await held;
    await route.fulfill({ json: { ok: false, error: "invalid_name" } });
  });
  try {
    await picker(row, "eyes");
    await received;
    await expect(row.getByRole("status")).toContainText("Updating");
    await row
      .getByRole("button", { name: "Add reaction", includeHidden: true })
      .dispatchEvent("click");
    release();
    await expect(row.getByRole("alert")).toContainText("invalid_name");
    expect(writes).toBe(1);
    expect(
      (await world.reactionRows()).filter((r) => r.name === "eyes"),
    ).toEqual([]);
  } finally {
    release();
  }
});

test("stale held thread read cannot undo confirmed parent reaction", async ({
  page,
}) => {
  await page.goto("/");
  const row = page.locator(".message-row").filter({ hasText: parentText });
  let release!: () => void;
  let arrived!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  const received = new Promise<void>((resolve) => {
    arrived = resolve;
  });
  await page.route(
    "**/ui/replies**",
    async (route) => {
      const response = await route.fetch();
      arrived();
      await held;
      await route.fulfill({ response }).catch(() => {});
    },
    { times: 1 },
  );
  try {
    const panel = await open(page);
    await received;
    await picker(row, "eyes");
    await expect(row.getByRole("button", { name: ":eyes: 1" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    release();
    await expect(panel.getByText(parentText)).toBeVisible();
    await expect(
      panel.getByRole("button", { name: ":eyes: 1" }),
    ).toHaveAttribute("aria-pressed", "true");
    await expect(row.getByRole("button", { name: ":eyes: 1" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  } finally {
    release();
  }
});

test("fresh thread and channel reads update confirmed reaction state", async ({
  page,
  world,
}) => {
  const parent = (await world.snapshot()).message.find(
    (m) => m.text === parentText,
  )!;
  await page.goto("/");
  const row = page.locator(".message-row").filter({ hasText: parentText });
  await picker(row, "eyes");
  await expect(row.getByRole("button", { name: ":eyes: 1" })).toBeVisible();
  await world.sdkAddReaction(stamp(parent.ts), "eyes");
  const panel = await open(page);
  await expect(panel.getByRole("button", { name: ":eyes: 2" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await expect(row.getByRole("button", { name: ":eyes: 2" })).toBeVisible();
  await page.getByRole("link", { name: "#engineering", exact: true }).click();
  await page.getByRole("link", { name: "#general", exact: true }).click();
  await expect(row.getByRole("button", { name: ":eyes: 2" })).toBeVisible();
});

test("late write after channel switch stays scoped", async ({
  page,
  world,
}) => {
  await page.goto("/");
  const row = page.locator(".message-row").filter({ hasText: parentText });
  let release!: () => void;
  let arrived!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  const received = new Promise<void>((resolve) => {
    arrived = resolve;
  });
  await page.route(
    "**/api/reactions.add",
    async (route) => {
      const response = await route.fetch();
      arrived();
      await held;
      await route.fulfill({ response }).catch(() => {});
    },
    { times: 1 },
  );
  try {
    await picker(row, "eyes");
    await received;
    await page.getByRole("link", { name: "#engineering", exact: true }).click();
    await expect(page.getByText("Deploy 412 finished")).toBeVisible();
    await expect(
      page.locator(".message-row").getByRole("button", { name: ":eyes: 1" }),
    ).toHaveCount(0);
    await page.getByRole("link", { name: "#general", exact: true }).click();
    await expect(row.getByRole("status")).toContainText("Updating reaction");
    await expect(row.getByRole("button", { name: ":eyes: 1" })).toBeDisabled();
    release();
    await expect(row.getByRole("button", { name: ":eyes: 1" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    const parent = (await world.snapshot()).message.find(
      (m) => m.text === parentText,
    )!;
    expect(
      (await world.reactionRows()).filter(
        (r) => r.message_ts === parent.ts && r.name === "eyes",
      ),
    ).toHaveLength(1);
  } finally {
    release();
  }
});

test("late reply reaction stays with its original thread", async ({ page }) => {
  await page.goto("/");
  const panel = await open(page);
  await panel.getByLabel("Reply to thread").fill("Delayed reaction reply");
  await panel.getByRole("button", { name: "Send now" }).click();
  const reply = panel
    .locator(".thread-message")
    .filter({ hasText: "Delayed reaction reply" });
  await expect(reply).toBeVisible();
  let release!: () => void;
  let arrived!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  const received = new Promise<void>((resolve) => {
    arrived = resolve;
  });
  await page.route(
    "**/api/reactions.add",
    async (route) => {
      const response = await route.fetch();
      arrived();
      await held;
      await route.fulfill({ response }).catch(() => {});
    },
    { times: 1 },
  );
  try {
    await picker(reply, "eyes");
    await received;
    await panel.getByRole("button", { name: "Close thread" }).click();
    const other = await open(page, "Welcome to Chatter!");
    await expect(
      other.getByText("Welcome to Chatter! Say hi in this channel."),
    ).toBeVisible();
    release();
    await expect(other.getByRole("button", { name: ":eyes: 1" })).toHaveCount(
      0,
    );
    await other.getByRole("button", { name: "Close thread" }).click();
    const original = await open(page);
    await expect(
      original
        .locator(".thread-message")
        .filter({ hasText: "Delayed reaction reply" })
        .getByRole("button", { name: ":eyes: 1" }),
    ).toHaveAttribute("aria-pressed", "true");
  } finally {
    release();
  }
});

test("picker search labels stay associated across keyboard-opened instances", async ({
  page,
}) => {
  await page.goto("/");
  for (const text of [parentText, "Welcome to Chatter!"]) {
    const row = page.locator(".message-row").filter({ hasText: text });
    await row.focus();
    const trigger = row.getByRole("button", { name: "Add reaction" });
    await trigger.focus();
    await trigger.press("Enter");
  }
  const dialogs = page.getByRole("dialog", { name: "Choose a reaction" });
  await expect(
    dialogs.last().getByRole("textbox", { name: "Search emoji", exact: true }),
  ).toBeFocused();
  await expect(dialogs).toHaveCount(2);
  for (const dialog of await dialogs.all())
    await expect(
      dialog.getByRole("textbox", { name: "Search emoji", exact: true }),
    ).toHaveCount(1);
  const ids = await dialogs
    .locator("[id]")
    .evaluateAll((elements) => elements.map((element) => element.id));
  expect(new Set(ids).size).toBe(ids.length);
});

test("older history to reply to reaction and reload", async ({
  page,
  world,
}) => {
  await world.addHistory(105);
  await page.goto("/");
  const timeline = page.getByRole("region", { name: "Messages in #general" });
  await expect(page.getByText("History fixture 104")).toBeVisible();
  await timeline.evaluate((node) => {
    node.scrollTop = 0;
  });
  await timeline.hover();
  await page.mouse.wheel(0, -1000);
  const row = page
    .locator(".message-row")
    .filter({ hasText: "History fixture 000" });
  await expect(row).toBeVisible();
  const panel = await open(page, "History fixture 000");
  await panel.getByLabel("Reply to thread").fill("Older parent reply");
  await panel.getByRole("button", { name: "Send now" }).click();
  const reply = panel
    .locator(".thread-message")
    .filter({ hasText: "Older parent reply" });
  await expect(reply).toBeVisible();
  await picker(reply, "tada");
  await expect(reply.getByRole("button", { name: ":tada: 1" })).toBeVisible();
  await page.reload();
  await expect(page.getByText("History fixture 104")).toBeVisible();
  await timeline.evaluate((node) => {
    node.scrollTop = 0;
  });
  await timeline.hover();
  await page.mouse.wheel(0, -1000);
  await expect(row).toBeVisible();
  const reopened = await open(page, "History fixture 000");
  await expect(
    reopened
      .locator(".thread-message")
      .filter({ hasText: "Older parent reply" })
      .getByRole("button", { name: ":tada: 1" }),
  ).toBeVisible();
});
