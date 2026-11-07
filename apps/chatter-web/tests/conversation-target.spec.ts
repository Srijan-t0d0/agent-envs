import { test, expect } from "./world";

test("channel target keeps draft, previews read-only, sends once to exact channel and reloads", async ({
  page,
  world,
}) => {
  await page.goto("/");
  await page.getByRole("button", { name: "New message", exact: true }).click();
  await page
    .getByLabel("Message (select a recipient first)")
    .fill("Picker channel message");
  const input = page.getByRole("combobox", { name: "To:" });
  await input.fill("#general");
  await input.press("Enter");
  await expect(
    page.getByRole("button", { name: "Remove #general" }),
  ).toBeVisible();
  const editor = page.getByLabel("Message #general");
  await expect(editor).toHaveValue("Picker channel message");
  await expect(editor).toBeEnabled();
  await expect(
    page.getByRole("button", { name: "Reply in thread" }),
  ).toHaveCount(0);
  await editor.press("Enter");
  await expect
    .poll(() => new URL(page.url()).searchParams.get("channel"))
    .toBe("C0000GEN");
  await expect(
    page.getByText("Picker channel message", { exact: true }),
  ).toBeVisible();
  expect(
    (await world.snapshot()).message
      .filter((m) => m.text === "Picker channel message")
      .map((m) => m.channel_id),
  ).toEqual(["C0000GEN"]);
  await page.reload();
  await expect(
    page.getByText("Picker channel message", { exact: true }),
  ).toBeVisible();
});

test("send while recipient preview is pending preserves draft and ignores the late preview", async ({
  page,
  world,
}) => {
  await page.goto("/");
  let release!: () => void;
  let reached!: () => void;
  let finished!: () => void;
  const gate = new Promise<void>((resolve) => (release = resolve));
  const waiting = new Promise<void>((resolve) => (reached = resolve));
  const settled = new Promise<void>((resolve) => (finished = resolve));
  let emptyHistory = 0;
  page.on("request", (request) => {
    const url = new URL(request.url());
    if (
      (url.pathname === "/ui/history" ||
        url.pathname === "/api/conversations.history") &&
      !url.searchParams.get("channel")
    )
      emptyHistory++;
  });
  await page.route("**/api/conversations.open", async (route) => {
    const body = route.request().postDataJSON();
    if (body.prevent_creation && body.users.split(",").length === 2) {
      const response = await route.fetch();
      reached();
      await gate;
      await route.fulfill({ response });
      finished();
    } else await route.continue();
  });
  await page.getByRole("button", { name: "New message", exact: true }).click();
  await page
    .getByLabel("Message (select a recipient first)")
    .fill("Pending preview draft");
  const input = page.getByRole("combobox", { name: "To:" });
  await input.fill("Ben");
  await page.getByRole("option", { name: "Ben Okafor", exact: true }).click();
  await input.fill("Cho");
  await page.getByRole("option", { name: "Cho Min-jun", exact: true }).click();
  await waiting;
  await expect(page.getByLabel("Name this group DM (optional)")).toHaveCount(0);
  const editor = page.getByLabel("Message Ben Okafor, Cho Min-jun");
  await expect(editor).toHaveValue("Pending preview draft");
  await editor.press("Enter");
  await expect
    .poll(() => new URL(page.url()).searchParams.get("channel"))
    .toMatch(/^G/);
  const id = new URL(page.url()).searchParams.get("channel");
  release();
  await settled;
  await expect(
    page.getByText("Pending preview draft", { exact: true }),
  ).toBeVisible();
  const snapshot = await world.snapshot();
  expect(
    snapshot.message
      .filter((m) => m.text === "Pending preview draft")
      .map((m) => m.channel_id),
  ).toEqual([id]);
  expect(
    (await world.memberRows())
      .filter((m) => m.channel_id === id)
      .map((m) => m.user_id)
      .sort(),
  ).toEqual(["U0000ANA", "U0000BEN", "U0000CHO"]);
  expect(emptyHistory).toBe(0);
  await page.reload();
  await expect(
    page.getByText("Pending preview draft", { exact: true }),
  ).toBeVisible();
  await expect(page.getByLabel("Message Ben Okafor, Cho Min-jun")).toHaveValue(
    "",
  );
  expect(new URL(page.url()).searchParams.get("channel")).toBe(id);
});

test("existing group target previews and posts without opening or changing membership", async ({
  page,
  world,
}) => {
  await page.goto("/");
  await page.getByRole("button", { name: "New message", exact: true }).click();
  const input = page.getByRole("combobox", { name: "To:" });
  await input.fill("Ben");
  await page.getByRole("option", { name: "Ben Okafor", exact: true }).click();
  await input.fill("Cho");
  await page.getByRole("option", { name: "Cho Min-jun", exact: true }).click();
  const editor = page.locator(".composer textarea");
  await expect(editor).toBeEnabled();
  await editor.fill("Group seed");
  await editor.press("Enter");
  await expect(page.getByText("Group seed", { exact: true })).toBeVisible();
  await expect
    .poll(() => new URL(page.url()).searchParams.get("channel"))
    .toMatch(/^G/);
  const id = new URL(page.url()).searchParams.get("channel");
  const before = await world.snapshot();
  await page.getByRole("button", { name: "New message", exact: true }).click();
  await page
    .getByRole("option", { name: /Conversation: .*Ben Okafor.*Cho Min-jun/ })
    .click();
  await expect(page.getByText("Group seed", { exact: true })).toBeVisible();
  expect((await world.snapshot()).channel).toBe(before.channel);
  expect((await world.snapshot()).member).toBe(before.member);
  let opens = 0;
  await page.route("**/api/conversations.open", async (route) => {
    opens++;
    await route.continue();
  });
  const groupEditor = page.locator(".composer textarea");
  await groupEditor.fill("Existing group message");
  await groupEditor.press("Enter");
  await expect(
    page.getByText("Existing group message", { exact: true }),
  ).toBeVisible();
  await expect
    .poll(() => new URL(page.url()).searchParams.get("channel"))
    .toBe(id);
  const after = await world.snapshot();
  expect(after.channel).toBe(before.channel);
  expect(after.member).toBe(before.member);
  expect(
    after.message
      .filter((m) => m.text === "Existing group message")
      .map((m) => m.channel_id),
  ).toEqual([id]);
  expect(opens).toBe(0);
});
