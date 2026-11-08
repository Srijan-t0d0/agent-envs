import { test, expect } from "./world";

const editor = (page: import("@playwright/test").Page) =>
  page.getByLabel("Message #general");

test("committed send with held response does not clear a newer draft in another tab", async ({
  page,
  context,
  world,
}) => {
  await page.goto("/");
  await editor(page).fill("Review send original");
  await expect
    .poll(
      async () =>
        (await world.draftRows()).find((r) => r.channel_id === "C0000GEN")
          ?.text,
    )
    .toBe("Review send original");
  let arrived!: () => void, release!: () => void;
  const received = new Promise<void>((r) => {
    arrived = r;
  });
  const hold = new Promise<void>((r) => {
    release = r;
  });
  await page.route("**/ui/draft-send", async (route) => {
    const response = await route.fetch();
    arrived();
    await hold;
    await route.fulfill({ response });
  });
  try {
    await page
      .getByRole("button", { name: "Send message", exact: true })
      .click();
    await received;
    expect(
      (await world.snapshot()).message.filter(
        (m) => m.text === "Review send original",
      ),
    ).toHaveLength(1);
    expect(
      (await world.draftRows()).find((r) => r.channel_id === "C0000GEN")?.text,
    ).toBe("");
    const other = await context.newPage();
    await other.goto("/");
    await editor(other).fill("Review newer draft");
    await expect
      .poll(
        async () =>
          (await world.draftRows()).find((r) => r.channel_id === "C0000GEN")
            ?.text,
      )
      .toBe("Review newer draft");
    release();
    await expect(editor(page)).toHaveValue("");
    await page.reload();
    await expect(editor(page)).toHaveValue("Review newer draft");
    expect(
      (await world.snapshot()).message.filter(
        (m) => m.text === "Review send original",
      ),
    ).toHaveLength(1);
  } finally {
    release();
  }
});

test("recovery response held across further typing retains the newer local text", async ({
  page,
  world,
}) => {
  await page.goto("/");
  await editor(page).fill("Review baseline");
  await expect
    .poll(
      async () =>
        (await world.draftRows()).find((r) => r.channel_id === "C0000GEN")
          ?.text,
    )
    .toBe("Review baseline");
  const current = (await world.draftRows()).find(
    (r) => r.channel_id === "C0000GEN",
  )!;
  const result = await page.request.post("/ui/draft", {
    data: {
      channel: "C0000GEN",
      thread_ts: "",
      text: "Review remote",
      revision: current.revision,
    },
  });
  expect((await result.json()).ok).toBe(true);
  await editor(page).fill("Review conflict");
  await expect(page.getByRole("alert")).toContainText(
    "changed in another session",
  );
  let arrived!: () => void, release!: () => void;
  const received = new Promise<void>((r) => {
    arrived = r;
  });
  const hold = new Promise<void>((r) => {
    release = r;
  });
  await page.route("**/ui/draft?**", async (route) => {
    const response = await route.fetch();
    arrived();
    await hold;
    await route.fulfill({ response });
  });
  try {
    await page.getByRole("button", { name: "Use saved draft" }).click();
    await received;
    await editor(page).fill("Review later typing");
    release();
    await expect(page.getByRole("alert")).toContainText(
      "edited while recovering",
    );
    await expect(editor(page)).toHaveValue("Review later typing");
    expect(
      (await world.draftRows()).find((r) => r.channel_id === "C0000GEN")?.text,
    ).toBe("Review remote");
  } finally {
    release();
  }
});

test("lost atomic-send response leaves one message and an empty server draft", async ({
  page,
  world,
}) => {
  await page.goto("/");
  await editor(page).fill("Review uncertain send");
  await expect
    .poll(
      async () =>
        (await world.draftRows()).find((r) => r.channel_id === "C0000GEN")
          ?.text,
    )
    .toBe("Review uncertain send");
  let sends = 0;
  await page.route("**/ui/draft-send", async (route) => {
    sends++;
    await route.fetch();
    await route.abort("connectionfailed");
  });
  await page.getByRole("button", { name: "Send message", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("Send not confirmed");
  await expect(editor(page)).toHaveValue("Review uncertain send");
  expect(
    (await world.snapshot()).message.filter(
      (m) => m.text === "Review uncertain send",
    ),
  ).toHaveLength(1);
  expect(
    (await world.draftRows()).find((r) => r.channel_id === "C0000GEN")?.text,
  ).toBe("");
  expect(sends).toBe(1);
  await page.unroute("**/ui/draft-send");
  await page.reload();
  await expect(editor(page)).toHaveValue("");
  expect(
    (await world.snapshot()).message.filter(
      (m) => m.text === "Review uncertain send",
    ),
  ).toHaveLength(1);
});
