import { test, expect } from "./world";

test("name an existing unnamed group on send; named preview is read-only", async ({
  page,
  world,
}) => {
  await page.goto("/");
  async function reopen() {
    await page
      .getByRole("button", { name: "New message", exact: true })
      .click();
    const to = page.getByRole("combobox", { name: "To:" });
    await to.fill("Cho");
    await page
      .getByRole("option", { name: "Cho Min-jun", exact: true })
      .click();
    await to.fill("Ben");
    await page.getByRole("option", { name: "Ben Okafor", exact: true }).click();
  }
  await reopen();
  const editor = page.getByLabel("Message Cho Min-jun, Ben Okafor");
  await editor.fill("Create unnamed");
  await editor.press("Enter");
  await expect(page.getByText("Create unnamed")).toBeVisible();
  await reopen();
  const before = await world.snapshot();
  const draftId = new URL(page.url()).searchParams.get("compose")!;
  const priorDrafts = await world.composeDraftRows();
  await page.getByLabel("Name this group DM (optional)").fill("Cancelled name");
  await expect
    .poll(async () =>
      (await world.composeDraftRows()).find((row) => row.id === draftId),
    )
    .toEqual({
      id: draftId,
      user_id: "U0000ANA",
      users: ["U0000CHO", "U0000BEN"],
      channel: "",
      name: "Cancelled name",
      expected_name: "",
      text: "",
      deleted: false,
      revision: expect.any(Number),
    });
  await page.getByRole("link", { name: "#general" }).click();
  expect(
    (await world.composeDraftRows()).filter((row) => row.id !== draftId),
  ).toEqual(priorDrafts.filter((row) => row.id !== draftId));
  const afterCancel = await world.snapshot();
  expect(afterCancel).toEqual({
    ...before,
    composedraft: afterCancel.composedraft,
  });
  await reopen();
  await page.getByLabel("Name this group DM (optional)").fill("First name");
  await page
    .getByLabel("Message Ben Okafor, Cho Min-jun")
    .fill("Name existing");
  await page.getByLabel("Message Ben Okafor, Cho Min-jun").press("Enter");
  await expect(page.getByRole("link", { name: "First name" })).toBeVisible();
  const timeline = page.getByRole("region", { name: "Messages in First name" });
  const event = timeline.getByText(/named the conversation “First name”/);
  await expect(event).toBeVisible();
  await expect(event.locator("..")).toHaveClass("message-system");
  await expect(event.locator("..").locator("svg")).toBeVisible();
  await expect(event.locator("time")).toHaveAttribute("datetime", /Z$/);
  await expect(
    event.locator("..").getByRole("group", { name: "Message actions" }),
  ).toHaveCount(0);
  const text = await timeline.innerText();
  expect(text.indexOf("Name existing")).toBeLessThan(
    text.indexOf("named the conversation"),
  );
  await page.reload();
  await expect(
    page.getByText(/named the conversation “First name”/),
  ).toBeVisible();
  await expect(page.getByRole("link", { name: "First name" })).toBeVisible();
  await reopen();
  await expect(page.getByLabel("Name this group DM (optional)")).toHaveCount(0);
  await page.getByLabel("Message First name").fill("Keep name");
  await page.getByLabel("Message First name").press("Enter");
  await expect(page.getByText("Keep name")).toBeVisible();
  await expect(page.getByRole("link", { name: "First name" })).toBeVisible();
});

test("details clears and renames group names", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "New message", exact: true }).click();
  const to = page.getByRole("combobox", { name: "To:" });
  await to.fill("Ben");
  await page.getByRole("option", { name: "Ben Okafor" }).click();
  await to.fill("Cho");
  await page.getByRole("option", { name: "Cho Min-jun" }).click();
  await page.getByLabel("Name this group DM (optional)").fill("Team words");
  await page
    .getByLabel("Message Ben Okafor, Cho Min-jun")
    .fill("Named fixture");
  await page.getByLabel("Message Ben Okafor, Cho Min-jun").press("Enter");
  await expect(page.getByRole("link", { name: "Team words" })).toBeVisible();
  await page.getByRole("button", { name: "Details for Team words" }).click();
  await page.getByRole("button", { name: "Edit conversation name" }).click();
  await page
    .getByLabel("Conversation name", { exact: true })
    .fill("Renamed words");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByRole("link", { name: "Renamed words" })).toBeVisible();
  await page.getByRole("button", { name: "Close details" }).click();
  await expect(
    page.getByText(
      /renamed the conversation from “Team words” to “Renamed words”/,
    ),
  ).toBeVisible();
  await page.getByRole("button", { name: "Details for Renamed words" }).click();
  await page.getByRole("button", { name: "Edit conversation name" }).click();
  await page.getByLabel("Conversation name", { exact: true }).fill("");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByText("Add a name", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Close details" }).click();
  await expect(
    page.getByText(/removed the conversation name “Renamed words”/),
  ).toBeVisible();
  await page.reload();
  await expect(
    page.getByText(/removed the conversation name “Renamed words”/),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name: "Ben Okafor, Cho Min-jun" }),
  ).toBeVisible();
  await page.getByRole("button", { name: /Details for Ben Okafor/ }).click();
  await page.getByRole("button", { name: "Edit conversation name" }).click();
  await page.getByLabel("Conversation name", { exact: true }).fill("New words");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByRole("link", { name: "New words" })).toBeVisible();
  await page.getByRole("button", { name: "Close details" }).click();
  await expect(
    page.getByText(/named the conversation “New words”/),
  ).toBeVisible();
  await page.reload();
  await expect(page.getByRole("link", { name: "New words" })).toBeVisible();
});

test("naming a preview and changing recipients saves only the draft", async ({
  page,
  world,
}) => {
  await page.goto("/");
  const before = await world.snapshot();
  await page.getByRole("button", { name: "New message", exact: true }).click();
  const to = page.getByRole("combobox", { name: "To:" });
  await to.fill("Ben");
  await page.getByRole("option", { name: "Ben Okafor" }).click();
  await to.fill("Cho");
  await page.getByRole("option", { name: "Cho Min-jun" }).click();
  await page
    .getByLabel("Name this group DM (optional)")
    .fill("Unsent group name");
  await page.getByRole("button", { name: "Remove Cho Min-jun" }).click();
  await to.fill("Dia");
  await page.getByRole("option", { name: "Dia Kapoor", exact: true }).click();
  await expect(page.getByLabel("Name this group DM (optional)")).toHaveValue(
    "",
  );
  const draftId = new URL(page.url()).searchParams.get("compose")!;
  await expect
    .poll(async () => await world.composeDraftRows())
    .toEqual([
      {
        id: draftId,
        user_id: "U0000ANA",
        users: ["U0000BEN", "U0000DIA"],
        channel: "",
        name: "",
        expected_name: "",
        text: "",
        deleted: false,
        revision: expect.any(Number),
      },
    ]);
  await page.getByRole("link", { name: "#general" }).click();
  const afterCancel = await world.snapshot();
  expect(afterCancel).toEqual({
    ...before,
    composedraft: afterCancel.composedraft,
  });
});
