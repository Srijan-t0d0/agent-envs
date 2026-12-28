/** Briefly mark the navigated-to message (search results, links, Activity). */
export function highlightTarget(element: HTMLElement) {
  element.classList.add("is-search-highlight");
  element.setAttribute("data-highlighted", "true");
  setTimeout(() => {
    element.classList.remove("is-search-highlight");
    element.removeAttribute("data-highlighted");
  }, 6000);
}
