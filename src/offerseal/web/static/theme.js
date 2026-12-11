// Runs before the page paints: applies a theme the visitor picked earlier (kept in this browser
// only), and marks the page as having JavaScript so enhanced controls can show.
(() => {
  "use strict";
  const root = document.documentElement;
  root.classList.add("js");
  try {
    // Choices saved under the project's earlier key move to the new one, once.
    for (const name of ["theme", "mode"]) {
      const old = localStorage.getItem(`hp-${name}`);
      if (old !== null) {
        if (localStorage.getItem(`offerseal-${name}`) === null) localStorage.setItem(`offerseal-${name}`, old);
        localStorage.removeItem(`hp-${name}`);
      }
    }
    const theme = localStorage.getItem("offerseal-theme");
    if (theme === "light" || theme === "dark") root.dataset.theme = theme;
  } catch (e) { /* storage blocked: follow the device */ }
  // The browser's own bar follows a picked theme too, not only the device's.
  const bar = () => {
    const dark = root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
    for (const meta of document.querySelectorAll('meta[name="theme-color"]')) {
      meta.content = dark ? "#09090b" : "#ffffff";
    }
  };
  globalThis.offersealThemeBar = bar;
  document.addEventListener("DOMContentLoaded", bar);
})();
