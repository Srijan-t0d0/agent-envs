import { test, expect } from "./world";
import { preferDisplayNames } from "./steps";

test("display-name search sends to the matched recipient", async ({
  page,
  world,
}) => {
  await world.addDisplayNameFixture();
  await preferDisplayNames(page);
  await page.goto("/");
  await page.getByRole("button", { name: "New message", exact: true }).click();
  const input = page.getByRole("combobox", { name: "To:" });
  for (const query of ["ben", "Okafor", "tAnGeRiNe"]) {
    await input.fill(query);
    await expect(
      page.getByRole("option", { name: "Tangerine Voyager" }),
    ).toBeVisible();
  }
  await input.press("Enter");
  await expect(
    page.getByRole("button", { name: "Remove Tangerine Voyager" }),
  ).toBeVisible();
  const editor = page.getByLabel("Message Tangerine Voyager");
  await expect(editor).toBeEnabled();
  await editor.fill("Display-name target");
  await editor.press("Enter");
  await expect(
    page.getByText("Display-name target", { exact: true }),
  ).toBeVisible();
  await expect
    .poll(() => new URL(page.url()).searchParams.get("channel"))
    .toMatch(/^[DG]/);
  const channel = new URL(page.url()).searchParams.get("channel");
  expect(
    (await world.memberRows())
      .filter((row) => row.channel_id === channel)
      .map((row) => row.user_id)
      .sort(),
  ).toEqual(["U0000ANA", "U0000BEN"]);
  expect(
    (await world.snapshot()).message
      .filter((row) => row.text === "Display-name target")
      .map((row) => [row.channel_id, row.user_id]),
  ).toEqual([[channel, "U0000ANA"]]);
});

test("recipient keyboard selection, removal, search and escape", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("button", { name: "New message", exact: true }).click();
  const input = page.getByRole("combobox", { name: "To:" });
  await expect(input).toBeFocused();
  await input.fill("no-such-person");
  await expect(page.getByRole("status")).toContainText("No people found");
  await input.fill("Ben");
  await input.press("ArrowDown");
  await input.press("ArrowUp");
  await input.press("Enter");
  await expect(
    page.getByRole("button", { name: "Remove Ben Okafor" }),
  ).toBeVisible();
  await expect(input).toHaveAttribute("aria-disabled", "false");
  await expect(page.getByLabel("Message Ben Okafor")).toBeEnabled();
  await input.press("Backspace");
  await expect(
    page.getByRole("button", { name: "Remove Ben Okafor" }),
  ).toHaveCount(0);
  await input.press("Escape");
  await expect(input).toHaveAttribute("aria-expanded", "false");
  await page.getByRole("link", { name: "#engineering", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "Details for engineering" }),
  ).toBeVisible();
});

test("one-to-one message persists after reload", async ({ page, world }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "New message", exact: true }).click();
  await page
    .getByLabel("Message (select a recipient first)")
    .fill("One-to-one picker message");
  const input = page.getByRole("combobox", { name: "To:" });
  await input.fill("Ben");
  await input.press("Enter");
  const editor = page.getByLabel("Message Ben Okafor");
  await expect(editor).toBeEnabled();
  await expect(editor).toHaveText("One-to-one picker message");
  await editor.press("Enter");
  await expect(
    page.getByText("One-to-one picker message", { exact: true }),
  ).toBeVisible();
  await expect
    .poll(() => new URL(page.url()).searchParams.get("channel"))
    .toMatch(/^[DG]/);
  const channel = new URL(page.url()).searchParams.get("channel");
  expect(
    (await world.snapshot()).message.filter(
      (row) =>
        row.channel_id === channel && row.text === "One-to-one picker message",
    ),
  ).toHaveLength(1);
  await page.reload();
  await expect(
    page.getByText("One-to-one picker message", { exact: true }),
  ).toBeVisible();
  const timeline = page.getByRole("region", { name: "Messages in Ben Okafor" });
  await expect(
    timeline.getByText(
      "This conversation is just between Ben Okafor and you. Check out their profile to learn more about them.",
    ),
  ).toHaveCount(1);
  const profile = timeline.getByRole("button", { name: "View profile" });
  await profile.focus();
  await profile.press("Enter");
  await expect(
    page.getByRole("heading", { name: "Ben Okafor", exact: true }),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(profile).toBeFocused();
});

