import { test, expect } from "./world";

for (const destination of ["editor", "recipient search"] as const) {
  test(`keyboard selection focuses the editor and late preview preserves ${destination} focus`, async ({
    page,
    world,
  }) => {
    await page.goto("/");
    const opened = await page.request.post("/api/conversations.open", {
      data: { users: "U0000BEN" },
    });
    const dm = await opened.json();
    expect(dm.ok).toBe(true);
    await page.reload();
    const before = await world.snapshot();
    let arrived!: () => void, release!: () => void;
    const received = new Promise<void>((resolve) => {
      arrived = resolve;
    });
    const held = new Promise<void>((resolve) => {
      release = resolve;
    });
    await page.route("**/api/conversations.open", async (route) => {
      const result = await route.fetch();
      if (route.request().postDataJSON().prevent_creation) {
        arrived();
        await held;
      }
      await route.fulfill({ response: result });
    });
    try {
      await page
        .getByRole("button", { name: "New message", exact: true })
        .click();
      const recipient = page.getByRole("combobox", { name: "To:" });
      await recipient.fill("Ben");
      await recipient.press("Enter");
      await received;
      const editor = page.getByLabel("Message Ben Okafor");
      await expect(editor).toBeFocused();
      await page.keyboard.type("Keyboard-selected draft");
      if (destination === "recipient search") await recipient.fill("Dia");
      const history = page.waitForResponse((response) => {
        const url = new URL(response.url());
        return (
          url.pathname === "/ui/history" &&
          url.searchParams.get("channel") === dm.channel.id
        );
      });
      release();
      await history;
      await expect(editor).toBeEnabled();
      await expect(destination === "editor" ? editor : recipient).toBeFocused();
      await expect(editor).toHaveValue("Keyboard-selected draft");
      await expect
        .poll(async () =>
          (await world.composeDraftRows()).some(
            (row) => row.text === "Keyboard-selected draft",
          ),
        )
        .toBe(true);
      expect((await world.snapshot()).message).toEqual(before.message);
    } finally {
      release();
    }
  });
}

test("narrow keyboard navigation reaches drafts and the composer controls fit", async ({
  page,
  world,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  const before = await world.snapshot();
  await page.getByRole("button", { name: "New message", exact: true }).click();
  const recipient = page.getByRole("combobox", { name: "To:" });
  await recipient.fill("general");
  await recipient.press("Enter");
  const editor = page.getByLabel("Message #general");
  await expect(editor).toBeFocused();
  await page.keyboard.type("Narrow keyboard draft stays readable");
  await expect
    .poll(async () =>
      (await world.composeDraftRows()).some(
        (row) => row.text === "Narrow keyboard draft stays readable",
      ),
    )
    .toBe(true);
  const composer = page.locator(".composer-area .composer");
  const controlsFit = await composer.evaluate((element) => {
    const area = element.getBoundingClientRect();
    return [
      ...element.querySelectorAll(
        ".formatting-tools > *, .composer-actions > *",
      ),
    ].every((control) => {
      const bounds = control.getBoundingClientRect();
      return (
        bounds.left >= area.left &&
        bounds.right <= area.right &&
        bounds.bottom <= area.bottom
      );
    });
  });
  expect(controlsFit).toBe(true);
  const shortcut = page.getByRole("button", {
    name: "Drafts & sent",
    exact: true,
  });
  await expect(shortcut).toBeVisible();
  for (
    let count = 0;
    count < 60 &&
    !(await shortcut.evaluate((element) => document.activeElement === element));
    count++
  )
    await page.keyboard.press("Tab");
  await expect(shortcut).toBeFocused();
  await page.keyboard.press("Enter");
  const open = page.getByRole("button", {
    name: "Open new message draft for #general",
    exact: true,
  });
  await expect(open).toBeVisible();
  for (
    let count = 0;
    count < 60 &&
    !(await open.evaluate((element) => document.activeElement === element));
    count++
  )
    await page.keyboard.press("Tab");
  await expect(open).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(editor).toBeFocused();
  await expect(editor).toHaveValue("Narrow keyboard draft stays readable");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  expect((await world.snapshot()).message).toEqual(before.message);
});
