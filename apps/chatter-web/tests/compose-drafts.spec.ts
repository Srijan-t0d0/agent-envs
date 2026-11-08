import { test, expect, type Snapshot } from "./world";
import type { Page } from "@playwright/test";

async function openNew(page: Page) {
  await page.getByRole("button", { name: "New message", exact: true }).click();
}
async function person(page: Page, name: string) {
  const input = page.getByRole("combobox", { name: "To:" });
  await input.fill(name);
  await page.getByRole("option", { name, exact: true }).click();
}
async function rowText(
  world: { composeDraftRows(): Promise<{ text: string }[]> },
  text: string,
) {
  await expect
    .poll(async () =>
      (await world.composeDraftRows()).some((row) => row.text === text),
    )
    .toBe(true);
}
function unchangedExcept(before: Snapshot, after: Snapshot, allowed: string[]) {
  for (const key of Object.keys(before))
    if (!allowed.includes(key)) expect(after[key], key).toEqual(before[key]);
}

test("recipient-only compose survives reload without appearing in list", async ({
  page,
  world,
}) => {
  await page.goto("/");
  await openNew(page);
  await person(page, "Ben Okafor");
  await expect
    .poll(async () =>
      (await world.composeDraftRows()).some(
        (r) => r.users.includes("U0000BEN") && r.text === "",
      ),
    )
    .toBe(true);
  await page.reload();
  await expect(
    page.getByRole("button", { name: "Remove Ben Okafor" }),
  ).toBeVisible();
  await expect(page.getByLabel("Message Ben Okafor")).toHaveValue("");
  await page
    .getByRole("button", { name: "Drafts & sent", exact: true })
    .click();
  await expect(page.getByText("No drafts.", { exact: false })).toBeVisible();
});

test("channel-only compose survives reload without appearing in list", async ({
  page,
  world,
}) => {
  await page.goto("/");
  await openNew(page);
  await page.getByRole("combobox", { name: "To:" }).fill("general");
  await page.getByRole("option", { name: "Conversation: #general" }).click();
  await expect
    .poll(async () =>
      (await world.composeDraftRows()).some(
        (r) => r.channel === "C0000GEN" && r.text === "",
      ),
    )
    .toBe(true);
  await page.reload();
  await expect(
    page.getByRole("button", { name: "Remove #general" }),
  ).toBeVisible();
  await expect(page.getByLabel("Message #general")).toHaveValue("");
  await page
    .getByRole("button", { name: "Drafts & sent", exact: true })
    .click();
  await expect(page.getByText("No drafts.", { exact: false })).toBeVisible();
});

test("compose drafts reload, coexist, and delete only the selected row", async ({
  page,
  world,
}) => {
  await page.goto("/");
  await page.getByLabel("Message #general").fill("ordinary distinct");
  await expect
    .poll(async () =>
      (await world.draftRows()).some((r) => r.text === "ordinary distinct"),
    )
    .toBe(true);
  const before = await world.snapshot();
  await openNew(page);
  await person(page, "Ben Okafor");
  await page
    .getByRole("textbox", { name: /Message Ben Okafor/ })
    .fill("compose first");
  await rowText(world, "compose first");
  await page.reload();
  await expect(
    page.getByRole("textbox", { name: /Message Ben Okafor/ }),
  ).toHaveValue("compose first");
  await openNew(page);
  await expect(
    page.getByRole("textbox", { name: "Message (select a recipient first)" }),
  ).toHaveValue("");
  await expect(
    page.getByRole("button", { name: "Remove Ben Okafor" }),
  ).toHaveCount(0);
  await person(page, "Ben Okafor");
  await page
    .getByRole("textbox", { name: /Message Ben Okafor/ })
    .fill("compose second");
  await rowText(world, "compose second");
  unchangedExcept(before, await world.snapshot(), ["composedraft"]);
  await page
    .getByRole("button", { name: "Drafts & sent", exact: true })
    .click();
  const list = page.getByRole("list", { name: "Drafts", exact: true });
  await expect(
    page.getByRole("navigation", { name: "Outgoing messages" }),
  ).toContainText("Drafts (3)");
  await expect(list.getByRole("listitem")).toHaveCount(3);
  await expect(list).toContainText("ordinary distinct");
  await expect(list).toContainText("compose first");
  await expect(list).toContainText("compose second");
  const selected = list
    .getByRole("listitem")
    .filter({ hasText: "compose first" });
  await selected
    .getByRole("button", { name: /Delete new message draft/ })
    .click();
  await page
    .getByRole("alertdialog")
    .getByRole("button", { name: "Cancel" })
    .click();
  await expect(selected).toBeVisible();
  await selected
    .getByRole("button", { name: /Delete new message draft/ })
    .click();
  await page
    .getByRole("alertdialog")
    .getByRole("button", { name: "Delete", exact: true })
    .click();
  await expect
    .poll(async () =>
      (await world.composeDraftRows()).find((r) => r.text === "compose first"),
    )
    .toBeUndefined();
  await page.reload();
  await expect(list).not.toContainText("compose first");
  await expect(list).toContainText("compose second");
  await expect(list).toContainText("ordinary distinct");
  await list
    .getByRole("button", { name: "Open new message draft for Ben Okafor" })
    .click();
  await expect(
    page.getByRole("textbox", { name: /Message Ben Okafor/ }),
  ).toHaveValue("compose second");
});

