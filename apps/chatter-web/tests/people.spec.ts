import { test, expect } from "./world";

test("directory search, profile and details members", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Directories" }).click();
  await page.reload();
  await expect(
    page.getByRole("heading", { name: "Directories" }),
  ).toBeVisible();
  await page.getByLabel("Search people").fill("Ben");
  await expect(page.getByRole("button", { name: /Ben Okafor/ })).toBeVisible();
  await page.getByRole("button", { name: /Ben Okafor/ }).click();
  await expect(page.getByRole("heading", { name: "Ben Okafor" })).toBeVisible();
  await page.getByRole("button", { name: "Message", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "Remove Ben Okafor" }),
  ).toBeVisible();
  await page.getByRole("link", { name: "#general" }).click();
  await page.getByRole("button", { name: /^View all 4 members/ }).click();
  const dialog = page.getByRole("dialog");
  await expect(
    dialog.getByRole("button", { name: "Ben Okafor" }),
  ).toBeVisible();
  await dialog.getByLabel("Find people").fill("Ben");
  await expect(dialog.getByRole("button", { name: "Ana Silva" })).toHaveCount(
    0,
  );
  await dialog.getByRole("button", { name: "Ben Okafor" }).click();
  await expect(
    dialog.getByRole("heading", { name: "Ben Okafor" }),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(
    dialog.getByRole("button", { name: "Ben Okafor" }),
  ).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(dialog).not.toBeVisible();
  await page.reload();
  await page.getByRole("button", { name: "Details for general" }).click();
  await expect(
    page.getByRole("dialog").getByText("Channel name", { exact: true }),
  ).toBeVisible();
});

test("directory uses persisted profile fields, title filter and restores focus", async ({
  page,
  world,
}) => {
  await world.addProfileFixture();
  const before = await world.snapshot();
  await page.goto("/");
  await page.getByRole("button", { name: "Directories" }).click();
  await page.getByLabel("Title").selectOption("Engineer");
  const ben = page.getByRole("button", { name: /Ben Okafor/ });
  await expect(ben).toBeVisible();
  await expect(page.locator(".person-card")).toHaveCount(1);
  await page.getByLabel("Search people").fill("missing");
  await page.getByLabel("Search people").press("Enter");
  await expect(page.getByRole("status")).toHaveText("No people found.");
  await page.getByLabel("Search people").fill("Ben");
  await page.getByLabel("Search people").press("Enter");
  await ben.click();
  await expect(
    page.getByRole("link", { name: "ben@example.test" }),
  ).toHaveAttribute("href", "mailto:ben%40example.test");
  await expect(page.getByText("555-0100")).toBeVisible();
  const bootstrap = await (await page.request.get("/ui/bootstrap")).json();
  const localTime = new Intl.DateTimeFormat("en-US", {
    hour: "numeric",
    minute: "2-digit",
    timeZone: "UTC",
  }).format(new Date((bootstrap.world_time + 19800) * 1000));
  await expect(page.getByText(`${localTime} local time`)).toHaveAttribute(
    "title",
    "India Standard Time",
  );
  await expect(
    page.getByRole("button", { name: "Back to people" }),
  ).toBeFocused();
  await expect(page.getByRole("button", { name: "VIP" })).toHaveAttribute(
    "aria-pressed",
    "false",
  );
  await expect(page.getByText(/Focused/)).toBeVisible();
  await page.context().grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.getByRole("button", { name: "Copy email address" }).click();
  await expect(page.getByRole("status")).toHaveText("Email address copied.");
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(
    "ben@example.test",
  );
  await page.evaluate(() => {
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText: () => Promise.reject(new Error("Denied")) },
    });
  });
  await page.getByRole("button", { name: "Copy email address" }).click();
  await expect(page.getByRole("alert")).toHaveText(
    "Could not copy. Select and copy the email address.",
  );
  await page.keyboard.press("Escape");
  await expect(ben).toBeFocused();
  expect(await world.snapshot()).toEqual(before);
});

