import { randomUUID } from "node:crypto";
import { test, expect, type Snapshot } from "./world";

const general = [
  "Welcome to Chatter! Say hi in this channel.",
  "Standup moves to 10:30 tomorrow.",
  "Lunch order closes at noon.",
];
const engineering = [
  "Deploy 412 finished: api, web.",
  "Error rate on /checkout is up since 412.",
  "Rollback done, errors are back to normal.",
];
const secret = "Secret project pineapple must not leak";

function withoutMessage(snapshot: Snapshot, text: string): Snapshot {
  return {
    ...snapshot,
    message: snapshot.message.filter((row) => row.text !== text),
  };
}

test("channel navigation shows only chronological top-level messages", async ({
  page,
  world,
}) => {
  await page.goto("/");
  const timeline = page.getByRole("region", { name: "Messages in #general" });
  for (const text of general)
    await expect(timeline.getByText(text, { exact: true })).toBeVisible();
  const content = await timeline.innerText();
  expect(content.indexOf(general[0])).toBeLessThan(content.indexOf(general[1]));
  expect(content.indexOf(general[1])).toBeLessThan(content.indexOf(general[2]));
  await expect(
    timeline.getByText("Works for me.", { exact: true }),
  ).toHaveCount(0);
  await page.getByRole("link", { name: "#engineering", exact: true }).click();
  await expect(page).toHaveURL(/channel=C0000ENG/);
  const eng = page.getByRole("region", { name: "Messages in #engineering" });
  for (const text of engineering)
    await expect(eng.getByText(text, { exact: true })).toBeVisible();
  await expect(eng.getByText("Rolling back now.", { exact: true })).toHaveCount(
    0,
  );
  await expect(eng.getByText(general[0], { exact: true })).toHaveCount(0);
  await page.getByRole("link", { name: "#general", exact: true }).click();
  await expect(timeline.getByText(general[0], { exact: true })).toBeVisible();
  await expect(timeline.getByText(engineering[0], { exact: true })).toHaveCount(
    0,
  );
  expect(await world.exists()).toBe(true);
});

test("history shows the latest 100 messages in chronological order", async ({
  page,
  world,
}) => {
  await world.addHistory();
  await page.goto("/");
  const timeline = page.getByRole("region", { name: "Messages in #general" });
  await expect(
    timeline.getByText("History fixture 104", { exact: true }),
  ).toBeVisible();
  await expect(
    timeline.getByText("History fixture 005", { exact: true }),
  ).toBeVisible();
  await expect(
    timeline.getByText("History fixture 004", { exact: true }),
  ).toHaveCount(0);
  await expect(timeline.getByText(general[0], { exact: true })).toHaveCount(0);
  const content = await timeline.innerText();
  for (let index = 5; index < 104; index++) {
    const first = `History fixture ${String(index).padStart(3, "0")}`;
    const next = `History fixture ${String(index + 1).padStart(3, "0")}`;
    expect(content.indexOf(first)).toBeGreaterThanOrEqual(0);
    expect(content.indexOf(first)).toBeLessThan(content.indexOf(next));
  }
});

test("a late history response cannot replace the newly selected channel", async ({
  page,
}) => {
  let release!: () => void;
  let intercepted!: () => void;
  let finished!: () => void;
  const completed = new Promise<void>((resolve) => {
    finished = resolve;
  });
  const pending = new Promise<void>((resolve) => {
    release = resolve;
  });
  const arrived = new Promise<void>((resolve) => {
    intercepted = resolve;
  });
  await page.route("**/ui/history**", async (route) => {
    if (
      new URL(route.request().url()).searchParams.get("channel") !== "C0000GEN"
    )
      return route.continue();
    const response = await route.fetch();
    intercepted();
    await pending;
    await route.fulfill({ response }).catch(() => {});
    finished();
  });
  try {
    await page.goto("/?channel=C0000GEN");
    await arrived;
    await page.getByRole("link", { name: "#engineering", exact: true }).click();
    const eng = page.getByRole("region", { name: "Messages in #engineering" });
    await expect(eng.getByText(engineering[0], { exact: true })).toBeVisible();
    release();
    await completed;
    await expect(eng.getByText(engineering[0], { exact: true })).toBeVisible();
    await expect(eng.getByText(general[0], { exact: true })).toHaveCount(0);
    await expect(page.getByLabel("Message #engineering")).toBeVisible();
  } finally {
    release();
  }
});

