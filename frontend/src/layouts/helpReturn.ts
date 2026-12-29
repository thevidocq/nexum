// Help opens from the account card of any page; *Back to Nexum* returns there (an alarm, a case, a filtered list), not to the
// start page. Kept for the browser tab only.
const KEY = "nexum.help.return";

export function rememberHelpReturn(path: string) {
  if (path.startsWith("/help")) return;
  try { sessionStorage.setItem(KEY, path); } catch { /* storage unavailable: back goes home */ }
}

/** The page Help was opened from, when it is one of this app; else home. */
export function helpReturn(): string {
  try {
    const p = sessionStorage.getItem(KEY);
    return p && /^\/(?!\/|help)/.test(p) ? p : "/";
  } catch { return "/"; }
}
