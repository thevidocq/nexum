// Applies the last known theme before the first paint (no flash). The server value, read with /auth/me,
// replaces it once the user is known: see src/theme.ts.
(function () {
  try {
    var t = localStorage.getItem("nexum.theme");
    if (t === "dark" || t === "grey" || t === "light") document.documentElement.dataset.theme = t;
  } catch (e) { /* storage unavailable: dark */ }
})();
