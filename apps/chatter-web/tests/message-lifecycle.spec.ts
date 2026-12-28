import { test, expect } from "./world";
import { threadSendButton } from "./steps";
import type { Locator, Page } from "@playwright/test";

async function menu(row: Locator, action: "Edit message" | "Delete message") {
  await row.hover();
  await row.getByRole("button", { name: "More actions" }).click();
  await row.page().getByRole("menuitem", { name: action }).click();
}
async function post(page: Page, text: string) {
  await page.getByLabel("Message #general").fill(text);
  await page.getByRole("button", { name: "Send now" }).click();
  const row = page.locator(".message-row").filter({ hasText: text });
  await expect(row).toBeVisible();
  return page.locator(
    `[data-message-ts="${await row.getAttribute("data-message-ts")}"]`,
  );
}

test("own root and reply edit, cancel, delete and retained thread", async ({
  page,
  world,
}) => {
  await page.goto("/");
  const other = page
    .locator(".message-row")
    .filter({ hasText: "Lunch order closes at noon." });
  await other.hover();
  await other.getByRole("button", { name: "More actions" }).click();
  await expect(
    page.getByRole("menuitem", { name: /^Copy message/ }),
  ).toBeVisible();
  await expect(
    page.getByRole("menuitem", { name: /^(Edit|Delete) message/ }),
  ).toHaveCount(0);
  await page.keyboard.press("Escape");
  let row = await post(page, "Lifecycle parent original");
  await menu(row, "Edit message");
  await expect(row.getByLabel("Edit message")).toBeFocused();
  await row.getByLabel("Edit message").fill("Cancelled");
  await row.getByLabel("Edit message").press("Escape");
  await expect(row).toContainText("Lifecycle parent original");
  await menu(row, "Edit message");
  await row.getByLabel("Edit message").fill("Lifecycle parent edited");
  await row.getByRole("button", { name: "Save" }).click();
  row = page
    .locator(".message-row")
    .filter({ hasText: "Lifecycle parent edited" });
  await expect(row).toContainText("(edited)");
  await row.hover();
  await row.getByRole("button", { name: "Reply in thread" }).click();
  const panel = page.getByRole("region", { name: "Thread" });
  await page.getByLabel("Reply to thread").fill("Lifecycle reply original");
  await threadSendButton(page).click();
  const originalReply = panel
    .locator(".thread-message")
    .filter({ hasText: "Lifecycle reply original" });
  await expect(originalReply).toBeVisible();
  let reply = panel.locator(
    `[data-thread-ts="${await originalReply.getAttribute("data-thread-ts")}"]`,
  );
  await menu(reply, "Edit message");
  await reply.getByLabel("Edit message").fill("Lifecycle reply edited");
  await reply.getByRole("button", { name: "Save" }).click();
  reply = panel
    .locator(".thread-message")
    .filter({ hasText: "Lifecycle reply edited" });
  await expect(reply).toContainText("(edited)");
  let deletes = 0;
  await page.route("**/api/chat.delete", async (route) => {
    deletes++;
    await route.continue();
  });
  await menu(row, "Delete message");
  await row
    .getByRole("dialog", { name: "Delete message" })
    .getByRole("button", { name: "Cancel" })
    .click();
  expect(deletes).toBe(0);
  await menu(row, "Delete message");
  await row
    .getByRole("dialog", { name: "Delete message" })
    .getByRole("button", { name: "Delete", exact: true })
    .click();
  await expect(panel.getByText("This message was deleted.")).toBeVisible();
  await expect(panel.getByText("Lifecycle reply edited")).toBeVisible();
  await expect(
    page
      .locator(".message-row")
      .filter({ hasText: "This message was deleted." }),
  ).toContainText("1 reply");
  await page.getByLabel("Reply to thread").fill("Reply after delete");
  await threadSendButton(page).click();
  await expect(panel.getByText("Reply after delete")).toBeVisible();
  await menu(reply, "Delete message");
  await reply
    .getByRole("dialog", { name: "Delete message" })
    .getByRole("button", { name: "Delete", exact: true })
    .click();
  await expect(panel.getByText("Lifecycle reply edited")).toHaveCount(0);
  await expect(
    page
      .locator(".message-row")
      .filter({ hasText: "This message was deleted." }),
  ).toContainText("1 reply");
  await page.reload();
  const tombstone = page
    .locator(".message-row")
    .filter({ hasText: "This message was deleted." });
  await tombstone.getByRole("button", { name: "1 reply" }).click();
  await expect(panel.getByText("Reply after delete")).toBeVisible();
  expect(
    (await world.snapshot()).message.some(
      (m) => m.text === "Reply after delete",
    ),
  ).toBe(true);
  expect(deletes).toBe(2);
});