test("directory sorts and filters modeled user types without writes", async ({
  page,
  world,
}) => {
  const before = await world.snapshot();
  await page.goto("/");
  await page.getByRole("button", { name: "Directories" }).click();
  const cards = page.locator(".person-card strong");
  await expect(cards.first()).toBeVisible();
  const recommended = await cards.allTextContents();
  expect(recommended).toEqual([
    "Ana Silva",
    "Ben Okafor",
    "Cho Min-jun",
    "Dia Kapoor",
  ]);
  await expect(page.getByLabel("Sort")).toHaveValue("recommended");
  await expect(page.getByText("That’s you!")).toBeVisible();
  await page.getByLabel("Sort").selectOption("ascending");
  const ascending = await cards.allTextContents();
  expect(ascending).toEqual([...ascending].sort((a, b) => a.localeCompare(b)));
  await page.getByLabel("Sort").selectOption("descending");
  expect(await cards.allTextContents()).toEqual([...ascending].reverse());
  await expect(page.getByText("App", { exact: true })).toHaveCount(0);
  await page.getByLabel("Search people").fill("no-such-user");
  await expect(cards.first()).toBeVisible();
  await page.getByLabel("Search people").press("Enter");
  await expect(page.getByRole("status")).toHaveText("No people found.");
  await expect(page.getByLabel("Sort")).toHaveValue("relevant");
  await expect(
    page.getByRole("option", { name: "Most relevant" }),
  ).toBeAttached();
  await page.getByLabel("Search people").fill("");
  await expect(page.getByLabel("Sort")).toHaveValue("descending");
  await expect(cards.first()).toBeVisible();
  expect(await world.snapshot()).toEqual(before);
});

test("account type filters use persisted roles and invited status without writes", async ({
  page,
  world,
}) => {
  await world.addDirectoryRolesFixture();
  const before = await world.snapshot();
  await page.goto("/");
  await page.getByRole("button", { name: "Directories" }).click();
  const cards = page.locator(".person-card strong");
  await expect(cards).toHaveText([
    "Ana Silva",
    "Ben Okafor",
    "Cho Min-jun",
    "Dia Kapoor",
    "Regular User",
  ]);
  await expect(page.getByText("Invited member")).toBeVisible();
  const more = page.getByText("More", { exact: true });
  await more.click();
  const account = page.getByLabel("Account type");
  await expect(account).toHaveValue("all");
  await expect(
    page.getByRole("button", { name: "Celebration filter (not available)" }),
  ).toBeDisabled();
  await account.selectOption("owners");
  await expect(cards).toHaveText(["Ana Silva"]);
  await account.selectOption("admins");
  await expect(cards).toHaveText(["Ben Okafor"]);
  await account.selectOption("guests");
  await expect(cards).toHaveText(["Cho Min-jun"]);
  await account.selectOption("regular");
  await expect(cards).toHaveText(["Regular User"]);
  await account.selectOption("deactivated");
  await expect(cards).toHaveText(["Former User"]);
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: /Former User/ }).click();
  await expect(
    page.getByRole("button", { name: "Deactivated account" }),
  ).toBeDisabled();
  await expect(
    page.getByRole("button", { name: "Deactivated account" }),
  ).toHaveAttribute("title", "Deactivated account");
  await page.keyboard.press("Escape");
  await more.click();
  await account.selectOption("invited");
  await expect(cards).toHaveText(["Dia Kapoor"]);
  await page.keyboard.press("Escape");
  await expect(more).toBeFocused();
  await page.getByRole("button", { name: /Dia Kapoor/ }).click();
  await expect(page.getByText("Invited member", { exact: true })).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Message", exact: true }),
  ).toBeEnabled();
  await page.keyboard.press("Escape");
  await more.click();
  await account.selectOption("all");
  await expect(cards).toHaveCount(5);
  expect(await world.snapshot()).toEqual(before);
});

test("directory reports read failure and retries", async ({ page }) => {
  await page.goto("/");
  await page.route("**/api/users.list?*", (route) => route.abort());
  await page.getByRole("button", { name: "Directories" }).click();
  await expect(page.getByRole("alert")).toBeVisible();
  await page.unroute("**/api/users.list?*");
  await page.getByRole("button", { name: "Retry" }).click();
  await expect(page.getByRole("button", { name: /Ben Okafor/ })).toBeVisible();
  await page.getByLabel("Search people").fill("not-a-person");
  await page.getByLabel("Search people").press("Enter");
  await expect(page.getByText("No people found.")).toBeVisible();
});

test("profile loading and retry preserve the selected person", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Directories" }).click();
  await page.route("**/api/users.info?*", (route) => route.abort());
  await page.getByRole("button", { name: /Ben Okafor/ }).click();
  await expect(page.getByRole("alert")).toBeVisible();
  await page.unroute("**/api/users.info?*");
  await page.getByRole("button", { name: "Retry" }).click();
  await expect(page.getByRole("heading", { name: "Ben Okafor" })).toBeVisible();
});

