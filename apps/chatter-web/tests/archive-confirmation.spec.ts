import { test, expect } from "./world";
import type { Page } from "@playwright/test";

async function openTestChannel(page: Page) {
  await page.goto("/");
  await page.getByRole("button", { name: "Add channels" }).click();
  await page.getByRole("button", { name: "Create channel" }).click();
  await page.getByLabel("Channel name").fill("archive-test");
  await page.getByRole("button", { name: "Next" }).click();
  await page.getByRole("button", { name: "Create", exact: true }).click();
  await page.getByRole("button", { name: "Details for archive-test" }).click();
  await page.getByRole("tab", { name: "Settings" }).click();
}

test("archive requires confirmation, supports keyboard cancellation and dispatches once", async ({
  page,
  world,
}) => {
  await openTestChannel(page);
  const details = page.getByRole("dialog");
  const archive = details.getByRole("button", {
    name: "Archive channel",
    exact: true,
  });
  let calls = 0;
  let release!: () => void;
  let observed!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  const started = new Promise<void>((resolve) => {
    observed = resolve;
  });
  await page.route("**/api/conversations.archive", async (route) => {
    calls++;
    const response = await route.fetch();
    observed();
    await held;
    await route.fulfill({ response });
  });
  const before = await world.snapshot();
  await archive.click();
  let confirmation = page.getByRole("alertdialog", {
    name: "Archive this channel?",
  });
  await expect(confirmation).toContainText("#archive-test");
  await expect(
    confirmation.getByRole("button", { name: "Cancel" }),
  ).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(confirmation).toBeHidden();
  await expect(archive).toBeFocused();
  await archive.click();
  await confirmation.getByRole("button", { name: "Cancel" }).click();
  expect(calls).toBe(0);
  expect((await world.snapshot()).channel).toEqual(before.channel);
  await archive.click();
  confirmation = page.getByRole("alertdialog");
  await page.keyboard.press("Tab");
  await expect(
    confirmation.getByRole("button", { name: "Archive Channel" }),
  ).toBeFocused();
  await page.keyboard.press("Enter");
  await started;
  await expect(
    confirmation.getByRole("button", { name: "Archiving…" }),
  ).toBeDisabled();
  await page.keyboard.press("Escape");
  await expect(confirmation).toBeVisible();
  release();
  await expect(confirmation).toBeHidden();
  expect(calls).toBe(1);
  expect((await world.snapshot()).channel).not.toEqual(before.channel);
});

test("unknown archive outcome blocks another write until reload", async ({
  page,
  world,
}) => {
  await openTestChannel(page);
  const before = await world.snapshot();
  let calls = 0;
  await page.route("**/api/conversations.archive", async (route) => {
    calls++;
    await route.fetch();
    await route.abort();
  });
  await page
    .getByRole("button", { name: "Archive channel", exact: true })
    .click();
  const confirmation = page.getByRole("alertdialog");
  await confirmation.getByRole("button", { name: "Archive Channel" }).click();
  await expect(
    confirmation.getByRole("button", { name: "Archive Channel" }),
  ).toBeDisabled();
  expect(calls).toBe(1);
  expect((await world.snapshot()).channel).not.toEqual(before.channel);
  await confirmation.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByText("Action outcome unknown.").first()).toBeVisible();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Reload", exact: true })
    .click();
  await expect(
    page.getByRole("button", { name: "Details for archive-test" }),
  ).toBeVisible();
  expect(calls).toBe(1);
});
