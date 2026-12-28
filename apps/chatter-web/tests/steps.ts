import { expect, type Locator, type Page } from "@playwright/test";
import type { ComposeDraft } from "../src/api";

/** Opens the "Create a channel" dialog from the sidebar. */
export async function openCreateChannel(page: Page) {
  await page.getByRole("button", { name: "Add channels" }).click();
  await page.getByRole("menuitem", { name: "Create a new channel" }).click();
}

/** Names a public channel and asks for it, without waiting for the answer. */
export async function submitNewChannel(page: Page, name: string) {
  await openCreateChannel(page);
  await page.getByLabel("Channel name").fill(name);
  await page.getByRole("button", { name: "Next" }).click();
  await page.getByRole("button", { name: "Create", exact: true }).click();
}

/** Creates a public channel that only the signed-in user is in, and opens it. */
export async function createChannel(page: Page, name: string) {
  await submitNewChannel(page, name);
  await page.getByRole("button", { name: "Skip for Now" }).click();
}

/** Opens Browse channels, which lists joined and public channels. */
export async function openChannelBrowser(page: Page) {
  await page.getByRole("button", { name: "Add channels" }).click();
  await page.getByRole("menuitem", { name: "Browse channels" }).click();
  return page.getByRole("navigation", { name: "Browse channels" });
}

/** Opens a channel that the sidebar does not list, such as one not joined. */
export async function browseToChannel(page: Page, name: string) {
  const channels = await openChannelBrowser(page);
  await channels
    .getByRole("link")
    .filter({ hasText: `# ${name}` })
    .click();
}

/**
 * Gives the open new message a group name, then opens it again. The page has no
 * field for this, but a saved draft can carry a name and sending applies it.
 */
export async function nameOpenDraft(page: Page, name: string) {
  const id = new URL(page.url()).searchParams.get("compose")!;
  let draft: Partial<ComposeDraft> = {};
  await expect
    .poll(async () => {
      const response = await page.request.get(`/ui/compose-draft?id=${id}`);
      draft = (await response.json()).draft;
      return draft.users!.length > 1 || draft.channel!.startsWith("G");
    })
    .toBe(true);
  const response = await page.request.post("/ui/compose-draft", {
    data: { ...draft, name },
  });
  expect((await response.json()).ok).toBe(true);
  await page.reload();
}

/** The row that a new message without text leaves in the database. */
export function unsentDraftRow(id: string, users: string[], name = "") {
  return {
    id,
    user_id: "U0000ANA",
    users,
    channel: "",
    name,
    expected_name: "",
    text: "",
    blocks: null,
    message_link: null,
    scheduled_id: null,
    scheduled_revision: null,
    thread_ts: "",
    deleted: false,
    revision: expect.any(Number),
    updated_us: expect.any(Number),
  };
}

/** Presses Tab until the control has focus, as a keyboard user would. */
export async function tabTo(page: Page, control: Locator) {
  await expect(control).toBeVisible();
  for (let count = 0; count < 60; count++) {
    if (await control.evaluate((element) => document.activeElement === element))
      break;
    await page.keyboard.press("Tab");
  }
  await expect(control).toBeFocused();
}

/** Shows people by the display name they chose instead of their full name. */
export async function preferDisplayNames(page: Page) {
  const response = await page.request.post("/ui/preferences", {
    data: { name_display: "display_name" },
  });
  expect((await response.json()).ok).toBe(true);
}

/** The thread pane's send button; the channel behind it has one with the same name. */
export function threadSendButton(page: Page) {
  return page
    .getByRole("region", { name: "Thread", exact: true })
    .getByRole("button", { name: "Send now" });
}
