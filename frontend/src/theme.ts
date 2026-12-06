export type Theme = "dark" | "grey" | "light";
export const THEMES: Theme[] = ["dark", "grey", "light"];

const KEY = "nexum.theme";

/** Shows a theme and remembers it for the next page load (public/theme-init.js reads it before the first paint). */
export function applyTheme(theme: Theme): void {
  document.documentElement.dataset.theme = theme;
  try {
    localStorage.setItem(KEY, theme);
  } catch {
    /* storage unavailable: the theme still applies to this page */
  }
}
