import { test, expect } from "./world";

test("channel metadata events appear immediately and persist without message actions", async ({
  page,
  world,
}) => {
  await page.goto("/?channel=C0000GEN");
  const editor = page.getByLabel("Message #general");
  await editor.fill("Unsent channel draft");
  async function edit(detailsName: string, label: string, value: string) {
    await page
      .getByRole("button", { name: `Details for ${detailsName}` })
      .click();
    await page.getByRole("button", { name: `Edit ${label}` }).click();
    await page.getByLabel(label, { exact: true }).fill(value);
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await page.getByRole("button", { name: "Close details" }).click();
  }
  await edit("general", "Channel name", "general-renamed");
  await expect(
    page.getByText("Ana Silva renamed the channel to #general-renamed."),
  ).toBeVisible();
  await edit("general-renamed", "Topic", "New topic");
  await expect(
    page.getByText("Ana Silva set the topic to “New topic”."),
  ).toBeVisible();
  await edit("general-renamed", "Description", "New description");
  await expect(
    page.getByText("Ana Silva set the description to “New description”."),
  ).toBeVisible();
  await expect(page.getByLabel("Message #general-renamed")).toHaveValue(
    "Unsent channel draft",
  );
  const response = await page.request.get(
    "/ui/history?channel=C0000GEN&limit=100",
  );
  const history = await response.json();
  const events = history.messages.filter((m: { subtype?: string }) =>
    m.subtype?.startsWith("channel_"),
  );
  expect(events.map((m: { subtype: string }) => m.subtype).sort()).toEqual([
    "channel_name",
    "channel_purpose",
    "channel_topic",
  ]);
  expect(events.every((m: { user: string }) => m.user === "U0000ANA")).toBe(
    true,
  );
  for (const event of events) {
    const row = page.locator(`[data-message-ts="${event.ts}"]`).locator("..");
    await expect(row.getByRole("button")).toHaveCount(0);
    await expect(
      row.getByRole("group", { name: "Message actions" }),
    ).toHaveCount(0);
  }
  const before = await world.snapshot();
  await edit("general-renamed", "Topic", "New topic");
  await page
    .getByRole("button", { name: "Details for general-renamed" })
    .click();
  await page.getByRole("button", { name: "Edit Description" }).click();
  await page.getByLabel("Description", { exact: true }).fill("Cancelled");
  await page.getByRole("button", { name: "Cancel", exact: true }).click();
  await page.getByRole("button", { name: "Edit Channel name" }).click();
  await page.getByLabel("Channel name", { exact: true }).fill("engineering");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(
    page.getByRole("dialog", { name: "Edit channel name" }).getByRole("alert"),
  ).toContainText("name_taken");
  expect((await world.snapshot()).message).toEqual(before.message);
  await page.reload();
  await expect(
    page.getByText("Ana Silva renamed the channel to #general-renamed."),
  ).toBeVisible();
  await expect(
    page.getByText("Ana Silva set the topic to “New topic”."),
  ).toBeVisible();
  await expect(
    page.getByText("Ana Silva set the description to “New description”."),
  ).toBeVisible();
});

test("create and edit channel persist; rejected rename leaves SQL unchanged", async ({
  page,
  world,
}) => {
  await page.goto("/");
  const before = await world.snapshot();
  await page.getByRole("button", { name: "Add channels" }).click();
  await page.getByRole("button", { name: "Create channel" }).click();
  await page.getByLabel("Channel name").fill("ui-project");
  await page.getByRole("button", { name: "Next" }).click();
  await page.getByRole("button", { name: "Create", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "Details for ui-project" }),
  ).toBeVisible();
  expect((await world.snapshot()).channel).not.toEqual(before.channel);
  await page.getByRole("button", { name: "Details for ui-project" }).click();
  const dialog = page.getByRole("dialog");
  const editTopic = dialog.getByRole("button", { name: "Edit Topic" });
  await editTopic.click();
  const topicDialog = page.getByRole("dialog", { name: "Edit topic" });
  await expect(topicDialog.getByLabel("Topic", { exact: true })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(topicDialog).toBeHidden();
  await expect(editTopic).toBeFocused();
  await editTopic.click();
  await topicDialog.getByLabel("Topic", { exact: true }).fill("Planning");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(dialog.getByText("Planning")).toBeVisible();
  const saved = await world.snapshot();
  await dialog.getByRole("button", { name: "Edit Channel name" }).click();
  await dialog.getByLabel("Channel name", { exact: true }).fill("general");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(
    page.getByRole("dialog", { name: "Edit channel name" }).getByRole("alert"),
  ).toContainText("name_taken");
  expect((await world.snapshot()).channel).toEqual(saved.channel);
  await page.reload();
  await page.getByRole("button", { name: "Details for ui-project" }).click();
  await expect(page.getByRole("dialog").getByText("Planning")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toBeHidden();
});
