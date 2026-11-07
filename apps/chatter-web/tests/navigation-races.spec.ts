import { test, expect } from "./world";

for (const kind of ["create", "open"] as const) {
  test(`late ${kind} reconciles without changing a newer channel selection`, async ({
    page,
    world,
  }) => {
    await page.goto("/");
    await expect(page.getByRole("link", { name: "#general" })).toBeVisible();
    const before = await world.snapshot();
    let release!: () => void;
    let observed!: () => void;
    const held = new Promise<void>((resolve) => {
      release = resolve;
    });
    const started = new Promise<void>((resolve) => {
      observed = resolve;
    });
    await page.route(`**/api/conversations.${kind}`, async (route) => {
      if (kind === "open" && route.request().postDataJSON().prevent_creation)
        return route.continue();
      const response = await route.fetch();
      observed();
      await held;
      await route.fulfill({ response });
    });
    if (kind === "create") {
      await page.getByRole("button", { name: "Add channels" }).click();
      await page.getByRole("button", { name: "Create channel" }).click();
      await page.getByLabel("Channel name").fill("race-channel");
      await page.getByRole("button", { name: "Next" }).click();
      await page.getByRole("button", { name: "Create", exact: true }).click();
    } else {
      await page
        .getByRole("button", { name: "New message", exact: true })
        .click();
      await page
        .getByLabel("Message (select a recipient first)")
        .fill("Draft stays in picker");
      await page.getByRole("combobox", { name: "To:" }).fill("Ben");
      await page.getByRole("option", { name: "Ben Okafor" }).click();
      await page.getByLabel("Message Ben Okafor").press("Enter");
    }
    await started;
    expect((await world.snapshot()).channel).not.toEqual(before.channel);
    if (kind === "create")
      await page
        .getByRole("dialog")
        .getByRole("button", { name: "Close" })
        .click();
    await page.getByRole("link", { name: "#random" }).click();
    release();
    await expect(
      page.getByRole("link", {
        name: kind === "create" ? "#race-channel" : "Ben Okafor",
        exact: true,
      }),
    ).toBeVisible();
    await expect(
      page.getByRole("button", { name: "Details for random" }),
    ).toBeVisible();
    if (kind === "open") {
      await expect(page.getByLabel("Message #random")).toHaveValue("");
      await page
        .getByRole("button", { name: "New message", exact: true })
        .click();
      await expect(
        page.getByLabel("Message (select a recipient first)"),
      ).toHaveValue("Draft stays in picker");
    }
  });
}

for (const kind of ["create", "open"] as const) {
  test(`${kind} committed but failed refresh keeps the current view and requires reload`, async ({
    page,
    world,
  }) => {
    await page.goto("/");
    await expect(page.getByRole("link", { name: "#general" })).toBeVisible();
    const before = await world.snapshot();
    let writes = 0;
    await page.route(`**/api/conversations.${kind}`, async (route) => {
      if (kind === "open" && route.request().postDataJSON().prevent_creation)
        return route.continue();
      writes++;
      const response = await route.fetch();
      await page.route("**/api/conversations.list?**", (request) =>
        request.abort(),
      );
      await route.fulfill({ response });
    });
    if (kind === "create") {
      await page.getByRole("button", { name: "Add channels" }).click();
      await page.getByRole("button", { name: "Create channel" }).click();
      await page.getByLabel("Channel name").fill("failed-refresh");
      await page.getByRole("button", { name: "Next" }).click();
      await page.getByRole("button", { name: "Create", exact: true }).click();
      await expect(
        page.getByRole("dialog").getByText("# failed-refresh"),
      ).toBeVisible();
      await expect(
        page.getByRole("button", { name: "Create", exact: true }),
      ).toBeDisabled();
    } else {
      await page
        .getByRole("button", { name: "New message", exact: true })
        .click();
      await page.getByRole("combobox", { name: "To:" }).fill("Ben");
      await page.getByRole("option", { name: "Ben Okafor" }).click();
      await page.getByLabel("Message Ben Okafor").fill("refresh failure");
      await page.getByLabel("Message Ben Okafor").press("Enter");
    }
    await expect(page.getByText(/refresh failed/)).toBeVisible();
    expect((await world.snapshot()).channel).not.toEqual(before.channel);
    expect(writes).toBe(1);
    expect(new URL(page.url()).searchParams.get("channel")).toBe("C0000GEN");
  });
}

test("older workspace refresh cannot overwrite a newer snapshot", async ({
  page,
  world,
}) => {
  await page.goto("/");
  await expect(page.getByRole("link", { name: "#general" })).toBeVisible();
  const before = await world.snapshot();
  let release!: () => void;
  let observed!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  const started = new Promise<void>((resolve) => {
    observed = resolve;
  });
  let reads = 0;
  await page.route("**/api/conversations.list?**", async (route) => {
    const response = await route.fetch();
    if (++reads === 1) {
      observed();
      await held;
    }
    await route.fulfill({ response });
  });
  await page.getByRole("button", { name: "Add channels" }).click();
  await page.getByRole("button", { name: "Create channel" }).click();
  await page.getByLabel("Channel name").fill("refresh-race");
  await page.getByRole("button", { name: "Next" }).click();
  await page.getByRole("button", { name: "Create", exact: true }).click();
  await started;
  await page.getByRole("dialog").getByRole("button", { name: "Close" }).click();
  await page.getByRole("button", { name: "New message", exact: true }).click();
  await page.getByRole("combobox", { name: "To:" }).fill("Ben");
  await page.getByRole("option", { name: "Ben Okafor" }).click();
  await page.getByLabel("Message Ben Okafor").fill("newer refresh");
  await page.getByLabel("Message Ben Okafor").press("Enter");
  await expect(
    page.getByRole("link", { name: "Ben Okafor", exact: true }),
  ).toBeVisible();
  release();
  await page.getByRole("button", { name: "Add channels" }).click();
  await expect(
    page.getByRole("button", { name: "Create channel", exact: true }),
  ).toBeEnabled();
  await expect(
    page.getByRole("link", { name: "Ben Okafor", exact: true }),
  ).toBeVisible();
  await expect(page.getByRole("link", { name: "#refresh-race" })).toBeVisible();
  expect((await world.snapshot()).channel).not.toEqual(before.channel);
});