test("same channel compose send clears only its own draft", async ({
  page,
  world,
}) => {
  await page.goto("/");
  await page.getByLabel("Message #general").fill("normal same target");
  await expect
    .poll(async () =>
      (await world.draftRows()).some((r) => r.text === "normal same target"),
    )
    .toBe(true);
  const before = await world.snapshot();
  await openNew(page);
  await page.getByRole("combobox", { name: "To:" }).fill("general");
  await page.getByRole("option", { name: "Conversation: #general" }).click();
  await page.getByLabel("Message #general").fill("compose same target sent");
  await rowText(world, "compose same target sent");
  const id = new URL(page.url()).searchParams.get("compose");
  await page
    .getByRole("button", { name: "Drafts & sent", exact: true })
    .click();
  const list = page.getByRole("list", { name: "Drafts", exact: true });
  await expect(
    page.getByRole("navigation", { name: "Outgoing messages" }),
  ).toContainText("Drafts (2)");
  await expect(list.getByRole("listitem")).toHaveCount(2);
  await expect(list).toContainText("normal same target");
  await expect(list).toContainText("compose same target sent");
  await list
    .getByRole("button", { name: "Open new message draft for #general" })
    .click();
  await page.getByRole("button", { name: "Send message", exact: true }).click();
  await expect
    .poll(
      async () =>
        (await world.composeDraftRows()).find((r) => r.id === id)?.deleted,
    )
    .toBe(true);
  await expect
    .poll(
      async () =>
        (await world.snapshot()).message.filter(
          (m) => m.text === "compose same target sent",
        ).length,
    )
    .toBe(1);
  expect(
    (await world.draftRows()).find((r) => r.channel_id === "C0000GEN")?.text,
  ).toBe("normal same target");
  unchangedExcept(before, await world.snapshot(), [
    "message",
    "composedraft",
    "worldmeta",
  ]);
  await page.reload();
  await expect(page.getByLabel("Message #general")).toHaveValue(
    "normal same target",
  );
  expect(
    (await world.snapshot()).message.filter(
      (m) => m.text === "compose same target sent",
    ),
  ).toHaveLength(1);
});