test("concurrent submissions create exactly one durable message", async ({
  page,
  world,
}) => {
  const before = await world.snapshot();
  const text = `Browser synthetic ${randomUUID()}`;
  await page.goto("/");
  await expect(
    page
      .getByRole("region", { name: "Messages in #general" })
      .getByText(general[0], { exact: true }),
  ).toBeVisible();
  let release!: () => void;
  let received!: () => void;
  const pending = new Promise<void>((resolve) => {
    release = resolve;
  });
  const arrived = new Promise<void>((resolve) => {
    received = resolve;
  });
  const posts: unknown[] = [];
  await page.route("**/ui/draft-send", async (route) => {
    posts.push(route.request().postDataJSON());
    const response = await route.fetch();
    received();
    await pending;
    await route.fulfill({ response });
  });
  try {
    const draft = page.getByLabel("Message #general");
    await draft.fill(text);
    const response = page.waitForResponse(
      (r) =>
        r.url().includes("/ui/draft-send") && r.request().method() === "POST",
    );
    const button = page.getByRole("button", { name: "Send now" });
    await button.dispatchEvent("click");
    await arrived;
    await button.dispatchEvent("click");
    await draft.press("Enter");
    release();
    const body = (await (await response).json()) as {
      ok: boolean;
      channel: string;
      ts: string;
    };
    expect(body.ok).toBe(true);
    expect(body.channel).toBe("C0000GEN");
    await expect(
      page
        .getByRole("region", { name: "Messages in #general" })
        .getByText(text, { exact: true }),
    ).toHaveCount(1);
    const after = await world.snapshot();
    const rows = after.message.filter((row) => row.text === text);
    expect(rows).toHaveLength(1);
    expect(rows[0]).toMatchObject({
      channel_id: "C0000GEN",
      user_id: "U0000ANA",
      thread_ts: null,
    });
    expect(String(rows[0].ts)).toBe(body.ts.replace(".", ""));
    // Posting also moves the sender's own read marker.
    expect({
      ...withoutMessage(after, text),
      draft: before.draft,
      read_marker: before.read_marker,
    }).toEqual(before);
    expect(await world.draftRows()).toEqual([
      {
        user_id: "U0000ANA",
        channel_id: "C0000GEN",
        thread_ts: "",
        text: "",
        blocks: null,
        revision: 2,
        updated_us: expect.any(Number),
      },
    ]);
    expect(posts).toEqual([
      {
        channel: "C0000GEN",
        text,
        blocks: [
          {
            type: "rich_text",
            elements: [
              { type: "rich_text_section", elements: [{ type: "text", text }] },
            ],
          },
        ],
        revision: 1,
      },
    ]);
    await page.reload();
    await expect(
      page
        .getByRole("region", { name: "Messages in #general" })
        .getByText(text, { exact: true }),
    ).toHaveCount(1);
    expect(await world.snapshot()).toEqual(after);
    expect(
      await page.evaluate(
        (value) => JSON.stringify(localStorage).includes(value),
        text,
      ),
    ).toBe(false);
  } finally {
    release();
  }
});

test("a failed send retains the draft and leaves the database unchanged", async ({
  page,
  world,
}) => {
  const before = await world.snapshot();
  await page.goto("/");
  const text = `Failed synthetic ${randomUUID()}`;
  await page.route("**/ui/draft-send", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ ok: false, error: "is_archived" }),
    }),
  );
  const draft = page.getByLabel("Message #general");
  await draft.fill(text);
  await expect.poll(async () => (await world.draftRows())[0]?.text).toBe(text);
  const withDraft = await world.snapshot();
  await page.getByRole("button", { name: "Send now" }).click();
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(draft).toHaveText(text);
  expect(await world.snapshot()).toEqual(withDraft);
  expect(withDraft.message).toEqual(before.message);
});

test("invalid and inaccessible private channels do not reveal private data", async ({
  page,
  request,
  world,
}) => {
  expect(await world.exists()).toBe(true);
  const bootstrap = await (await request.get("/ui/bootstrap")).text();
  const channels = await (
    await request.get(
      "/api/conversations.list?types=public_channel,private_channel",
    )
  ).text();
  for (const body of [bootstrap, channels]) {
    expect(body).not.toContain("CSECRET");
    expect(body).not.toContain("secret-pineapple");
    expect(body).not.toContain(secret);
  }
  for (const channel of ["CINVALID", "CSECRET"]) {
    await page.goto(`/?channel=${channel}`);
    await expect(
      page.getByRole("link", { name: "#general", exact: true }),
    ).toBeVisible();
    await expect(page.getByText(secret, { exact: true })).toHaveCount(0);
    await expect(page.getByText("secret-pineapple")).toHaveCount(0);
  }
});

test("stopping a world removes it and a reset starts from seed", async ({
  page,
  world,
  newWorld,
}) => {
  const text = `Reset synthetic ${randomUUID()}`;
  await page.goto("/");
  await page.getByLabel("Message #general").fill(text);
  await page.getByRole("button", { name: "Send now" }).click();
  await expect(page.getByText(text, { exact: true })).toBeVisible();
  expect(
    (await world.snapshot()).message.some((row) => row.text === text),
  ).toBe(true);
  await world.stop();
  expect(await world.exists()).toBe(false);
  const fresh = await newWorld();
  expect(
    (await fresh.snapshot()).message.some((row) => row.text === text),
  ).toBe(false);
  await page.reload();
  await expect(page.getByText(general[0], { exact: true })).toBeVisible();
  await expect(page.getByText(text, { exact: true })).toHaveCount(0);
});
