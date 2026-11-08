import { test, expect } from "./world";
import type { Page } from "@playwright/test";

async function seed(
  page: Page,
  world: {
    draftRows(): Promise<{ text: string }[]>;
    composeDraftRows(): Promise<{ text: string }[]>;
  },
) {
  await page.goto("/");
  await page.getByLabel("Message #general").fill("ordinary selection");
  await expect
    .poll(async () =>
      (await world.draftRows()).some(
        (row) => row.text === "ordinary selection",
      ),
    )
    .toBe(true);
  for (const text of ["compose selection", "compose untouched"]) {
    await page
      .getByRole("button", { name: "New message", exact: true })
      .click();
    await page.getByRole("combobox", { name: "To:" }).fill("Ben Okafor");
    await page.getByRole("option", { name: "Ben Okafor", exact: true }).click();
    await page.getByLabel("Message Ben Okafor").fill(text);
    await expect
      .poll(async () =>
        (await world.composeDraftRows()).some((row) => row.text === text),
      )
      .toBe(true);
  }
  await page
    .getByRole("button", { name: "Drafts & sent", exact: true })
    .click();
  await page.getByRole("button", { name: "Edit", exact: true }).click();
}

test("mixed selection cancels and deletes only selected records", async ({
  page,
  world,
}) => {
  const before = await world.snapshot();
  await seed(page, world);
  const list = page.getByRole("list", { name: "Drafts", exact: true });
  await list
    .getByRole("listitem")
    .filter({ hasText: "ordinary selection" })
    .getByRole("checkbox")
    .check();
  await list
    .getByRole("listitem")
    .filter({ hasText: "compose selection" })
    .getByRole("checkbox")
    .check();
  await expect(page.getByText("Selected (2)")).toBeVisible();
  await page.getByRole("button", { name: "Delete", exact: true }).click();
  await page
    .getByRole("alertdialog")
    .getByRole("button", { name: "Cancel" })
    .click();
  await expect(list.getByRole("listitem")).toHaveCount(3);
  await page.getByRole("button", { name: "Delete", exact: true }).click();
  await page
    .getByRole("alertdialog")
    .getByRole("button", { name: "Delete" })
    .click();
  await expect
    .poll(async () =>
      (await world.draftRows()).find(
        (row) => row.text === "ordinary selection",
      ),
    )
    .toBeUndefined();
  await expect
    .poll(async () =>
      (await world.composeDraftRows()).find(
        (row) => row.text === "compose selection",
      ),
    )
    .toBeUndefined();
  await expect(list).toContainText("compose untouched");
  expect((await world.snapshot()).message).toEqual(before.message);
});

test("narrow edit and done keyboard cycle retains drafts", async ({
  page,
  world,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await seed(page, world);
  const checkbox = page.getByRole("checkbox", {
    name: "Select draft for #general",
  });
  await checkbox.focus();
  await page.keyboard.press("Space");
  await expect(page.getByText("Selected (1)")).toBeVisible();
  await page.getByRole("button", { name: "Done" }).focus();
  await page.keyboard.press("Enter");
  await expect(
    page.getByRole("navigation", { name: "Outgoing messages" }),
  ).toContainText("Drafts (3)");
  await expect(
    page
      .getByRole("list", { name: "Drafts", exact: true })
      .getByRole("listitem"),
  ).toHaveCount(3);
  const count = page.getByRole("navigation", { name: "Outgoing messages" });
  const bounds = await count.boundingBox();
  expect(bounds && bounds.x + bounds.width).toBeLessThanOrEqual(390);
  await page.getByRole("button", { name: "Edit", exact: true }).focus();
  await page.keyboard.press("Enter");
  await expect(checkbox).not.toBeChecked();
  await page.getByRole("checkbox", { name: "Select all" }).check();
  await expect(page.getByText("Selected (3)")).toBeVisible();
  await checkbox.uncheck();
  await expect(page.getByText("Selected (2)")).toBeVisible();
});

test("stale selected delete keeps remote version and offers recovery", async ({
  page,
  world,
}) => {
  await seed(page, world);
  await page
    .getByRole("checkbox", { name: "Select draft for #general" })
    .check();
  const row = (await world.draftRows()).find(
    (r) => r.text === "ordinary selection",
  )!;
  const response = await page.request.post("/ui/draft", {
    data: {
      channel: "C0000GEN",
      thread_ts: "",
      text: "remote version",
      revision: (row as { revision: number }).revision,
    },
  });
  expect((await response.json()).ok).toBe(true);
  await page.getByRole("button", { name: "Delete", exact: true }).click();
  await page
    .getByRole("alertdialog")
    .getByRole("button", { name: "Delete" })
    .click();
  await expect(page.getByRole("alert")).toContainText(
    "changed in another session",
  );
  expect(
    (await world.draftRows()).find((r) => r.text === "remote version"),
  ).toBeTruthy();
  await page.getByRole("button", { name: "Use saved draft" }).click();
  await expect(
    page.getByRole("list", { name: "Drafts", exact: true }),
  ).toContainText("remote version");
});
