import { test, expect } from "./world";
import { unsentDraftRow } from "./steps";

test("channel tabs support keyboard navigation and announce member search", async ({
  page,
}) => {
  await page.goto("/?channel=C0000LDS");
  let release!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route("**/api/conversations.members?*", async (route) => {
    await held;
    await route.continue();
  });
  await page.getByRole("button", { name: "Details for leads" }).click();
  await expect(page.getByRole("dialog").getByRole("status")).toHaveText(
    "Loading details…",
  );
  release();
  const about = page.getByRole("tab", { name: "About" });
  const members = page.getByRole("tab", { name: /^Members/ });
  const settings = page.getByRole("tab", { name: "Settings" });
  await expect(about).toHaveAttribute("aria-selected", "true");
  await about.focus();
  await page.keyboard.press("ArrowRight");
  await expect(members).toBeFocused();
  await expect(members).toHaveAttribute("aria-selected", "true");
  await expect(page.getByRole("tabpanel")).toHaveAttribute(
    "aria-labelledby",
    (await members.getAttribute("id")) as string,
  );
  await page.getByLabel("Find people").fill("nobody matches this");
  await expect(page.getByRole("dialog").getByRole("status")).toHaveText(
    "No people found.",
  );
  await members.focus();
  await page.keyboard.press("End");
  await expect(settings).toBeFocused();
  await expect(
    page.getByRole("button", { name: "Archive channel", exact: true }),
  ).toBeVisible();
  await page.keyboard.press("ArrowRight");
  await expect(about).toBeFocused();
  await page.keyboard.press("Home");
  await expect(about).toBeFocused();
});

