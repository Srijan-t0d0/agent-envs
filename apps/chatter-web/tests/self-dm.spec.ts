import { test, expect } from "./world";

test("self DM uses personal copy and persists a message", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Directories" }).click();
  await page.getByRole("button", { name: /^Ana Silva That’s you/ }).click();
  await page.getByRole("button", { name: "Message yourself" }).click();
  await expect(
    page.getByText("This is your space.", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Ana Silva (you)" }),
  ).toBeVisible();
  await expect(
    page.getByText(/Draft messages, list your to-dos/),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Edit Profile", exact: true }),
  ).toBeEnabled();
  const editor = page.getByLabel("Jot something down");
  await editor.fill("My private note");
  await editor.press("Enter");
  await expect(page.getByText("My private note")).toBeVisible();
  await expect
    .poll(() => new URL(page.url()).searchParams.get("channel"))
    .toMatch(/^D/);
  await page.reload();
  await expect(page.getByText("My private note")).toBeVisible();
  await expect(page.getByLabel("Jot something down")).toBeVisible();
  await page.getByRole("button", { name: "View your profile" }).click();
  await expect(
    page.getByRole("button", { name: "Message yourself" }),
  ).toBeVisible();
});
