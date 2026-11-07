import { test, expect } from "./world";
import type { Page } from "@playwright/test";

async function prepare(page: Page) {
  await page.goto("/?channel=C0000LDS");
  await page.getByRole("button", { name: "Details for leads" }).click();
  await page.getByRole("tab", { name: /^Members/ }).click();
  await page.getByRole("button", { name: "Add people", exact: true }).click();
  await page.getByRole("radio", { name: /Create a new channel/ }).check();
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByRole("combobox", { name: "Add specific people" }).fill("Ben");
  await page.keyboard.press("Enter");
  await page.getByRole("button", { name: "Add", exact: true }).click();
  return page.getByRole("alertdialog", { name: /Create a new channel/ });
}

test("cancel and confirm replacement", async ({ page, world }) => {
  const before = await world.memberRows();
  let calls = 0;
  page.on("request", (request) => {
    if (request.url().endsWith("/ui/replace-private-channel")) calls++;
  });
  let confirm = await prepare(page);
  await expect(confirm).toContainText("archive");
  await expect(confirm).toContainText("history");
  await confirm.getByRole("button", { name: "Cancel" }).click();
  expect(calls).toBe(0);
  expect(await world.memberRows()).toEqual(before);
  confirm = await prepare(page);
  await confirm.getByRole("button", { name: /Create and archive/ }).click();
  await expect
    .poll(() => new URL(page.url()).searchParams.get("channel"))
    .not.toBe("C0000LDS");
  await expect(
    page.getByRole("button", { name: "Details for leads" }),
  ).toBeVisible();
  const newId = new URL(page.url()).searchParams.get("channel");
  expect(newId).not.toBe("C0000LDS");
  expect(
    (await world.memberRows())
      .filter((row) => row.channel_id === newId)
      .map((row) => row.user_id)
      .sort(),
  ).toEqual(["U0000ANA", "U0000BEN", "U0000DIA"]);
  await page.reload();
  await expect(
    page.getByRole("button", { name: "Details for leads" }),
  ).toBeVisible();
  expect(calls).toBe(1);
});

test("rejection preserves state and permits correction", async ({
  page,
  world,
}) => {
  const before = await world.memberRows();
  await page.route("**/ui/replace-private-channel", async (route) => {
    const data = route.request().postDataJSON();
    await route.continue({
      postData: JSON.stringify({ ...data, users: ["UNKNOWN"] }),
    });
  });
  const confirm = await prepare(page);
  await confirm.getByRole("button", { name: /Create and archive/ }).click();
  await expect(confirm.getByRole("alert")).toContainText("user_not_found");
  expect(await world.memberRows()).toEqual(before);
  await confirm.getByRole("button", { name: "Back" }).click();
  await expect(
    page.getByRole("combobox", { name: "Add specific people" }),
  ).toBeFocused();
});

test("late replacement does not override navigation", async ({ page }) => {
  let release!: () => void;
  let observed!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  const started = new Promise<void>((resolve) => {
    observed = resolve;
  });
  await page.route("**/ui/replace-private-channel", async (route) => {
    const response = await route.fetch();
    observed();
    await held;
    await route.fulfill({ response });
  });
  const confirm = await prepare(page);
  await confirm.getByRole("button", { name: /Create and archive/ }).click();
  await started;
  await page.evaluate(() => {
    window.history.pushState(null, "", "/?channel=C0000GEN");
    window.dispatchEvent(new PopStateEvent("popstate"));
  });
  release();
  await expect(
    page.getByRole("button", { name: "Details for general" }),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name: "#leads", exact: true }),
  ).toBeVisible();
  expect(new URL(page.url()).searchParams.get("channel")).toBe("C0000GEN");
});

test("lost replacement response is never retried", async ({ page }) => {
  let calls = 0;
  await page.route("**/ui/replace-private-channel", async (route) => {
    calls++;
    await route.fetch();
    await route.abort();
  });
  const confirm = await prepare(page);
  await confirm.getByRole("button", { name: /Create and archive/ }).click();
  await expect(confirm.getByRole("alert")).toContainText("outcome unknown");
  await expect(
    confirm.getByRole("button", { name: /Create and archive/ }),
  ).toBeDisabled();
  expect(calls).toBe(1);
});
