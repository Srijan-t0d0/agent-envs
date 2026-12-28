import type { Page } from "@playwright/test";
import { test, expect } from "./world";
import { recordApp } from "./recording";

// These recordings hold the page and the order of its requests still while the
// code behind them moves. A difference means that something visible changed.
test.use({
  locale: "en-US",
  timezoneId: "UTC",
  viewport: { width: 1280, height: 900 },
  actionTimeout: 10_000,
});
test.setTimeout(120_000);

const button = (page: Page, name: string | RegExp) =>
  page.getByRole("button", { name, exact: true });
const tab = (page: Page, name: string | RegExp) =>
  page
    .getByRole("tablist", { name: "Workspace tabs" })
    .getByRole("tab", { name });
const row = (page: Page, text: string) =>
  page.locator(".message-row").filter({ hasText: text }).first();
async function messageAction(page: Page, text: string, name: string | RegExp) {
  await row(page, text).hover();
  await row(page, text).getByRole("button", { name }).first().click();
}
async function messageMenu(page: Page, text: string, name: string | RegExp) {
  await messageAction(page, text, "More actions");
  await page.getByRole("menuitem", { name }).first().click();
}

test("rail and sidebar views", async ({ page }) => {
  const app = await recordApp(page);
  await app.step("start", () => page.goto("/"));
  await app.step("files", () => tab(page, "Files").click());
  await app.step("to-dos", () => tab(page, "To-dos").click());
  await app.step("activity", () => tab(page, /^Activity/).click());
  await app.step("direct messages", () => tab(page, "DMs").click());
  await app.step("agents", () => tab(page, "Agents & tools").click());
  await app.step("threads", () => button(page, "Threads").click());
  await app.step("drafts", () => button(page, "Drafts & sent").click());
  await app.step("scheduled", () =>
    page.getByRole("tab", { name: /^Scheduled/ }).click(),
  );
  await app.step("sent", () =>
    page.getByRole("tab", { name: /^Sent/ }).click(),
  );
  await app.step("directories", () => button(page, "Directories").click());
  await app.step("browse channels", () => page.keyboard.press("Meta+Shift+L"));
  await app.step("home", () => tab(page, "Home").click());
  await app.step("back", () => page.goBack());
  await app.step("back again", () => page.goBack());
  await app.step("back twice more", async () => {
    await page.goBack();
    await page.goBack();
  });
  await app.step("forward", () => page.goForward());
  await app.step("threads by keyboard", () =>
    page.keyboard.press("Meta+Shift+T"),
  );
  expect(app.result()).toMatchSnapshot("rail-and-sidebar-views.txt");
});

test("preferences and search", async ({ page }) => {
  const app = await recordApp(page);
  await app.step("start", () => page.goto("/"));
  await app.step("account menu", () => button(page, /^Ana Silva, /).click());
  await app.step("preferences", () =>
    page.getByRole("menuitem", { name: "Preferences" }).click(),
  );
  for (const name of await page
    .getByRole("dialog", { name: "Preferences" })
    .getByRole("tab")
    .allTextContents())
    await app.step(`preferences ${name}`, () =>
      page
        .getByRole("dialog", { name: "Preferences" })
        .getByRole("tab", { name, exact: true })
        .click(),
    );
  await app.step("close preferences", () => page.keyboard.press("Escape"));
  await app.step("switcher", () => page.keyboard.press("Meta+K"));
  await app.step("search text", () => page.keyboard.insertText("lunch"));
  await app.step("results", () => page.keyboard.press("Enter"));
  await app.step("open result", () =>
    page.getByText("Lunch order closes at noon.").first().click(),
  );
  await app.step("search box", () => button(page, "Search Chatter").click());
  await app.step("close search", () => page.keyboard.press("Escape"));
  expect(app.result()).toMatchSnapshot("preferences-and-search.txt");
});

test("forward dialog", async ({ page }) => {
  const app = await recordApp(page);
  await app.step("start", () => page.goto("/"));
  await app.step("open", () =>
    messageAction(page, "Lunch order", "Forward message…"),
  );
  await app.step("close", () => page.keyboard.press("Escape"));
  await app.step("open again", () =>
    messageAction(page, "Lunch order", "Forward message…"),
  );
  await app.step("choose", () =>
    page.getByRole("option", { name: "# engineering" }).click(),
  );
  await app.step("comment", async () => {
    await page.getByLabel("Add a message").click();
    await page.keyboard.insertText("Please read");
  });
  await app.step("send", () => button(page, "Forward").click());
  await app.step("destination", () =>
    page.getByRole("link", { name: "#engineering" }).click(),
  );
  await app.step("open source", () =>
    row(page, "Please read")
      .getByRole("button", { name: "Posted in #general" })
      .click(),
  );
  expect(app.result()).toMatchSnapshot("forward-dialog.txt");
});

