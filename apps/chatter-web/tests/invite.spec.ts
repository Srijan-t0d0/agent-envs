import { test, expect } from "./world";
import type { Page } from "@playwright/test";

async function openInvite(page: Page) {
  await page.goto("/");
  await page.getByRole("button", { name: "Add channels" }).click();
  await page.getByRole("button", { name: "Create channel" }).click();
  await page.getByLabel("Channel name").fill("invite-test");
  await page.getByRole("button", { name: "Next" }).click();
  await page.getByRole("button", { name: "Create", exact: true }).click();
  await page.getByRole("button", { name: "Details for invite-test" }).click();
  await page.getByRole("tab", { name: /^Members/ }).click();
  const trigger = page.getByRole("button", { name: "Add people", exact: true });
  await trigger.click();
  return page.getByRole("dialog", { name: "Add people to # invite-test" });
}
async function pick(page: Page, name: string) {
  const input = page.getByRole("combobox", { name: "Add specific people" });
  await input.fill(name);
  await page.keyboard.press("Enter");
}

test("display-name search invites the matched user", async ({
  page,
  world,
}) => {
  await world.addDisplayNameFixture();
  const modal = await openInvite(page);
  const input = modal.getByRole("combobox");
  for (const query of ["ben", "Okafor", "tAnGeRiNe"]) {
    await input.fill(query);
    await expect(
      modal.getByRole("option", { name: "Tangerine Voyager" }),
    ).toBeVisible();
  }
  await input.press("Enter");
  await expect(
    modal.getByRole("button", { name: "Remove Tangerine Voyager" }),
  ).toBeVisible();
  await modal.getByRole("button", { name: "Add", exact: true }).click();
  await expect(modal).toBeHidden();
  const channel = new URL(page.url()).searchParams.get("channel");
  expect(
    (await world.memberRows())
      .filter((row) => row.channel_id === channel)
      .map((row) => row.user_id)
      .sort(),
  ).toEqual(["U0000ANA", "U0000BEN"]);
});

test("search, remove, cancel and invite two people with persisted membership", async ({
  page,
  world,
}) => {
  let calls = 0;
  page.on("request", (request) => {
    if (request.url().endsWith("/api/conversations.invite")) calls++;
  });
  let modal = await openInvite(page);
  await expect(page.getByRole("alertdialog")).toHaveCount(0);
  const before = await world.memberRows();
  await expect(modal.getByRole("combobox")).toBeFocused();
  await modal.getByRole("combobox").fill("not a person");
  await expect(modal.getByRole("status")).toHaveText("No people found.");
  await pick(page, "Ben");
  await modal.getByRole("button", { name: "Remove Ben Okafor" }).click();
  await pick(page, "Cho");
  await page.keyboard.press("Escape");
  await expect(modal).toBeHidden();
  await expect(
    page.getByRole("button", { name: "Add people", exact: true }),
  ).toBeFocused();
  expect(await world.memberRows()).toEqual(before);
  expect(calls).toBe(0);
  await page.getByRole("button", { name: "Add people", exact: true }).click();
  modal = page.getByRole("dialog", { name: "Add people to # invite-test" });
  await pick(page, "Ben");
  await modal.getByRole("combobox").fill("o");
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("ArrowUp");
  await page.keyboard.press("Enter");
  await expect(
    modal.getByRole("button", { name: "Remove Cho Min-jun" }),
  ).toBeVisible();
  await modal.getByRole("button", { name: "Add", exact: true }).click();
  await expect(modal).toBeHidden();
  const channel = new URL(page.url()).searchParams.get("channel");
  const members = (await world.memberRows())
    .filter((row) => row.channel_id === channel)
    .map((row) => row.user_id)
    .sort();
  expect(members).toEqual(["U0000ANA", "U0000BEN", "U0000CHO"]);
  await page.reload();
  await page.getByRole("button", { name: "Details for invite-test" }).click();
  await page.getByRole("tab", { name: /^Members/ }).click();
  await expect(page.getByRole("dialog").getByText("Ben Okafor")).toBeVisible();
  await expect(page.getByRole("dialog").getByText("Cho Min-jun")).toBeVisible();
  expect(calls).toBe(1);
});

