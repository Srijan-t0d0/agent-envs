import { randomUUID } from "node:crypto";
import { test, expect } from "./world";
import { openChannelBrowser } from "./steps";
import { webPort } from "../dev-config";

const welcome = "Welcome to Chatter! Say hi in this channel.";

test("workspace rejects an invalid bootstrap display name", async ({
  page,
}) => {
  await page.route("**/ui/bootstrap", async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    body.users[0].display_name = null;
    await route.fulfill({ response, json: body });
  });
  await page.goto("/");
  await expect(page.getByRole("alert")).toHaveText(
    "The server returned an invalid response.",
  );
});

test("workspace rejects an invalid frozen world time", async ({ page }) => {
  await page.route("**/ui/bootstrap", async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    body.world_time = null;
    await route.fulfill({ response, json: body });
  });
  await page.goto("/");
  await expect(page.getByRole("alert")).toHaveText("Invalid workspace time.");
});

test("a committed send with a dropped response keeps its draft and never retries", async ({
  page,
  world,
}) => {
  await page.goto("/");
  await expect(page.getByText(welcome, { exact: true })).toBeVisible();
  const text = `Unconfirmed synthetic ${randomUUID()}`;
  let posts = 0;
  await page.route("**/ui/draft-send", async (route) => {
    posts++;
    const response = await route.fetch();
    expect((await response.json()).ok).toBe(true);
    await route.abort("connectionfailed");
  });
  await page.getByLabel("Message #general").fill(text);
  await page.getByRole("button", { name: "Send now" }).click();
  await expect(page.getByRole("alert")).toContainText(
    "may already have been saved",
  );
  await expect(page.getByLabel("Message #general")).toHaveText(text);
  const rows = (await world.snapshot()).message.filter((m) => m.text === text);
  expect(rows).toHaveLength(1);
  expect(rows[0]).toMatchObject({
    channel_id: "C0000GEN",
    user_id: "U0000ANA",
  });
  await page.reload();
  await expect(
    page
      .getByRole("region", { name: "Messages in #general" })
      .getByText(text, { exact: true }),
  ).toHaveCount(1);
  expect(posts).toBe(1);
});

test("a send completing after navigation cannot alter the other channel", async ({
  page,
  world,
}) => {
  await page.goto("/");
  await expect(page.getByText(welcome, { exact: true })).toBeVisible();
  const text = `Late send synthetic ${randomUUID()}`;
  let release!: () => void;
  let committed!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  const saved = new Promise<void>((resolve) => {
    committed = resolve;
  });
  await page.route("**/ui/draft-send", async (route) => {
    const response = await route.fetch();
    committed();
    await held;
    await route.fulfill({ response });
  });
  try {
    await page.getByLabel("Message #general").fill(text);
    await page.getByRole("button", { name: "Send now" }).click();
    await saved;
    await page.getByRole("link", { name: "#engineering", exact: true }).click();
    await page
      .getByLabel("Message #engineering")
      .fill("Unsent engineering draft");
    const response = page.waitForResponse("**/ui/draft-send");
    release();
    await response;
    await expect(page.getByLabel("Message #engineering")).toHaveText(
      "Unsent engineering draft",
    );
    await expect(
      page
        .getByRole("region", { name: "Messages in #engineering" })
        .getByText(text, { exact: true }),
    ).toHaveCount(0);
    await page.getByRole("link", { name: "#general", exact: true }).click();
    await expect(
      page
        .getByRole("region", { name: "Messages in #general" })
        .getByText(text, { exact: true }),
    ).toHaveCount(1);
    await expect(page.getByLabel("Message #general")).toHaveText("");
    expect(
      (await world.snapshot()).message.filter((m) => m.text === text),
    ).toHaveLength(1);
  } finally {
    release();
  }
});

test("history failures and invalid timestamps are recoverable and clear the old channel", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.getByText(welcome, { exact: true })).toBeVisible();
  await page.route("**/ui/history**", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        ok: true,
        messages: [
          {
            ts: "999999999999999.000000",
            user: "U0000ANA",
            text: "Invalid date",
          },
        ],
        has_more: false,
        response_metadata: { next_cursor: "" },
      }),
    }),
  );
  await page.getByRole("link", { name: "#engineering", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText(
    "Invalid message timestamp",
  );
  await expect(page.getByText(welcome, { exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Send now" })).toBeDisabled();
  await page.unroute("**/ui/history**");
  await page.getByRole("button", { name: "Reload history" }).click();
  await expect(
    page.getByText("Deploy 412 finished: api, web.", { exact: true }),
  ).toBeVisible();
});

test("empty histories and empty intermediate channel pages are supported", async ({
  page,
}) => {
  let pages = 0;
  let emptyPage = false;
  await page.route("**/api/conversations.list**", async (route) => {
    const url = new URL(route.request().url());
    url.searchParams.set("limit", "1");
    url.searchParams.set("exclude_archived", "true");
    const response = await route.fetch({ url: url.toString() });
    const body = await response.json();
    pages++;
    if (!body.channels.length && body.response_metadata.next_cursor)
      emptyPage = true;
    await route.fulfill({ response });
  });
  await page.route("**/ui/history**", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        ok: true,
        messages: [],
        has_more: false,
        response_metadata: { next_cursor: "" },
      }),
    }),
  );
  await page.goto("/");
  await expect(
    page.getByText("This is the very beginning of the #general channel."),
  ).toBeVisible();
  await expect(page.getByLabel("Message #general")).toBeEnabled();
  const channels = await openChannelBrowser(page);
  await expect(
    channels.getByRole("link").filter({ hasText: "# random" }),
  ).toBeVisible();
  expect(pages).toBeGreaterThan(1);
  expect(emptyPage).toBe(true);
  await page.unrouteAll({ behavior: "wait" });
});

test("the credential proxy rejects cross-origin requests and hides server fixtures", async ({
  page,
  request,
}) => {
  await page.goto("/");
  await expect(page.getByText(welcome, { exact: true })).toBeVisible();
  for (const file of [
    "/tests/world.ts",
    "/tests/world.py",
    "/tests/world.ts?raw",
    "/tests/world.py?raw",
    "/dev-config.ts",
    "/dev-config.ts?raw",
    "/vite.config.ts?raw",
    "/playwright.config.ts?raw",
    "/README.md",
    "/README.md?raw",
  ]) {
    const response = await request.get(file);
    expect(response.status()).toBeGreaterThanOrEqual(400);
    expect(await response.text()).not.toContain("xoxp-ana");
  }
  for (const [name, value] of Object.entries({
    Origin: "https://example.invalid",
    Host: `example.invalid:${webPort}`,
    "Sec-Fetch-Site": "cross-site",
  })) {
    const hostile = await request.get("/api/auth.test", {
      headers: { [name]: value },
    });
    expect(hostile.status()).toBe(403);
  }
  const bootstrap = await request.get("/ui/bootstrap");
  const payload = await bootstrap.text();
  expect(payload).not.toMatch(/xox[pb]-|"token"|"channel"/);
  const sentHeaders: string[] = [];
  page.on("request", (r) => {
    if (r.url().includes("/api/"))
      sentHeaders.push(JSON.stringify(r.headers()));
  });
  await page.getByRole("link", { name: "#engineering", exact: true }).click();
  await expect(
    page.getByText("Deploy 412 finished: api, web.", { exact: true }),
  ).toBeVisible();
  expect(sentHeaders.join("")).not.toMatch(/xoxp-|authorization/i);
  expect(
    await page.evaluate(() =>
      JSON.stringify({ local: localStorage, session: sessionStorage }),
    ),
  ).not.toContain("xoxp-");
});
