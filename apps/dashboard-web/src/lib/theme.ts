/** The components switch colours on a "dark" class, so mirror the system setting. */
export function followSystemTheme(): void {
  const darkMode = window.matchMedia("(prefers-color-scheme: dark)");
  const applyTheme = () =>
    document.documentElement.classList.toggle("dark", darkMode.matches);
  applyTheme();
  darkMode.addEventListener("change", applyTheme);
}
