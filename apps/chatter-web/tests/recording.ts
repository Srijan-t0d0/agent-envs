import type { Page } from "@playwright/test";

/** Replaces values that differ between runs with stable numbered labels. */
function stableNames() {
  const seen = new Map<string, string>();
  return (value: string) =>
    value.replace(
      /[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}|\b[CG][0-9A-F]{32}\b|\bF[0-9A-F]{10}\b/g,
      (id) => {
        if (!seen.has(id)) seen.set(id, `<id ${seen.size + 1}>`);
        return seen.get(id)!;
      },
    );
}

/** The lines that one step removed and added, with the step's place in the page. */
function changes(before: string[], after: string[]): string[] {
  // Longest common lines, from the end, after skipping the equal start and end.
  let start = 0;
  while (start < before.length && before[start] === after[start]) start++;
  let end = 0;
  while (
    end < Math.min(before.length, after.length) - start &&
    before.at(-1 - end) === after.at(-1 - end)
  )
    end++;
  const old = before.slice(start, before.length - end);
  const now = after.slice(start, after.length - end);
  const common = Array.from({ length: old.length + 1 }, () =>
    new Array<number>(now.length + 1).fill(0),
  );
  for (let i = old.length - 1; i >= 0; i--)
    for (let j = now.length - 1; j >= 0; j--)
      common[i][j] =
        old[i] === now[j]
          ? common[i + 1][j + 1] + 1
          : Math.max(common[i + 1][j], common[i][j + 1]);
  const lines: string[] = [];
  let shown = false;
  for (let i = 0, j = 0; i < old.length || j < now.length; ) {
    if (i < old.length && j < now.length && old[i] === now[j]) {
      shown = false;
      i++;
      j++;
      continue;
    }
    if (!shown) lines.push(`@ line ${start + j + 1}`);
    shown = true;
    if (
      j >= now.length ||
      (i < old.length && common[i + 1][j] >= common[i][j + 1])
    )
      lines.push(`- ${old[i++]}`);
    else lines.push(`+ ${now[j++]}`);
  }
  return lines;
}

/** Every element in document order: tag, class, attributes, own text, focus. */
function describeDocument(): string {
  const lines: string[] = [];
  const visit = (element: Element, depth: number) => {
    const parts = [element.tagName.toLowerCase()];
    for (const { name, value } of [...element.attributes].sort((a, b) =>
      a.name.localeCompare(b.name),
    ))
      if (name !== "style") parts.push(`${name}=${JSON.stringify(value)}`);
    if (
      element instanceof HTMLInputElement ||
      element instanceof HTMLSelectElement ||
      element instanceof HTMLTextAreaElement
    )
      parts.push(`current=${JSON.stringify(element.value)}`);
    if (element === document.activeElement) parts.push("(focused)");
    lines.push("  ".repeat(depth) + parts.join(" "));
    if (element.tagName === "svg") return;
    // Neighbouring text nodes read as one text, however the code splits them.
    let text = "";
    const endText = () => {
      if (text.trim())
        lines.push("  ".repeat(depth + 1) + JSON.stringify(text));
      text = "";
    };
    for (const child of element.childNodes)
      if (child instanceof Element) {
        endText();
        visit(child, depth + 1);
      } else if (child instanceof Text) text += child.data;
    endText();
  };
  for (const child of document.body.children)
    if (child.tagName !== "SCRIPT") visit(child, 0);
  return lines.join("\n");
}

/**
 * Records what the app shows and asks the server for, one named step at a time.
 * Responses are delivered one by one in request order, and the three-second
 * update timer is off, so the same code always gives the same recording.
 */
export async function recordApp(page: Page) {
  const stable = stableNames();
  const steps: string[] = [];
  let requests: string[] = [];
  let shown: string[] = [];
  let open = 0;
  let last = Date.now();
  let queue = Promise.resolve();
  await page.clock.setFixedTime(new Date("2026-10-31T12:00:00Z"));
  await page.addInitScript(() => {
    const real = window.setInterval.bind(window);
    window.setInterval = ((run: TimerHandler, wait?: number) =>
      wait === 3000 ? 0 : real(run, wait)) as typeof window.setInterval;
  });
  // Noted where the page asks, not where the browser sends: React's development
  // mode cancels the first of two requests, and the browser may not send it.
  await page.exposeFunction("noteRequest", (line: string) => {
    requests.push(line);
  });
  await page.addInitScript(() => {
    const { noteRequest } = window as unknown as {
      noteRequest(line: string): void;
    };
    const real = window.fetch.bind(window);
    window.fetch = (input, init) => {
      const body = init?.body;
      noteRequest(
        `${init?.method ?? "GET"} ${String(input)} ${body instanceof FormData ? "<form>" : (body ?? "")}`.trim(),
      );
      return real(input, init);
    };
  });
  await page.route(
    (url) => /^\/(?:api|ui|files-pri)\//.test(url.pathname),
    (route) => {
      open++;
      last = Date.now();
      queue = queue.then(async () => {
        try {
          await route.fulfill({ response: await route.fetch() });
          // Let the page handle this answer before it gets the next one.
          await page.evaluate(() => new Promise((done) => setTimeout(done, 0)));
        } catch {
          // The page cancelled the request or moved on.
        } finally {
          open--;
          last = Date.now();
        }
      });
      return queue;
    },
  );
  async function settle() {
    last = Date.now();
    while (open || Date.now() - last < 700) await page.waitForTimeout(50);
  }
  return {
    /** Runs one action, waits until the app is quiet, then records the result. */
    async step(name: string, action: () => Promise<unknown>) {
      requests = [];
      await action();
      await settle();
      const url = new URL(page.url());
      const now = (await page.evaluate(describeDocument)).split("\n");
      const changed = changes(shown, now);
      shown = now;
      steps.push(
        `## ${name}`,
        `url ${url.pathname}${url.search}`,
        "requests",
        ...requests.map((line) => `  ${line}`),
        "page",
        ...changed,
        "",
      );
    },
    result: () => stable(steps.join("\n")),
  };
}
