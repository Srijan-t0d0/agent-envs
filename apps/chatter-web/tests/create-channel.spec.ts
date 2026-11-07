import { test, expect } from "./world";

test("creation steps preserve the name and cancellation does not write", async ({
  page,
  world,
}) => {
  await page.goto("/");
  const before = await world.snapshot();
  let writes = 0;
  page.on("request", (request) => {
    if (request.url().includes("/api/conversations.create")) writes++;
  });
  await page.getByRole("button", { name: "Add channels" }).click();
  const opener = page.getByRole("button", { name: "Create channel" });
  await opener.click();
  const dialog = page.getByRole("dialog", { name: "Create a channel" });
  const name = dialog.getByLabel("Channel name");
  await expect(name).toBeFocused();
  await expect(dialog.getByRole("button", { name: "Next" })).toBeDisabled();
  await name.fill("new-project");
  await dialog.getByRole("button", { name: "Next" }).click();
  await expect(dialog.getByRole("radio", { name: /Public/ })).toBeFocused();
  await dialog.getByRole("radio", { name: /Private/ }).check();
  await dialog.getByRole("button", { name: "Back" }).click();
  await expect(name).toHaveValue("new-project");
  await expect(name).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(opener).toBeFocused();
  expect(writes).toBe(0);
  expect((await world.snapshot()).channel).toEqual(before.channel);
});

test("rejected creation stays in the dialog without a SQL write", async ({
  page,
  world,
}) => {
  await page.goto("/");
  const before = await world.snapshot();
  await page.getByRole("button", { name: "Add channels" }).click();
  await page.getByRole("button", { name: "Create channel" }).click();
  await page.getByLabel("Channel name").fill("general");
  await page.getByRole("button", { name: "Next" }).click();
  await page.getByRole("button", { name: "Create", exact: true }).click();
  await expect(page.getByRole("dialog").getByRole("alert")).toContainText(
    "name_taken",
  );
  expect((await world.snapshot()).channel).toEqual(before.channel);
});