test("messages, threads, reactions and files", async ({ page }) => {
  const app = await recordApp(page);
  await app.step("start", () => page.goto("/"));
  await app.step("write", async () => {
    await page.getByLabel("Message #general").click();
    await page.keyboard.insertText("First note");
  });
  await app.step("send", () => button(page, "Send now").first().click());
  await app.step("attach", () =>
    page
      .locator('input[type="file"]')
      .first()
      .setInputFiles({
        name: "notes.txt",
        mimeType: "text/plain",
        buffer: Buffer.from("notes"),
      }),
  );
  await app.step("send file", () => button(page, "Send now").first().click());
  await app.step("attach another", () =>
    page
      .locator('input[type="file"]')
      .first()
      .setInputFiles({
        name: "other.txt",
        mimeType: "text/plain",
        buffer: Buffer.from("other"),
      }),
  );
  await app.step("remove it", () => button(page, /^Remove other/).click());
  await app.step("react", () =>
    row(page, "Welcome to Chatter")
      .getByRole("button", { name: /wave/ })
      .click(),
  );
  await app.step("take reaction back", () =>
    row(page, "Welcome to Chatter")
      .getByRole("button", { name: /wave/ })
      .click(),
  );
  await app.step("message menu", () =>
    messageAction(page, "First note", "More actions"),
  );
  await app.step("edit", () =>
    page.getByRole("menuitem", { name: /^Edit message/ }).click(),
  );
  await app.step("save edit", async () => {
    await page.keyboard.insertText(" changed");
    await page.keyboard.press("Enter");
  });
  await app.step("save for later", () =>
    messageMenu(page, "Lunch order", /^Add to saved/),
  );
  await app.step("mark unread", () =>
    messageMenu(page, "Lunch order", /^Mark unread/),
  );
  await app.step("open thread", () =>
    messageAction(page, "Standup moves", /replies/),
  );
  await app.step("reply", async () => {
    await page.getByLabel("Reply to thread").click();
    await page.keyboard.insertText("On my way");
    await button(page, "Send now").last().click();
  });
  await app.step("saved view", () => tab(page, "To-dos").click());
  await app.step("home", () => tab(page, "Home").click());
  await app.step("delete", () =>
    messageMenu(page, "First note", /^Delete message/),
  );
  await app.step("confirm delete", () =>
    page
      .getByRole("dialog", { name: "Delete message" })
      .getByRole("button", { name: /^Delete/ })
      .click(),
  );
  expect(app.result()).toMatchSnapshot("messages.txt");
});

test("compose, schedule and edit", async ({ page }) => {
  const app = await recordApp(page);
  const to = page.getByRole("combobox", { name: "To:" });
  await app.step("start", () => page.goto("/"));
  await app.step("new message", () => button(page, "New message").click());
  await app.step("existing person", async () => {
    await to.fill("Cho");
    await page
      .getByRole("option", { name: "Cho Min-jun", exact: true })
      .click();
  });
  await app.step("second person", async () => {
    await to.fill("Ben");
    await page.getByRole("option", { name: "Ben Okafor", exact: true }).click();
  });
  await app.step("write", async () => {
    await page.getByLabel(/^Message (Cho|Ben)/).click();
    await page.keyboard.insertText("Hello both");
  });
  await app.step("send", () => button(page, "Send now").first().click());
  await app.step("write in channel", async () => {
    await page.getByRole("link", { name: "#engineering" }).click();
    await page.getByLabel("Message #engineering").click();
    await page.keyboard.insertText("For later");
  });
  await app.step("schedule menu", () =>
    button(page, "Schedule for later").first().click(),
  );
  await app.step("schedule", () =>
    page.getByRole("menuitem", { name: "Monday at 9:00 AM" }).click(),
  );
  await app.step("scheduled list", async () => {
    await button(page, "Drafts & sent").click();
    await page.getByRole("tab", { name: /^Scheduled/ }).click();
  });
  await app.step("edit scheduled", async () => {
    await page.getByText("For later").first().hover();
    await button(page, /^Edit message/)
      .first()
      .click();
  });
  await app.step("options", () => button(page, "Message options").click());
  await app.step("send now", () => button(page, "Send now").click());
  await app.step("confirm", () => button(page, "Send Now").click());
  expect(app.result()).toMatchSnapshot("compose.txt");
});

