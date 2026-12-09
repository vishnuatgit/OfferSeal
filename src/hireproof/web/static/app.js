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
