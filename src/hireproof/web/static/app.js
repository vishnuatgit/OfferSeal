// HireProof: progressive enhancement only. Every form works without this file.
(() => {
  "use strict";

  // The verify link carries the signed code after "#", which browsers never send to a server.
  // Read it here, drop it from the address bar and history, and send it in a POST body.
  const verifyForm = document.querySelector("[data-verify-form]");
  if (verifyForm && location.hash.length > 1) {
    let code = location.hash.slice(1);
    try { code = decodeURIComponent(code); } catch (e) { /* keep the raw value */ }
    history.replaceState(null, "", location.pathname);
    if (code.length <= 8192) {
      verifyForm.querySelector("[name=code]").value = code;
      document.body.classList.add("is-verifying");
      verifyForm.submit();
    }
  }

  // Show which file was picked.
  for (const input of document.querySelectorAll("input[type=file][data-name-target]")) {
    input.addEventListener("change", () => {
      const out = document.getElementById(input.dataset.nameTarget);
      if (out) out.textContent = input.files && input.files[0] ? input.files[0].name : "";
    });
  }

  // Upload area: show the chosen file, and accept a PDF dropped onto it.
  for (const drop of document.querySelectorAll("[data-drop]")) {
    const input = document.getElementById(drop.htmlFor);
    if (!input) continue;
    const show = () => drop.classList.toggle("has-file", Boolean(input.files && input.files.length));
    input.addEventListener("change", show);
    for (const type of ["dragenter", "dragover"]) {
      drop.addEventListener(type, (event) => { event.preventDefault(); drop.classList.add("is-over"); });
    }
    for (const type of ["dragleave", "drop"]) drop.addEventListener(type, () => drop.classList.remove("is-over"));
    drop.addEventListener("drop", (event) => {
      event.preventDefault();
      if (event.dataTransfer && event.dataTransfer.files.length) {
        input.files = event.dataTransfer.files;
        input.dispatchEvent(new Event("change"));
      }
    });
    show();
  }

  // A busy label while the server works; restored if the user comes back with the Back button.
  for (const form of document.querySelectorAll("form[data-busy]")) {
    form.addEventListener("submit", () => {
      const button = form.querySelector("button[type=submit]");
      if (!button) return;
      button.dataset.label = button.textContent;
      button.textContent = form.dataset.busy;
      button.disabled = true;
    });
  }
  window.addEventListener("pageshow", (event) => {
    if (!event.persisted) return;
    for (const button of document.querySelectorAll("button[data-label]")) {
      button.textContent = button.dataset.label;
      button.disabled = false;
    }
    document.body.classList.remove("is-verifying");
  });

  // Print button on the demo letter.
  for (const button of document.querySelectorAll("[data-print]")) {
    button.addEventListener("click", () => window.print());
  }
})();

// Theme switch: match device -> light -> dark.
(() => {
  "use strict";
  const toggle = document.querySelector("[data-theme-toggle]");
  if (!toggle) return;
  const root = document.documentElement;
  const order = ["system", "light", "dark"];
  const label = { system: "Theme: match device", light: "Theme: light", dark: "Theme: dark" };
  const current = () => root.dataset.theme || "system";
  const render = () => {
    const mode = current();
    toggle.dataset.mode = mode;
    toggle.setAttribute("aria-label", label[mode] + ". Click to change.");
    toggle.title = label[mode];
  };
  toggle.addEventListener("click", () => {
    const next = order[(order.indexOf(current()) + 1) % order.length];
    try {
      if (next === "system") localStorage.removeItem("hp-theme");
      else localStorage.setItem("hp-theme", next);
    } catch (e) { /* storage blocked: the choice lasts for this page only */ }
    if (next === "system") delete root.dataset.theme;
    else root.dataset.theme = next;
    render();
  });
  render();
})();

// "Is this your name?" on signed results.
(() => {
  "use strict";
  for (const box of document.querySelectorAll(".namecheck")) {
    box.addEventListener("click", (event) => {
      const button = event.target.closest("[data-answer]");
      if (!button) return;
      for (const answer of box.querySelectorAll(".answer")) {
        answer.classList.toggle("shown", answer.dataset.for === button.dataset.answer);
      }
      for (const other of box.querySelectorAll("[data-answer]")) {
        other.setAttribute("aria-pressed", String(other === button));
      }
    });
  }
})();