test("channel management", async ({ page }) => {
  const app = await recordApp(page);
  await app.step("start", () => page.goto("/"));
  await app.step("details", () => button(page, "Details for general").click());
  await app.step("members", () =>
    page
      .getByRole("tablist", { name: "Conversation details" })
      .getByRole("tab", { name: /^Members/ })
      .click(),
  );
  await app.step("close details", () => button(page, "Close details").click());
  await app.step("create menu", () => button(page, "Create new").click());
  await app.step("create form", () =>
    page.getByRole("menuitem", { name: "Channel" }).click(),
  );
  await app.step("name", () =>
    page.getByRole("textbox", { name: "Channel name" }).fill("plans"),
  );
  await app.step("continue", () => button(page, /^(Next|Create)$/).click());
  await app.step("private", () =>
    page.getByRole("radio", { name: /^Private/ }).check(),
  );
  await app.step("create", () => button(page, "Create").click());
  await app.step("skip people", () => page.keyboard.press("Escape"));
  await app.step("confirm skip", () => button(page, "Skip for Now").click());
  await app.step("leave for threads", () => button(page, "Threads").click());
  expect(app.result()).toMatchSnapshot("channel-management.txt");
});

test("details, topic and leaving", async ({ page }) => {
  const app = await recordApp(page);
  await app.step("start", () => page.goto("/?channel=C0000ENG"));
  await app.step("details", () =>
    button(page, "Details for engineering").click(),
  );
  await app.step("edit topic", () => button(page, "Edit Topic").click());
  await app.step("save topic", async () => {
    await page.keyboard.insertText("Deploys");
    await button(page, /^Save/).last().click();
  });
  await app.step("close details", () => button(page, "Close details").click());
  await app.step("invite shortcut", async () => {
    await page.getByLabel("Message #engineering").click();
    await page.keyboard.type("/");
  });
  await app.step("clear", () => page.keyboard.press("Backspace"));
  await app.step("switch conversation", () =>
    page.getByRole("link", { name: "Cho Min-jun", exact: true }).click(),
  );
  await app.step("back", () => page.goBack());
  expect(app.result()).toMatchSnapshot("details.txt");
});

test("links to messages", async ({ page }) => {
  const app = await recordApp(page);
  await app.step("reply link", () =>
    page.goto(
      "/?channel=C0000GEN&message=1793444460.000300&thread=1793444400.000200",
    ),
  );
  await app.step("close thread", () => button(page, "Close thread").click());
  await app.step("missing message", () =>
    page.goto("/?channel=C0000GEN&message=1793444460.999999"),
  );
  await app.step("dismiss", () =>
    page.getByRole("dialog").getByRole("button").last().click(),
  );
  await app.step("unknown channel", () => page.goto("/?channel=CNOPE"));
  expect(app.result()).toMatchSnapshot("message-links.txt");
});

test("lost and rejected answers", async ({ page }) => {
  const app = await recordApp(page);
  const lose = (path: string) =>
    page.route(`**${path}`, async (route) => {
      await route.fetch();
      await route.abort();
    });
  const reject = (path: string) =>
    page.route(`**${path}`, (route) =>
      route.fulfill({ json: { ok: false, error: "refused" } }),
    );
  await app.step("start", () => page.goto("/"));
  await reject("/api/reactions.add");
  await app.step("rejected reaction", () =>
    row(page, "Welcome to Chatter")
      .getByRole("button", { name: /wave/ })
      .click(),
  );
  await lose("/ui/draft-send");
  await app.step("lost send", async () => {
    await page.getByLabel("Message #general").click();
    await page.keyboard.insertText("Maybe sent");
    await button(page, "Send now").first().click();
  });
  await lose("/ui/forward");
  await app.step("lost forward", async () => {
    await messageAction(page, "Lunch order", "Forward message…");
    await page.getByRole("option", { name: "# engineering" }).click();
    await button(page, "Forward").click();
  });
  await app.step("check destination", () =>
    button(page, "Check destination").click(),
  );
  await lose("/api/conversations.setTopic");
  await app.step("lost topic", async () => {
    await button(page, "Details for engineering").click();
    await button(page, "Edit Topic").click();
    await page.keyboard.insertText("Deploys");
    await button(page, /^Save/).last().click();
  });
  expect(app.result()).toMatchSnapshot("lost-answers.txt");
});
