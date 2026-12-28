import { test, expect } from "./world";
import { nameOpenDraft } from "./steps";

async function composeExistingGroup(page: import("@playwright/test").Page) {
  await page.goto("/");
  await page.getByRole("button", { name: "New message", exact: true }).click();
  const to = page.getByRole("combobox", { name: "To:" });
  await to.fill("Ben");
  await page.getByRole("option", { name: "Ben Okafor" }).click();
  await to.fill("Cho");
  await page.getByRole("option", { name: "Cho Min-jun" }).click();
  const initial = page.getByLabel("Message Ben Okafor, Cho Min-jun");
  await initial.fill("Safety fixture");
  await initial.press("Enter");
  await expect(page.getByText("Safety fixture")).toBeVisible();
  await expect
    .poll(() => new URL(page.url()).searchParams.get("channel"))
    .toMatch(/^G/);
  const channel = new URL(page.url()).searchParams.get("channel");
  await page.getByRole("button", { name: "New message", exact: true }).click();
  await to.fill("Ben Okafor, Cho");
  await page
    .getByRole("option", {
      name: "Conversation: Ben Okafor, Cho Min-jun",
      exact: true,
    })
    .click();
  await nameOpenDraft(page, "Safety group");
  const editor = page.getByLabel("Message Ben Okafor, Cho Min-jun");
  await editor.fill("Existing group draft");
  return { editor, channel };
}

test("concurrent rename rejects stale edit without posting", async ({
  page,
  world,
}) => {
  const { editor, channel } = await composeExistingGroup(page);
  const response = await page.request.post("/ui/group-name", {
    data: { channel, name: "Concurrent name" },
  });
  expect((await response.json()).ok).toBe(true);
  await editor.press("Enter");
  await expect(page.getByText(/Send rejected: name_changed/)).toBeVisible();
  await expect(editor).toHaveText("Existing group draft");
  expect(
    (await world.snapshot()).message.filter(
      (m) => m.text === "Existing group draft",
    ),
  ).toHaveLength(0);
  await page.reload();
  await expect(
    page.getByRole("link", { name: "Concurrent name" }),
  ).toBeVisible();
});

test("details rename rejects a concurrent change without overwriting it", async ({
  page,
}) => {
  const { editor, channel } = await composeExistingGroup(page);
  await editor.press("Enter");
  await expect(page.getByRole("link", { name: "Safety group" })).toBeVisible();
  await page.getByRole("button", { name: "Details for Safety group" }).click();
  await page.getByRole("button", { name: "Edit conversation name" }).click();
  await page
    .getByLabel("Conversation name", { exact: true })
    .fill("Stale details edit");
  const response = await page.request.post("/ui/group-name", {
    data: { channel, name: "Concurrent details name" },
  });
  expect((await response.json()).ok).toBe(true);
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(
    page.getByText(/Action rejected: name_changed/).last(),
  ).toBeVisible();
  await expect(
    page.getByLabel("Conversation name", { exact: true }),
  ).toHaveValue("Stale details edit");
  await page.reload();
  await expect(
    page.getByRole("link", { name: "Concurrent details name" }),
  ).toBeVisible();
});

test("lost atomic response locks retries and retains draft", async ({
  page,
  world,
}) => {
  const { editor } = await composeExistingGroup(page);
  let sends = 0;
  await page.route("**/ui/compose-send", async (route) => {
    sends++;
    await route.fetch();
    await route.abort();
  });
  await editor.press("Enter");
  await expect(page.getByText(/Send outcome unknown/)).toBeVisible();
  await expect(editor).toHaveText("Existing group draft");
  await editor.press("Enter");
  expect(sends).toBe(1);
  expect(
    (await world.snapshot()).message.filter(
      (m) => m.text === "Existing group draft",
    ),
  ).toHaveLength(1);
});

test("delayed atomic send cannot navigate away from a later selection", async ({
  page,
}) => {
  const { editor } = await composeExistingGroup(page);
  let release!: () => void;
  let reached!: () => void;
  const waiting = new Promise<void>((resolve) => (reached = resolve));
  const gate = new Promise<void>((resolve) => (release = resolve));
  await page.route("**/ui/compose-send", async (route) => {
    reached();
    await gate;
    await route.continue();
  });
  await editor.press("Enter");
  await waiting;
  await page.getByRole("link", { name: "#general" }).click();
  release();
  await expect(
    page.getByRole("button", { name: "Details for general" }),
  ).toBeVisible();
  await expect(page.getByRole("link", { name: "Safety group" })).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Details for general" }),
  ).toBeVisible();
});