test("rejected and lost responses do not repeat writes", async ({
  page,
  world,
}) => {
  await page.goto("/");
  const row = await post(page, "Uncertain lifecycle");
  await page.route(
    "**/api/chat.update",
    (route) =>
      route.fulfill({ json: { ok: false, error: "cant_update_message" } }),
    { times: 1 },
  );
  await menu(row, "Edit message");
  await row.getByLabel("Edit message").fill("Rejected edit");
  await row.getByRole("button", { name: "Save" }).click();
  await expect(row.getByRole("alert")).toContainText("cant_update_message");
  let writes = 0;
  await page.route("**/api/chat.update", async (route) => {
    writes++;
    await route.fetch();
    await route.abort();
  });
  await row.getByLabel("Edit message").fill("Committed edit");
  await row.getByRole("button", { name: "Save" }).click();
  await expect(row.getByRole("alert")).toContainText("outcome unknown");
  await expect(row.getByRole("button", { name: "Save" })).toBeDisabled();
  expect(writes).toBe(1);
  expect(
    (await world.snapshot()).message.some((m) => m.text === "Committed edit"),
  ).toBe(true);
  await row.getByRole("button", { name: "Reload" }).click();
  await expect(page.getByText("Committed edit")).toBeVisible();
});

test("late edit stays in its channel and preserves another draft", async ({
  page,
  world,
}) => {
  await page.goto("/");
  const row = await post(page, "Late lifecycle original");
  let release!: () => void;
  let arrived!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  const received = new Promise<void>((resolve) => {
    arrived = resolve;
  });
  await page.route("**/api/chat.update", async (route) => {
    const response = await route.fetch();
    arrived();
    await held;
    await route.fulfill({ response }).catch(() => {});
  });
  try {
    await menu(row, "Edit message");
    await row.getByLabel("Edit message").fill("Late lifecycle edited");
    await row.getByRole("button", { name: "Save" }).click();
    await received;
    await page.getByRole("link", { name: "#engineering", exact: true }).click();
    await page.getByLabel("Message #engineering").fill("Keep this draft");
    release();
    await expect
      .poll(async () =>
        (await world.snapshot()).message.some(
          (m) => m.text === "Late lifecycle edited",
        ),
      )
      .toBe(true);
    await expect(page.getByLabel("Message #engineering")).toHaveText(
      "Keep this draft",
    );
    await page.getByRole("link", { name: "#general", exact: true }).click();
    await expect(page.getByText("Late lifecycle edited")).toBeVisible();
  } finally {
    release();
  }
});

test("deleting a root without replies removes it from confirmed posts", async ({
  page,
  world,
}) => {
  await page.goto("/");
  const row = await post(page, "Disposable lifecycle root");
  await menu(row, "Delete message");
  await row
    .getByRole("dialog", { name: "Delete message" })
    .getByRole("button", { name: "Delete", exact: true })
    .click();
  await expect(row).toHaveCount(0);
  await page.getByRole("link", { name: "#engineering", exact: true }).click();
  await page.getByRole("link", { name: "#general", exact: true }).click();
  await expect(page.getByText("Disposable lifecycle root")).toHaveCount(0);
  expect(
    (await world.snapshot()).message.some(
      (m) => m.text === "Disposable lifecycle root",
    ),
  ).toBe(false);
});