test("private history disclosure precedes selection and cancellation never writes", async ({
  page,
  world,
}) => {
  await page.goto("/?channel=C0000LDS");
  await page.getByRole("button", { name: "Details for leads" }).click();
  await page.getByRole("tab", { name: /^Members/ }).click();
  const trigger = page.getByRole("button", { name: "Add people", exact: true });
  const before = await world.memberRows();
  let calls = 0;
  page.on("request", (request) => {
    if (request.url().endsWith("/api/conversations.invite")) calls++;
  });
  await trigger.click();
  const warning = page.getByRole("alertdialog", { name: /Anyone you add/ });
  await expect(warning).toContainText(
    "New members will be able to see all history in #leads.",
  );
  await expect(warning.getByRole("button", { name: "Continue" })).toBeFocused();
  await expect(
    page.getByRole("combobox", { name: "Add specific people" }),
  ).toHaveCount(0);
  await page.keyboard.press("Escape");
  await expect(warning).toBeHidden();
  await expect(trigger).toBeFocused();
  await trigger.click();
  await warning.getByRole("button", { name: "Cancel" }).click();
  await expect(trigger).toBeFocused();
  await trigger.click();
  await page.keyboard.press("Enter");
  let modal = page.getByRole("dialog", { name: "Add people to # leads" });
  await expect(modal.getByRole("combobox")).toBeFocused();
  await pick(page, "Ben");
  await page.keyboard.press("Escape");
  await expect(trigger).toBeFocused();
  expect(calls).toBe(0);
  expect(await world.memberRows()).toEqual(before);
  await trigger.click();
  await warning.getByRole("button", { name: "Continue" }).click();
  modal = page.getByRole("dialog", { name: "Add people to # leads" });
  await pick(page, "Ben");
  await modal.getByRole("button", { name: "Add", exact: true }).click();
  await expect(modal).toBeHidden();
  expect(
    (await world.memberRows())
      .filter((row) => row.channel_id === "C0000LDS")
      .map((row) => row.user_id)
      .sort(),
  ).toEqual(["U0000ANA", "U0000BEN", "U0000DIA"]);
  expect(calls).toBe(1);
  await page.reload();
  await page.getByRole("button", { name: "Details for leads" }).click();
  await page.getByRole("tab", { name: /^Members/ }).click();
  await expect(page.getByRole("dialog").getByText("Ben Okafor")).toBeVisible();
});

test("multi-user rejection is atomic and displays per-user errors", async ({
  page,
  world,
}) => {
  const modal = await openInvite(page);
  const before = await world.memberRows();
  await pick(page, "Ben");
  await pick(page, "Cho");
  await page.route("**/api/conversations.invite", async (route) => {
    const data = route.request().postDataJSON();
    await route.continue({
      postData: JSON.stringify({ ...data, users: "U0000BEN,UNKNOWN,U0000ANA" }),
    });
  });
  await modal.getByRole("button", { name: "Add", exact: true }).click();
  await expect(modal.getByRole("alert")).toContainText(
    "UNKNOWN: user_not_found",
  );
  await expect(modal.getByRole("alert")).toContainText(
    "U0000ANA: cant_invite_self",
  );
  expect(await world.memberRows()).toEqual(before);
});

test("pending and unknown outcome cannot dispatch again", async ({
  page,
  world,
}) => {
  const modal = await openInvite(page);
  let calls = 0;
  let release!: () => void;
  let observed!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  const started = new Promise<void>((resolve) => {
    observed = resolve;
  });
  await page.route("**/api/conversations.invite", async (route) => {
    calls++;
    await route.fetch();
    observed();
    await held;
    await route.abort();
  });
  await pick(page, "Ben");
  await pick(page, "Cho");
  await modal.getByRole("button", { name: "Add", exact: true }).click();
  await started;
  await page.keyboard.press("Escape");
  await expect(modal).toBeVisible();
  await expect(modal.getByRole("button", { name: "Adding…" })).toBeDisabled();
  release();
  await expect(modal.getByRole("alert")).toContainText("outcome unknown");
  await expect(
    modal.getByRole("button", { name: "Add", exact: true }),
  ).toBeDisabled();
  const channel = new URL(page.url()).searchParams.get("channel");
  expect(
    (await world.memberRows())
      .filter((row) => row.channel_id === channel)
      .map((row) => row.user_id)
      .sort(),
  ).toEqual(["U0000ANA", "U0000BEN", "U0000CHO"]);
  await modal.getByRole("button", { name: "Reload" }).click();
  await expect(
    page.getByRole("button", { name: "Details for invite-test" }),
  ).toBeVisible();
  expect(calls).toBe(1);
});
