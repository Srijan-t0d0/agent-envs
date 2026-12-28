/**
 * Centres an item in its own scrolling container. Unlike scrollIntoView, it never
 * moves the page or the place where the Tab key continues.
 */
export function scrollWithin(
  container: HTMLElement | null,
  itemSelector: string,
): void {
  const item = container?.querySelector(itemSelector);
  if (!container || !item) return;
  const outer = container.getBoundingClientRect();
  const inner = item.getBoundingClientRect();
  container.scrollBy({
    left: inner.left + inner.width / 2 - (outer.left + outer.width / 2),
    top: inner.top + inner.height / 2 - (outer.top + outer.height / 2),
  });
}
