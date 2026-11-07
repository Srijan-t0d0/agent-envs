import { test, expect } from "./world";

test("unreadable channels stay private and switching target retains draft", async ({
  page,
  world,
}) => {
  await page.goto("/");
  await page.getByRole("button", { name: "New message", exact: true }).click();
  const input = page.getByRole("combobox", { name: "To:" });
  await input.fill("secret-pineapple");
  await expect(
    page.getByRole("option", { name: /secret-pineapple/ }),
  ).toHaveCount(0);
  await input.fill("launch-2025");
  await expect(page.getByRole("option", { name: /launch-2025/ })).toHaveCount(
    0,
  );
  await page
    .getByLabel("Message (select a recipient first)")
    .fill("Keep this draft");
  await input.fill("random");
  let history = 0;
  await page.route("**/ui/history?**", async (route) => {
    if (
      new URL(route.request().url()).searchParams.get("channel") === "C0000RND"
    )
      history++;
    await route.continue();
  });
  await input.press("Enter");
  await expect(page.getByText(/unavailable until you join/)).toBeVisible();
  await expect(page.getByText("Anyone up for chess on Friday?")).toHaveCount(0);
  expect(history).toBe(0);
  await page.getByRole("button", { name: "Remove #random" }).click();
  await page.getByRole("combobox", { name: "To:" }).fill("general");
  await page.getByRole("combobox", { name: "To:" }).press("Enter");
  await expect(page.getByLabel("Message #general")).toHaveValue(
    "Keep this draft",
  );
  expect(
    (await world.snapshot()).message.filter(
      (m) => m.text === "Keep this draft",
    ),
  ).toHaveLength(0);
});