test("stale edits recover without overwriting later typing", async ({
  page,
  context,
  world,
}) => {
  await page.goto("/");
  await openNew(page);
  await person(page, "Ben Okafor");
  const editor = page.getByRole("textbox", { name: /Message Ben Okafor/ });
  await editor.fill("baseline compose");
  await rowText(world, "baseline compose");
  const other = await context.newPage();
  await other.goto(page.url());
  await expect(
    other.getByRole("textbox", { name: /Message Ben Okafor/ }),
  ).toHaveValue("baseline compose");
  await editor.fill("remote compose");
  await rowText(world, "remote compose");
  const otherEditor = other.getByRole("textbox", {
    name: /Message Ben Okafor/,
  });
  await otherEditor.fill("local compose");
  await expect(other.getByRole("alert")).toContainText(
    "changed in another session",
  );
  let arrived!: () => void, release!: () => void;
  const received = new Promise<void>((r) => {
    arrived = r;
  });
  const hold = new Promise<void>((r) => {
    release = r;
  });
  await other.route("**/ui/compose-draft?**", async (route) => {
    const response = await route.fetch();
    arrived();
    await hold;
    await route.fulfill({ response });
  });
  try {
    await other.getByRole("button", { name: "Use saved draft" }).click();
    await received;
    await otherEditor.fill("newer typing compose");
    release();
    await expect(other.getByRole("alert")).toContainText(
      "edited while recovering",
    );
    await expect(otherEditor).toHaveValue("newer typing compose");
    await other.unroute("**/ui/compose-draft?**");
    await other
      .getByRole("button", { name: "Replace saved draft with my text" })
      .click();
    await rowText(world, "newer typing compose");
    expect(
      (await world.snapshot()).message.filter((m) =>
        m.text.includes("compose"),
      ),
    ).toHaveLength(0);
  } finally {
    release();
  }
});

test("using saved recovery updates recipient preview", async ({
  page,
  context,
  world,
}) => {
  await page.goto("/");
  const dm = await page.request.post("/api/conversations.open", {
    data: { users: "U0000BEN" },
  });
  expect((await dm.json()).ok).toBe(true);
  await page.reload();
  await openNew(page);
  await person(page, "Ben Okafor");
  await page
    .getByLabel("Message Ben Okafor")
    .fill("recovery recipient baseline");
  await rowText(world, "recovery recipient baseline");
  const other = await context.newPage();
  await other.goto(page.url());
  await expect(other.getByLabel("Message Ben Okafor")).toHaveValue(
    "recovery recipient baseline",
  );
  await page.getByRole("button", { name: "Remove Ben Okafor" }).click();
  await person(page, "Dia Kapoor");
  await expect
    .poll(async () =>
      (await world.composeDraftRows()).some(
        (r) => r.users.length === 1 && r.users[0] === "U0000DIA",
      ),
    )
    .toBe(true);
  await other.getByLabel("Message Ben Okafor").fill("local conflict recipient");
  await expect(other.getByRole("alert")).toContainText(
    "changed in another session",
  );
  await other.getByRole("button", { name: "Use saved draft" }).click();
  await expect(
    other.getByRole("button", { name: "Remove Dia Kapoor" }),
  ).toBeVisible();
  await expect(other.getByLabel("Message Dia Kapoor")).toHaveValue(
    "recovery recipient baseline",
  );
});

test("recipient change persists text without creating a conversation", async ({
  page,
  world,
}) => {
  await page.goto("/");
  const before = await world.snapshot();
  await openNew(page);
  await person(page, "Ben Okafor");
  await page.getByLabel("Message Ben Okafor").fill("recipient change text");
  await rowText(world, "recipient change text");
  await person(page, "Dia Kapoor");
  await page
    .getByLabel("Name this group DM (optional)")
    .fill("temporary group");
  await page.getByRole("button", { name: "Remove Dia Kapoor" }).click();
  await person(page, "Cho Min-jun");
  await expect(page.getByLabel("Message Ben Okafor, Cho Min-jun")).toHaveValue(
    "recipient change text",
  );
  await expect(page.getByLabel("Name this group DM (optional)")).toHaveValue(
    "",
  );
  await expect
    .poll(async () =>
      (await world.composeDraftRows()).some(
        (r) =>
          r.text === "recipient change text" && r.users.includes("U0000CHO"),
      ),
    )
    .toBe(true);
  unchangedExcept(before, await world.snapshot(), ["composedraft"]);
  await page.reload();
  await expect(page.getByLabel("Message Ben Okafor, Cho Min-jun")).toHaveValue(
    "recipient change text",
  );
});