test("group details split people and apps and persist topic", async ({
  page,
  world,
}) => {
  await page.goto("/");
  await page.getByRole("button", { name: "New message", exact: true }).click();
  const to = page.getByRole("combobox", { name: "To:" });
  await to.fill("Ben");
  await page.getByRole("option", { name: "Ben Okafor" }).click();
  await to.fill("Ops Bot");
  await page.getByRole("option", { name: "Ops Bot" }).click();
  const editor = page.getByLabel("Message Ben Okafor, Ops Bot");
  await editor.fill("Mixed group");
  await editor.press("Enter");
  await expect(page.getByText("Mixed group")).toBeVisible();
  const beforeProfile = await world.snapshot();
  const mention = page.getByRole("button", { name: "@Ops Bot" });
  await expect(mention).toBeVisible();
  await mention.click();
  await expect(
    page.getByRole("heading", { name: "Ops Bot", exact: true }),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(mention).toBeFocused();
  expect(await world.snapshot()).toEqual(beforeProfile);
  await page
    .getByRole("button", { name: /Details for Ben Okafor, Ops Bot/ })
    .click();
  const nameCard = page
    .locator(".details-content > .detail-section")
    .filter({ hasText: "Conversation name" });
  const topicCard = page
    .locator(".details-content > .detail-section")
    .filter({ hasText: "Topic" });
  await expect(nameCard).toBeVisible();
  await expect(topicCard).toBeVisible();
  await expect(nameCard.getByText("Topic", { exact: true })).toHaveCount(0);
  await expect(page.getByText("Created by", { exact: true })).toHaveCount(0);
  await expect(page.getByText(/^Channel ID:/)).toBeVisible();
  const members = page.getByRole("tab", { name: "Members 2" });
  await expect(members).toBeVisible();
  await members.click();
  await expect(
    page.getByRole("button", { name: "Ops Bot", exact: true }),
  ).toHaveCount(0);
  await members.press("ArrowRight");
  const apps = page.getByRole("tab", { name: "Agents & apps 1" });
  await expect(apps).toBeFocused();
  await page.getByRole("button", { name: "Ops Bot", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Ops Bot", exact: true }),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(
    page.getByRole("button", { name: "Ops Bot", exact: true }),
  ).toBeFocused();
  await page.getByRole("tab", { name: "About" }).click();
  await page.getByRole("button", { name: "Edit Topic" }).click();
  await page.getByLabel("Topic", { exact: true }).fill("Discarded topic");
  await page.getByRole("button", { name: "Cancel", exact: true }).click();
  await expect(page.getByText("Add a topic", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Edit Topic" }).click();
  await page.getByLabel("Topic", { exact: true }).fill("Group plans");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(
    page.getByText("Group plans", { exact: true }).first(),
  ).toBeVisible();
  await page.getByRole("button", { name: "Close details" }).click();
  await expect(page.getByText(/set the topic to “Group plans”/)).toBeVisible();
  await page.reload();
  await expect(page.getByText(/set the topic to “Group plans”/)).toBeVisible();
  await expect(page.getByText("Group plans", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: /Details for Ben Okafor/ }).click();
  await page.getByRole("button", { name: "Edit Topic" }).click();
  await page.getByLabel("Topic", { exact: true }).fill("");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByText("Add a topic", { exact: true })).toBeVisible();
});

test("group intro lists all other participants and opens their read-only profiles", async ({
  page,
  world,
}) => {
  await page.goto("/");
  const before = await world.snapshot();
  await page.getByRole("button", { name: "New message", exact: true }).click();
  const to = page.getByRole("combobox", { name: "To:" });
  for (const name of ["Ben Okafor", "Cho Min-jun", "Dia Kapoor"]) {
    await to.fill(name);
    await page.getByRole("option", { name, exact: true }).click();
  }
  const draftId = new URL(page.url()).searchParams.get("compose")!;
  await expect
    .poll(() => world.composeDraftRows())
    .toEqual([unsentDraftRow(draftId, ["U0000BEN", "U0000CHO", "U0000DIA"])]);
  const afterSelection = await world.snapshot();
  expect(afterSelection).toEqual({
    ...before,
    composedraft: afterSelection.composedraft,
  });
  const intro = page.locator(".group-intro");
  await expect(intro).toContainText(
    "@Ben Okafor, @Cho Min-jun and @Dia Kapoor.",
  );
  await expect(intro.locator(".group-intro-avatars > *")).toHaveCount(3);
  await expect(intro.getByRole("heading")).toHaveCount(0);
  await intro.getByRole("button", { name: "@Dia Kapoor" }).click();
  await expect(
    page.getByRole("heading", { name: "Dia Kapoor", exact: true }),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(
    intro.getByRole("button", { name: "@Dia Kapoor" }),
  ).toBeFocused();
  expect(await world.snapshot()).toEqual(afterSelection);
});

test("group details do not expose channel settings", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "New message", exact: true }).click();
  await page.getByRole("combobox", { name: "To:" }).fill("Ben");
  await page.getByRole("option", { name: "Ben Okafor" }).click();
  await page.getByRole("combobox", { name: "To:" }).fill("Cho");
  await page.getByRole("option", { name: "Cho Min-jun" }).click();
  await page
    .getByLabel("Message Ben Okafor, Cho Min-jun")
    .fill("Group details");
  await page.getByLabel("Message Ben Okafor, Cho Min-jun").press("Enter");
  await page.getByRole("link", { name: "Ben Okafor, Cho Min-jun" }).click();
  await page.getByRole("button", { name: /Details for/ }).click();
  await page.getByRole("tab", { name: "Settings" }).click();
  const settings = page.getByRole("tabpanel", { name: "Settings" });
  await expect(settings.getByText("Huddles", { exact: true })).toBeVisible();
  for (const name of [/Archive channel/, /Delete this channel/, /private/])
    await expect(settings.getByRole("button", { name })).toHaveCount(0);
  // Adding people starts another conversation; it never opens the channel invite.
  await page.getByRole("tab", { name: /^Members/ }).click();
  await page.getByRole("button", { name: "Add people", exact: true }).click();
  await expect(
    page.getByRole("dialog", { name: "Add people to this conversation" }),
  ).toBeVisible();
  await expect(
    page.getByRole("dialog", { name: "Add people to channel" }),
  ).toHaveCount(0);
});