test("profile links to existing shared DMs without writes", async ({
  page,
  world,
}) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Directories" }).click();
  await page.getByRole("button", { name: /Ben Okafor/ }).click();
  await expect(page.getByRole("heading", { name: "Ben Okafor" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Recent DMs" })).toHaveCount(
    0,
  );
  await page.getByRole("button", { name: "New message", exact: true }).click();
  await page.getByRole("combobox", { name: "To:" }).fill("Ben");
  await page.getByRole("option", { name: "Ben Okafor" }).click();
  await page.getByRole("combobox", { name: "To:" }).fill("Cho");
  await page.getByRole("option", { name: "Cho Min-jun" }).click();
  await page
    .getByLabel("Message Ben Okafor, Cho Min-jun")
    .fill("Private group fixture");
  await page.getByLabel("Message Ben Okafor, Cho Min-jun").press("Enter");
  await expect(page.getByText("Private group fixture")).toBeVisible();
  await expect
    .poll(() => new URL(page.url()).searchParams.get("channel"))
    .toMatch(/^G/);
  const group = new URL(page.url()).searchParams.get("channel");
  const beforeGroup = await world.snapshot();
  await page.getByRole("button", { name: "Directories" }).click();
  await page.getByRole("button", { name: /Ben Okafor/ }).click();
  await expect(page.getByRole("heading", { name: "Ben Okafor" })).toBeVisible();
  await expect(page.getByText("Private group fixture")).toHaveCount(0);
  await expect(
    page.getByText("Secret project pineapple must not leak"),
  ).toHaveCount(0);
  await page.getByRole("button", { name: "Ben Okafor, Cho Min-jun" }).click();
  await expect
    .poll(() => new URL(page.url()).searchParams.get("channel"))
    .toBe(group);
  await expect(page.getByText("Private group fixture")).toBeVisible();
  expect(await world.snapshot()).toEqual(beforeGroup);
  await page.getByRole("button", { name: "Directories" }).click();
  await page.getByRole("button", { name: /Ben Okafor/ }).click();
  await page.getByRole("button", { name: "Message", exact: true }).click();
  await page
    .getByLabel("Message Ben Okafor")
    .fill("Existing profile conversation");
  await page.getByLabel("Message Ben Okafor").press("Enter");
  await expect(page.getByText("Existing profile conversation")).toBeVisible();
  await expect
    .poll(() => new URL(page.url()).searchParams.get("channel"))
    .toMatch(/^D/);
  const channel = new URL(page.url()).searchParams.get("channel");
  const before = await world.snapshot();
  await page.getByRole("button", { name: "Directories" }).click();
  await page.getByRole("button", { name: /Ben Okafor/ }).click();
  const recent = page
    .locator("section")
    .filter({ has: page.getByRole("heading", { name: "Recent DMs" }) })
    .last();
  await expect(
    recent.getByRole("button", { name: "Ben Okafor", exact: true }),
  ).toBeVisible();
  await recent.getByRole("button", { name: "Ben Okafor", exact: true }).click();
  await expect
    .poll(() => new URL(page.url()).searchParams.get("channel"))
    .toBe(channel);
  await expect(page.getByText("Existing profile conversation")).toBeVisible();
  expect(await world.snapshot()).toEqual(before);
});

test("profile excludes outsider and unrelated group DMs", async ({
  page,
  world,
}) => {
  await world.addProfileGroupFixtures();
  const before = await world.snapshot();
  await page.goto("/");
  await page.getByRole("button", { name: "Directories" }).click();
  await page.getByRole("button", { name: /Ben Okafor/ }).click();
  await expect(page.getByRole("heading", { name: "Ben Okafor" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Recent DMs" })).toHaveCount(
    0,
  );
  await expect(page.getByText(/Private fixture/)).toHaveCount(0);
  expect(await world.snapshot()).toEqual(before);
});

test("late profile response cannot replace later navigation", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Directories" }).click();
  let release!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  let started!: () => void;
  const requested = new Promise<void>((resolve) => {
    started = resolve;
  });
  await page.route("**/api/users.info?*", async (route) => {
    started();
    await held;
    await route.continue().catch(() => {});
  });
  await page.getByRole("button", { name: /Ben Okafor/ }).click();
  await requested;
  await page.getByRole("link", { name: "#engineering", exact: true }).click();
  release();
  await expect(
    page.getByRole("button", { name: "Details for engineering" }),
  ).toBeVisible();
  await expect(page.getByRole("heading", { name: "Ben Okafor" })).toHaveCount(
    0,
  );
});

test("details read failure offers recovery", async ({ page }) => {
  await page.goto("/");
  await page.route("**/api/conversations.info?*", (route) => route.abort());
  await page.getByRole("button", { name: "Details for general" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByRole("alert")).toBeVisible();
  await page.unroute("**/api/conversations.info?*");
  await dialog.getByRole("button", { name: "Retry" }).click();
  await expect(dialog.getByText("Channel name", { exact: true })).toBeVisible();
});
