import { test, expect } from "./world";

test("message actions are revealed on hover and keyboard focus, with threads and reactions enabled", async ({
  page,
}) => {
  await page.goto("/");
  const row = page
    .locator(".message-row")
    .filter({ hasText: "Lunch order closes at noon." });
  await expect(row).toBeVisible();
  const actions = row.getByRole("group", {
    name: "Message actions",
    includeHidden: true,
  });
  await expect(actions).toBeHidden();
  await row.hover();
  await expect(actions).toBeVisible();
  for (const name of ["Forward message", "Add to-do", "More message actions"]) {
    await expect(
      actions.getByRole("button", { name: `${name} (not available)` }),
    ).toBeDisabled();
  }
  await expect(
    actions.getByRole("button", { name: "Add reaction" }),
  ).toBeEnabled();
  await expect(
    actions.getByRole("button", { name: "Reply in thread" }),
  ).toBeEnabled();
  await page.mouse.move(0, 0);
  await expect(actions).toBeHidden();
  await page.getByRole("link", { name: "#random", exact: true }).focus();
  await page.keyboard.press("Tab");
  const focused = page.locator(".message-row:focus-visible");
  await expect(focused).toHaveCount(1);
  await expect(
    focused.getByRole("group", { name: "Message actions" }),
  ).toBeVisible();
});

test("narrow channel keeps composer and focused message actions within the viewport", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  const row = page.locator(".message-row").first();
  await expect(row).toBeVisible();
  await page.getByRole("link", { name: "#random", exact: true }).focus();
  await page.keyboard.press("Tab");
  await expect(row).toBeFocused();
  const actions = row.getByRole("group", {
    name: "Message actions",
  });
  await expect(actions).toBeVisible();
  const box = await actions.boundingBox();
  expect(box).not.toBeNull();
  expect(box!.x).toBeGreaterThanOrEqual(0);
  expect(box!.x + box!.width).toBeLessThanOrEqual(390);
  for (const selector of [
    ".message-meta strong",
    ".message-meta time",
    ".message-text",
  ]) {
    const content = await row.locator(selector).boundingBox();
    expect(content).not.toBeNull();
    expect(
      box!.x < content!.x + content!.width &&
        box!.x + box!.width > content!.x &&
        box!.y < content!.y + content!.height &&
        box!.y + box!.height > content!.y,
    ).toBe(false);
  }
  const editor = page.getByLabel("Message #general");
  await expect(editor).toBeEnabled();
  await editor.fill("Synthetic local draft");
  await expect(
    page.getByRole("button", { name: "Send message" }),
  ).toBeEnabled();
});
