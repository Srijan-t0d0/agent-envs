import { test, expect } from "./world";
import type { Page } from "@playwright/test";

async function saved(
  page: Page,
  text: string,
  thread = "",
  channel = "C0000GEN",
) {
  await expect
    .poll(async () => {
      const response = await page.request.get(
        `/ui/draft?${new URLSearchParams({ channel, thread_ts: thread })}`,
      );
      const body = await response.json();
      return body.draft?.text;
    })
    .toBe(text);
}

test("channel draft survives reload, list/open/discard do not post", async ({
  page,
  world,
}) => {
  await page.goto("/");
  const before = await world.snapshot();
  await page
    .getByLabel("Message #general")
    .fill("Durable channel draft\nsecond line");
  await saved(page, "Durable channel draft\nsecond line");
  await page.reload();
  await expect(page.getByLabel("Message #general")).toHaveText(
    "Durable channel draft\nsecond line",
    { useInnerText: true },
  );
  await page
    .getByRole("button", { name: "Drafts & sent", exact: true })
    .click();
  await expect(
    page.getByRole("list", { name: "Drafts", exact: true }),
  ).toContainText("Durable channel draft");
  await page
    .getByRole("button", { name: /#general Durable channel draft/ })
    .click();
  await expect(page.getByLabel("Message #general")).toHaveText(
    "Durable channel draft\nsecond line",
    { useInnerText: true },
  );
  await page
    .getByRole("button", { name: "Drafts & sent", exact: true })
    .click();
  await page
    .getByRole("listitem")
    .filter({ hasText: "Durable channel draft" })
    .getByRole("button", { name: "Delete draft" })
    .click();
  await page
    .getByRole("alertdialog")
    .getByRole("button", { name: "Cancel" })
    .click();
  await saved(page, "Durable channel draft\nsecond line");
  await page
    .getByRole("listitem")
    .filter({ hasText: "Durable channel draft" })
    .getByRole("button", { name: "Delete draft" })
    .click();
  await page
    .getByRole("alertdialog")
    .getByRole("button", { name: "Delete Draft" })
    .click();
  await saved(page, "");
  await page.reload();
  await expect(page.getByText("No drafts.", { exact: false })).toBeVisible();
  expect((await world.snapshot()).message).toEqual(before.message);
});

test("thread draft survives reload and opens its parent from draft list", async ({
  page,
  world,
}) => {
  await page.goto("/");
  const before = await world.snapshot();
  const parent = page.locator('[data-message-ts="1793444400.000200"]');
  await parent.hover();
  await parent.getByRole("button", { name: "Reply in thread" }).click();
  await page.getByLabel("Reply to thread").fill("Durable thread draft");
  await saved(page, "Durable thread draft", "1793444400.000200");
  await page.reload();
  await page
    .getByRole("button", { name: "Drafts & sent", exact: true })
    .click();
  await page
    .getByRole("button", { name: /#general · Thread Durable thread draft/ })
    .click();
  await expect(page.getByLabel("Reply to thread")).toHaveText(
    "Durable thread draft",
  );
  expect((await world.snapshot()).message).toEqual(before.message);
});

test("confirmed send clears only that draft and reload never resends", async ({
  page,
  world,
}) => {
  await page.goto("/");
  const before = await world.snapshot();
  await page.getByLabel("Message #general").fill("Send persisted draft once");
  await saved(page, "Send persisted draft once");
  await page.getByRole("button", { name: "Send now", exact: true }).click();
  await expect(page.getByLabel("Message #general")).toHaveText("");
  await saved(page, "");
  await page.reload();
  await expect(page.getByLabel("Message #general")).toHaveText("");
  expect(
    (await world.snapshot()).message.filter(
      (row) => row.text === "Send persisted draft once",
    ),
  ).toHaveLength(1);
  expect((await world.snapshot()).message).toHaveLength(
    before.message.length + 1,
  );
});

test("another session's draft is not overwritten and recovery is explicit", async ({
  page,
  context,
  world,
}) => {
  await page.goto("/");
  const before = await world.snapshot();
  const other = await context.newPage();
  await other.goto("/");
  await expect(other.getByLabel("Message #general")).toBeVisible();
  await page.getByLabel("Message #general").fill("First session draft");
  await saved(page, "First session draft");
  await other.getByLabel("Message #general").fill("Second session draft");
  await expect(other.getByRole("alert")).toContainText(
    "changed in another session",
  );
  await expect(other.getByLabel("Message #general")).toHaveText(
    "Second session draft",
  );
  await saved(page, "First session draft");
  await other
    .getByRole("button", {
      name: "Replace saved draft with my text",
      exact: true,
    })
    .click();
  await saved(other, "Second session draft");
  await page.reload();
  await expect(page.getByLabel("Message #general")).toHaveText(
    "Second session draft",
  );
  expect((await world.snapshot()).message).toEqual(before.message);
});

test("late recovery never overwrites typing made while it was loading", async ({
  page,
  world,
}) => {
  await page.goto("/");
  const before = await world.snapshot();
  await page.getByLabel("Message #general").fill("Original saved draft");
  await saved(page, "Original saved draft");
  const response = await page.request.post("/ui/draft", {
    data: {
      channel: "C0000GEN",
      thread_ts: "",
      text: "Other session draft",
      revision: 1,
    },
  });
  expect((await response.json()).ok).toBe(true);
  await page.getByLabel("Message #general").fill("Local conflicted draft");
  await expect(page.getByRole("alert")).toContainText(
    "changed in another session",
  );
  let arrived!: () => void;
  let release!: () => void;
  const received = new Promise<void>((resolve) => {
    arrived = resolve;
  });
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route("**/ui/draft?**", async (route) => {
    const result = await route.fetch();
    arrived();
    await held;
    await route.fulfill({ response: result });
  });
  try {
    await page
      .getByRole("button", { name: "Use saved draft", exact: true })
      .click();
    await received;
    await page
      .getByLabel("Message #general")
      .fill("New typing during recovery");
    release();
    await expect(page.getByRole("alert")).toContainText(
      "edited while recovering",
    );
    await expect(page.getByLabel("Message #general")).toHaveText(
      "New typing during recovery",
    );
    await page.unroute("**/ui/draft?**");
    await page
      .getByRole("button", {
        name: "Replace saved draft with my text",
        exact: true,
      })
      .click();
    await saved(page, "New typing during recovery");
    expect((await world.snapshot()).message).toEqual(before.message);
  } finally {
    release();
  }
});

test("existing direct message draft reloads without posting", async ({
  page,
  world,
}) => {
  await page.goto("/");
  const opened = await page.request.post("/api/conversations.open", {
    data: { users: "U0000BEN" },
  });
  const body = await opened.json();
  expect(body.ok).toBe(true);
  const before = await world.snapshot();
  await page.goto(`/?channel=${body.channel.id}`);
  const editor = page.getByRole("textbox", {
    name: "Message Ben Okafor",
    exact: true,
  });
  await editor.fill("Durable DM draft");
  await saved(page, "Durable DM draft", "", body.channel.id);
  await page.reload();
  await expect(editor).toHaveText("Durable DM draft");
  expect((await world.snapshot()).message).toEqual(before.message);
});

test("lost save response is not retried and local text stays recoverable", async ({
  page,
  world,
}) => {
  await page.goto("/");
  const before = await world.snapshot();
  let writes = 0;
  await page.route("**/ui/draft", async (route) => {
    writes++;
    await route.fetch();
    await route.abort("connectionfailed");
  });
  await page.getByLabel("Message #general").fill("Unknown save response");
  await expect(page.getByRole("alert")).toContainText(
    "Draft save not confirmed",
  );
  await expect(page.getByLabel("Message #general")).toHaveText(
    "Unknown save response",
  );
  await page.getByLabel("Message #general").fill("Further local editing");
  expect(writes).toBe(1);
  await page.unroute("**/ui/draft");
  await page
    .getByRole("button", { name: "Use saved draft", exact: true })
    .click();
  await expect(page.getByLabel("Message #general")).toHaveText(
    "Unknown save response",
  );
  expect((await world.snapshot()).message).toEqual(before.message);
});
