import { test, expect } from "./world";

async function select(page: import("@playwright/test").Page, name: string) {
  await page.getByRole("combobox", { name: "To:" }).fill(name);
  await page.getByRole("option", { name, exact: true }).click();
}

test("cancel and changing recipients create no conversations; send creates only the final group", async ({
  page,
  world,
}) => {
  await page.goto("/");
  const before = await world.snapshot();
  const membersBefore = await world.memberRows();
  await page.getByRole("button", { name: "New message", exact: true }).click();
  await select(page, "Ben Okafor");
  await expect(page.getByLabel("Message Ben Okafor")).toBeEnabled();
  await select(page, "Cho Min-jun");
  await expect(
    page.getByLabel("Message Ben Okafor, Cho Min-jun"),
  ).toBeEnabled();
  await page.getByRole("button", { name: "Remove Ben Okafor" }).click();
  await expect(page.getByLabel("Message Cho Min-jun")).toBeEnabled();
  await page.getByRole("link", { name: "#engineering", exact: true }).click();
  expect((await world.snapshot()).channel).toEqual(before.channel);
  expect(await world.memberRows()).toEqual(membersBefore);
  await page.getByRole("button", { name: "New message", exact: true }).click();
  await select(page, "Ben Okafor");
  await select(page, "Cho Min-jun");
  await page
    .getByLabel("Message Ben Okafor, Cho Min-jun")
    .fill("Only final group");
  await page.getByLabel("Message Ben Okafor, Cho Min-jun").press("Enter");
  await expect(
    page.getByText("Only final group", { exact: true }),
  ).toBeVisible();
  await expect
    .poll(() => new URL(page.url()).searchParams.get("channel"))
    .toMatch(/^[DG]/);
  const id = new URL(page.url()).searchParams.get("channel");
  const rows = await world.memberRows();
  expect(
    rows
      .filter((row) => row.channel_id === id)
      .map((row) => row.user_id)
      .sort(),
  ).toEqual(["U0000ANA", "U0000BEN", "U0000CHO"]);
  const after = await world.snapshot();
  expect(after.channel).not.toEqual(before.channel);
  expect(
    after.message.filter((row) => row.text === "Only final group"),
  ).toHaveLength(1);
  expect(rows.filter((row) => row.channel_id !== id)).toEqual(membersBefore);
});

test("existing conversation history previews without adding channels", async ({
  page,
  world,
}) => {
  await page.goto("/");
  await page.getByRole("button", { name: "New message", exact: true }).click();
  await select(page, "Ben Okafor");
  await page.getByLabel("Message Ben Okafor").fill("Existing preview");
  await page.getByLabel("Message Ben Okafor").press("Enter");
  await expect(
    page.getByText("Existing preview", { exact: true }),
  ).toBeVisible();
  await expect
    .poll(() => new URL(page.url()).searchParams.get("channel"))
    .toMatch(/^[DG]/);
  const before = await world.snapshot();
  await page.getByRole("link", { name: "#engineering", exact: true }).click();
  await page.getByRole("button", { name: "New message", exact: true }).click();
  await select(page, "Ben Okafor");
  await expect(
    page.getByText("Existing preview", { exact: true }),
  ).toBeVisible();
  expect((await world.snapshot()).channel).toEqual(before.channel);
});

test("late preview cannot replace newer recipients", async ({
  page,
  world,
}) => {
  await page.goto("/");
  const before = await world.snapshot();
  let release!: () => void;
  let observed!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  const started = new Promise<void>((resolve) => {
    observed = resolve;
  });
  await page.route("**/api/conversations.open", async (route) => {
    if (route.request().postDataJSON().users === "U0000BEN") {
      const response = await route.fetch();
      observed();
      await held;
      await route.fulfill({ response });
    } else await route.continue();
  });
  await page.getByRole("button", { name: "New message", exact: true }).click();
  await select(page, "Ben Okafor");
  await started;
  await select(page, "Cho Min-jun");
  await expect(
    page.getByLabel("Message Ben Okafor, Cho Min-jun"),
  ).toBeEnabled();
  release();
  await expect(
    page.getByLabel("Message Ben Okafor, Cho Min-jun"),
  ).toBeEnabled();
  expect((await world.snapshot()).channel).toEqual(before.channel);
});

for (const failure of ["user_not_found", "message_rejected"] as const) {
  test(`atomic send rejected with ${failure} preserves the draft and does not post`, async ({
    page,
    world,
  }) => {
    await page.goto("/");
    const before = await world.snapshot();
    let writes = 0;
    await page.route("**/ui/compose-send", async (route) => {
      writes++;
      await route.fulfill({ json: { ok: false, error: failure } });
    });
    await page
      .getByRole("button", { name: "New message", exact: true })
      .click();
    await select(page, "Ben Okafor");
    const editor = page.getByLabel("Message Ben Okafor");
    await editor.fill("Rejected draft");
    await expect
      .poll(async () =>
        (await world.composeDraftRows()).some(
          (row) => row.text === "Rejected draft" && !row.deleted,
        ),
      )
      .toBe(true);
    const beforeSend = await world.snapshot();
    const draftsBeforeSend = await world.composeDraftRows();
    await editor.press("Enter");
    await expect(page.getByText(new RegExp(failure))).toBeVisible();
    await expect(editor).toHaveText("Rejected draft");
    expect(writes).toBe(1);
    expect((await world.snapshot()).message).toEqual(before.message);
    expect((await world.snapshot()).channel).toEqual(before.channel);
    expect(await world.snapshot()).toEqual(beforeSend);
    expect(await world.composeDraftRows()).toEqual(draftsBeforeSend);
  });
}

test("unknown atomic send is not retried and keeps the draft", async ({
  page,
  world,
}) => {
  await page.goto("/");
  let writes = 0;
  await page.route("**/ui/compose-send", async (route) => {
    writes++;
    await route.fetch();
    await route.abort();
  });
  await page.getByRole("button", { name: "New message", exact: true }).click();
  await select(page, "Ben Okafor");
  const editor = page.getByLabel("Message Ben Okafor");
  await editor.fill("Unknown post");
  await editor.press("Enter");
  await expect(page.getByText(/Send outcome unknown/)).toBeVisible();
  await expect(editor).toHaveText("Unknown post");
  await editor.press("Enter");
  expect(writes).toBe(1);
  expect(
    (await world.snapshot()).message.filter(
      (row) => row.text === "Unknown post",
    ),
  ).toHaveLength(1);
});
