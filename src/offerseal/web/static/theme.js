// Runs before the page paints: applies a theme the visitor picked earlier (kept in this browser
// only), and marks the page as having JavaScript so enhanced controls can show.
(() => {
  "use strict";
  const root = document.documentElement;
  root.classList.add("js");
  try {
    const theme = localStorage.getItem("hp-theme");
    if (theme === "light" || theme === "dark") root.dataset.theme = theme;
  } catch (e) { /* storage blocked: follow the device */ }
})();
