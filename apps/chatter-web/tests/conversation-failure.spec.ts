import { test, expect } from "./world";

test("selected channel lost atomic send locks retry and preserves draft", async ({
  page,
  world,
}) => {
  await page.goto("/");
  await page.getByRole("button", { name: "New message", exact: true }).click();
  const input = page.getByRole("combobox", { name: "To:" });
  await input.fill("general");
  await input.press("Enter");
  const editor = page.getByLabel("Message #general");
  await expect(editor).toBeEnabled();
  let posts = 0;
  await page.route("**/ui/compose-send", async (route) => {
    posts++;
    await route.fetch();
    await route.abort();
  });
  await editor.fill("Unknown selected target");
  await editor.press("Enter");
  await expect(page.getByText(/Send outcome unknown/)).toBeVisible();
  await expect(editor).toHaveValue("Unknown selected target");
  await editor.press("Enter");
  expect(posts).toBe(1);
  expect(
    (await world.snapshot()).message
      .filter((m) => m.text === "Unknown selected target")
      .map((m) => m.channel_id),
  ).toEqual(["C0000GEN"]);
});