test("named group send commits once and late completion does not navigate away", async ({
  page,
  world,
}) => {
  await page.goto("/");
  await page.getByLabel("Message #general").fill("unrelated destination draft");
  await expect
    .poll(async () =>
      (await world.draftRows()).some(
        (r) => r.text === "unrelated destination draft",
      ),
    )
    .toBe(true);
  const before = await world.snapshot();
  await openNew(page);
  await person(page, "Ben Okafor");
  await person(page, "Dia Kapoor");
  await page.getByLabel("Name this group DM (optional)").fill("Review group");
  await page
    .getByLabel("Message Ben Okafor, Dia Kapoor")
    .fill("named review send");
  await rowText(world, "named review send");
  const id = new URL(page.url()).searchParams.get("compose");
  let arrived!: () => void, release!: () => void;
  const received = new Promise<void>((r) => {
    arrived = r;
  });
  const hold = new Promise<void>((r) => {
    release = r;
  });
  await page.route("**/ui/compose-send", async (route) => {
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
    const after = await world.snapshot();
    const messages = after.message.filter(
      (m) => m.text === "named review send",
    );
    expect(messages).toHaveLength(1);
    const members = (await world.memberRows())
      .filter((m) => m.channel_id === messages[0].channel_id)
      .map((m) => m.user_id)
      .sort();
    expect(members).toEqual(["U0000ANA", "U0000BEN", "U0000DIA"]);
    expect(
      (await world.composeDraftRows()).find((r) => r.id === id)?.deleted,
    ).toBe(true);
    unchangedExcept(before, after, [
      "channel",
      "member",
      "message",
      "composedraft",
      "worldmeta",
    ]);
    await page.getByRole("link", { name: "#general", exact: true }).click();
    release();
    await expect(page.getByLabel("Message #general")).toHaveValue(
      "unrelated destination draft",
    );
    await page.reload();
    await expect(page.getByLabel("Message #general")).toHaveValue(
      "unrelated destination draft",
    );
    await expect(
      page.getByRole("link", { name: "Review group", exact: true }),
    ).toBeVisible();
    expect(
      (await world.snapshot()).message.filter(
        (m) => m.text === "named review send",
      ),
    ).toHaveLength(1);
  } finally {
    release();
  }
});

test("lost save response keeps local text and requires explicit recovery", async ({
  page,
  world,
}) => {
  await page.goto("/");
  await openNew(page);
  await person(page, "Ben Okafor");
  let writes = 0;
  await page.route("**/ui/compose-draft", async (route) => {
    writes++;
    await route.fetch();
    await route.abort("connectionfailed");
  });
  const editor = page.getByLabel("Message Ben Okafor");
  await editor.fill("lost save compose");
  await expect(page.getByRole("alert")).toContainText("save not confirmed");
  await editor.fill("newer after lost save");
  expect(writes).toBe(1);
  expect(
    (await world.composeDraftRows()).some(
      (r) => r.text === "lost save compose",
    ),
  ).toBe(true);
  await page.unroute("**/ui/compose-draft");
  await page
    .getByRole("button", { name: "Replace saved draft with my text" })
    .click();
  await rowText(world, "newer after lost save");
  expect(
    (await world.snapshot()).message.filter((m) =>
      m.text.includes("lost save compose"),
    ),
  ).toHaveLength(0);
});

test("lost compose-send response is atomic and never silently resends", async ({
  page,
  world,
}) => {
  await page.goto("/");
  await openNew(page);
  await person(page, "Ben Okafor");
  const editor = page.getByRole("textbox", { name: /Message Ben Okafor/ });
  await editor.fill("lost compose send");
  await rowText(world, "lost compose send");
  const id = new URL(page.url()).searchParams.get("compose");
  let sends = 0;
  await page.route("**/ui/compose-send", async (route) => {
    sends++;
    await route.fetch();
    await route.abort("connectionfailed");
  });
  await page.getByRole("button", { name: "Send message", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("Send outcome unknown");
  expect(
    (await world.snapshot()).message.filter(
      (m) => m.text === "lost compose send",
    ),
  ).toHaveLength(1);
  const saved = (await world.composeDraftRows()).find((r) => r.id === id);
  expect(saved?.deleted).toBe(true);
  expect(saved?.text).toBe("");
  expect(sends).toBe(1);
  await page.unroute("**/ui/compose-send");
  await page.reload();
  await expect(
    page.getByText("Draft unavailable", { exact: true }),
  ).toBeVisible();
  expect(
    (await world.snapshot()).message.filter(
      (m) => m.text === "lost compose send",
    ),
  ).toHaveLength(1);
});
