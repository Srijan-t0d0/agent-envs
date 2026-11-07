import { test, expect } from "./world";

test("group DM opens, sends, persists and resumes via sidebar", async ({
  page,
  world,
}) => {
  await page.goto("/");
  await page.getByRole("button", { name: "New message", exact: true }).click();
  await page
    .getByLabel("Message (select a recipient first)")
    .fill("Synthetic group DM test");
  await page.getByRole("combobox", { name: "To:" }).fill("Ben");
  await page.getByRole("option", { name: "Ben Okafor" }).click();
  await page.getByRole("combobox", { name: "To:" }).fill("Cho");
  await page.getByRole("option", { name: "Cho Min-jun" }).click();
  const editor = page.getByLabel("Message Ben Okafor, Cho Min-jun");
  await expect(editor).toBeEnabled();
  await expect(editor).toHaveValue("Synthetic group DM test");
  await editor.press("Enter");
  await expect(
    page.getByText("Synthetic group DM test", { exact: true }),
  ).toBeVisible();
  await expect
    .poll(() => new URL(page.url()).searchParams.get("channel"))
    .toMatch(/^[DG]/);
  const channel = new URL(page.url()).searchParams.get("channel");
  expect(channel).toBeTruthy();
  expect(
    (await world.snapshot()).message.filter(
      (m) => m.channel_id === channel && m.text === "Synthetic group DM test",
    ),
  ).toHaveLength(1);
  await page.reload();
  await expect(
    page.getByText("Synthetic group DM test", { exact: true }),
  ).toBeVisible();
  await page.getByRole("link", { name: "#general" }).click();
  await page.getByRole("link", { name: "Ben Okafor, Cho Min-jun" }).click();
  await expect(
    page.getByText("Synthetic group DM test", { exact: true }),
  ).toBeVisible();
});