test("DM intro appears once only after reaching the start of paged history", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("button", { name: "New message", exact: true }).click();
  await page.getByRole("combobox", { name: "To:" }).fill("Ben");
  await page.getByRole("option", { name: "Ben Okafor" }).click();
  await page.getByLabel("Message Ben Okafor").fill("Seed DM");
  await page.getByLabel("Message Ben Okafor").press("Enter");
  await expect(page.getByText("Seed DM", { exact: true })).toBeVisible();
  await expect
    .poll(() => new URL(page.url()).searchParams.get("channel"))
    .toMatch(/^[DG]/);
  await page.route("**/ui/history**", async (route) => {
    const cursor = new URL(route.request().url()).searchParams.get("cursor");
    await route.fulfill({
      json: {
        ok: true,
        messages: [
          {
            ts: cursor ? "1793440000.000001" : "1793440001.000001",
            user: "U0000ANA",
            text: cursor ? "Old DM" : "New DM",
          },
        ],
        has_more: !cursor,
        response_metadata: { next_cursor: cursor ? "" : "next" },
      },
    });
  });
  await page.reload();
  const timeline = page.getByRole("region", { name: "Messages in Ben Okafor" });
  await expect(timeline.getByText("Old DM")).toBeVisible();
  await expect(timeline.getByText("New DM")).toBeVisible();
  await expect(
    timeline.getByRole("button", { name: "View profile" }),
  ).toHaveCount(1);
  const order = await timeline
    .locator(".empty-channel, [data-message-ts]")
    .evaluateAll((nodes) => nodes.map((node) => node.textContent));
  expect(order[0]).toContain(
    "This conversation is just between Ben Okafor and you",
  );
  expect(order[1]).toContain("Old DM");
});

test("rejected recipient is shown without leaving the picker", async ({
  page,
}) => {
  await page.goto("/");
  await page.route("**/api/conversations.open", (route) =>
    route.fulfill({ json: { ok: false, error: "user_not_found" } }),
  );
  await page.getByRole("button", { name: "New message", exact: true }).click();
  const draft = page.getByLabel("Message (select a recipient first)");
  await draft.fill("Draft survives rejection");
  const input = page.getByRole("combobox", { name: "To:" });
  await input.fill("Ben");
  await input.press("Enter");
  await expect(page.getByRole("alert")).toContainText("user_not_found");
  await expect(page.getByLabel("Message Ben Okafor")).toHaveText(
    "Draft survives rejection",
  );
  await expect(
    page.getByRole("heading", { name: "New message" }),
  ).toBeVisible();
});

test("lost atomic send response locks the picker without retrying", async ({
  page,
  world,
}) => {
  await page.goto("/");
  await expect(page.getByRole("link", { name: "#general" })).toBeVisible();
  const before = await world.snapshot();
  let writes = 0;
  await page.route("**/ui/compose-send", async (route) => {
    writes++;
    await route.fetch();
    await route.abort();
  });
  await page.getByRole("button", { name: "New message", exact: true }).click();
  const draft = page.getByLabel("Message (select a recipient first)");
  await draft.fill("Unknown open keeps this draft");
  await page.getByRole("combobox", { name: "To:" }).fill("Ben");
  await page.getByRole("option", { name: "Ben Okafor" }).click();
  const editor = page.getByLabel("Message Ben Okafor");
  await expect(editor).toHaveText("Unknown open keeps this draft");
  const draftId = new URL(page.url()).searchParams.get("compose");
  await editor.press("Enter");
  await expect(page.getByText(/Send outcome unknown/)).toBeVisible();
  await expect(editor).toHaveText("Unknown open keeps this draft");
  await editor.press("Enter");
  await expect(page.getByRole("combobox", { name: "To:" })).toHaveAttribute(
    "aria-disabled",
    "true",
  );
  expect(writes).toBe(1);
  const after = await world.snapshot();
  expect(after.channel).not.toEqual(before.channel);
  const messages = after.message.filter(
    (row) => row.text === "Unknown open keeps this draft",
  );
  expect(messages).toHaveLength(1);
  expect(
    (await world.memberRows())
      .filter((row) => row.channel_id === messages[0].channel_id)
      .map((row) => row.user_id)
      .sort(),
  ).toEqual(["U0000ANA", "U0000BEN"]);
  expect(
    (await world.composeDraftRows()).find((row) => row.id === draftId),
  ).toMatchObject({
    deleted: true,
    text: "",
  });
});
