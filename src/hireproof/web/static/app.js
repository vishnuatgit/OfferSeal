// HireProof: progressive enhancement only. Every form works without this file.
// Pulse to confirm: a ring grows and fades around something that was just accepted.
const pulse = (element) => {
  element.classList.remove("pulse");
  void element.offsetWidth;
  element.classList.add("pulse");
  element.addEventListener("animationend", () => element.classList.remove("pulse"), { once: true });
};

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
    input.addEventListener("change", () => { show(); if (input.files && input.files.length) pulse(drop); });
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

  // An error from the server: bring it into view, so on a phone it isn't hidden above the fold.
  const serverError = document.querySelector(".notice-error:not([hidden])");
  if (serverError) {
    serverError.setAttribute("tabindex", "-1");
    serverError.scrollIntoView({ block: "center" });
    serverError.focus({ preventScroll: true });
  }

  // An empty form: say so at once instead of sending it.
  for (const form of document.querySelectorAll("form[data-need-input]")) {
    const box = form.querySelector("[data-empty-error]");
    form.addEventListener("submit", (event) => {
      const pdf = form.querySelector("#mode-pdf");
      const file = form.querySelector("input[type=file]");
      const text = form.querySelector("textarea");
      const empty = pdf && pdf.checked ? !(file && file.files.length) : !(text && text.value.trim());
      if (!empty || !box) return;
      event.preventDefault();
      box.hidden = false;
      box.scrollIntoView({ block: "center" });
      box.focus({ preventScroll: true });
    });
    form.addEventListener("input", () => { if (box) box.hidden = true; });
  }

  // Doherty threshold: the button answers at once (label, spinner, disabled) while the server works;
  // restored if the user comes back with the Back button. Skipped when another handler stopped the submit.
  for (const form of document.querySelectorAll("form[data-busy]")) {
    form.addEventListener("submit", (event) => setTimeout(() => {
      if (event.defaultPrevented) return;
      document.documentElement.classList.add("is-busy");
      const button = form.querySelector("button[type=submit]");
      if (!button) return;
      const label = [...button.childNodes].find((node) => node.nodeType === 3 && node.textContent.trim());
      button.dataset.label = label ? label.textContent : "";
      if (label) label.textContent = form.dataset.busy + " ";
      button.classList.add("is-busy");
      button.setAttribute("aria-busy", "true");
      if (!button.querySelector(".spinner")) {
        const spinner = document.createElement("span");
        spinner.className = "spinner";
        spinner.setAttribute("aria-hidden", "true");
        button.append(spinner);
      }
      // Disable after the browser has read the form, so the button's own value is still sent.
      button.disabled = true;
    }, 0));
  }
  window.addEventListener("pageshow", (event) => {
    if (!event.persisted) return;
    document.documentElement.classList.remove("is-busy");
    for (const button of document.querySelectorAll("button.is-busy")) {
      const label = [...button.childNodes].find((node) => node.nodeType === 3 && node.textContent.trim());
      if (label) label.textContent = button.dataset.label;
      button.classList.remove("is-busy");
      button.removeAttribute("aria-busy");
      button.querySelector(".spinner")?.remove();
      button.disabled = false;
    }
    document.body.classList.remove("is-verifying");
  });

  // Paste a screenshot or file instead of choosing one: Ctrl+V anywhere on the page, or the Paste button.
  // Plain text still pastes into the text box as usual; only files and images go to the upload.
  const pasteTarget = document.querySelector("input[type=file][data-pasteable]");
  const PASTE_TYPES = /^(image\/(png|jpeg|webp)|application\/pdf|message\/rfc822)$/;
  const pasteMessage = (text) => {
    const out = pasteTarget && document.querySelector(`[data-paste-file-msg="${pasteTarget.id}"]`);
    if (out) out.textContent = text;
  };
  const useFile = (file) => {
    if (!pasteTarget || typeof DataTransfer === "undefined") return false;
    const type = file.type || (/\.eml$/i.test(file.name) ? "message/rfc822" : "");
    if (!PASTE_TYPES.test(type)) {
      pasteMessage("That isn't a screenshot, photo, PDF or email file.");
      return true;
    }
    const ext = { "image/png": "png", "image/jpeg": "jpg", "image/webp": "webp", "application/pdf": "pdf", "message/rfc822": "eml" }[type];
    const named = file.name && !/^image\.\w+$/.test(file.name) ? file : new File([file], `pasted.${ext}`, { type });
    const list = new DataTransfer();
    list.items.add(named);
    pasteTarget.files = list.files;
    const mode = pasteTarget.dataset.pasteMode && document.getElementById(pasteTarget.dataset.pasteMode);
    if (mode) mode.checked = true;
    const details = pasteTarget.closest("details");
    if (details && pasteTarget.hasAttribute("data-paste-open")) details.open = true;
    pasteTarget.dispatchEvent(new Event("change", { bubbles: true }));
    pasteMessage(`Pasted ${named.name}. It is read when you press the button below.`);
    return true;
  };
  if (pasteTarget) {
    document.addEventListener("paste", (event) => {
      const data = event.clipboardData;
      // Text copied from Word or a browser can carry a picture of itself too: text always wins.
      if (!data || data.getData("text/plain").trim() || !data.files || !data.files.length) return;
      if (useFile(data.files[0])) event.preventDefault();
    });
    if (navigator.clipboard && navigator.clipboard.read && typeof DataTransfer !== "undefined") {
      for (const row of document.querySelectorAll("[data-paste-file-row]")) row.hidden = false;
    }
    for (const button of document.querySelectorAll("[data-paste-file]")) {
      button.addEventListener("click", async () => {
        try {
          for (const item of await navigator.clipboard.read()) {
            const type = item.types.find((t) => PASTE_TYPES.test(t));
            if (type) {
              const blob = await item.getType(type);
              useFile(new File([blob], `pasted.${type.split("/")[1].replace("jpeg", "jpg")}`, { type }));
              return;
            }
          }
          pasteMessage("No screenshot on the clipboard. Copy one first (on Windows, Win+Shift+S), then tap Paste.");
        } catch (e) {
          pasteMessage("The browser didn't allow pasting here. Press Ctrl+V instead, or choose the file.");
        }
      });
    }
  }

  // A Paste button in the text box: one tap after copying the offer from WhatsApp or email.
  for (const button of document.querySelectorAll("[data-paste]")) {
    const box = document.getElementById(button.dataset.paste);
    if (!box || !navigator.clipboard || !navigator.clipboard.readText) continue;
    const sync = () => { button.hidden = box.value.trim() !== ""; };
    box.addEventListener("input", sync);
    sync();
    button.addEventListener("click", async () => {
      try {
        const text = await navigator.clipboard.readText();
        if (!text.trim()) {
          box.placeholder = "Your clipboard is empty. Copy the offer first, then tap Paste.";
          return;
        }
        box.value = text;
        box.dispatchEvent(new Event("input", { bubbles: true }));
        pulse(box.parentElement);
      } catch (e) {
        box.placeholder = "Press and hold here, then choose Paste.";
      }
      box.focus();
    });
  }

  // Text boxes grow with what is pasted, and Ctrl+Enter (Cmd+Enter on a Mac) checks.
  // The text box grows with its text: measured at most once a frame, and from scratch only when text was removed.
  for (const box of document.querySelectorAll("textarea[data-grow]")) {
    let queued = false;
    let length = -1;
    const grow = () => {
      queued = false;
      if (box.value.length < length) box.style.height = "auto";
      length = box.value.length;
      const height = `${Math.min(box.scrollHeight + 2, Math.round(window.innerHeight * 0.6))}px`;
      if (box.style.height !== height) box.style.height = height;
    };
    box.addEventListener("input", () => {
      if (!queued) { queued = true; requestAnimationFrame(grow); }
    });
    if (box.value) grow();  // text kept after an error
  }
  for (const box of document.querySelectorAll("form[data-busy] textarea")) {
    box.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && (event.ctrlKey || event.metaKey) && box.form) {
        event.preventDefault();
        box.form.requestSubmit();
      }
    });
  }

  // The companies form takes only a public key: stop a private key before it leaves the computer.
  for (const form of document.querySelectorAll("form[data-key-guard]")) {
    const warning = form.querySelector("[data-key-warning]");
    form.addEventListener("submit", (event) => {
      const values = [...form.querySelectorAll("textarea, input[type=text]")].map((field) => field.value);
      if (values.some((value) => /PRIVATE\s+KEY|"d"\s*:/i.test(value))) {
        event.preventDefault();
        form.querySelector("[name=key]").value = "";
        if (warning) { warning.hidden = false; warning.scrollIntoView({ block: "center" }); }
      }
    });
  }

  // Print buttons (shown only when this script runs).
  for (const button of document.querySelectorAll("[data-print]")) {
    button.hidden = false;
    button.addEventListener("click", () => window.print());
  }

  // Copy buttons on code blocks, with a pulse to confirm.
  for (const button of document.querySelectorAll("[data-copy]")) {
    const code = document.getElementById(button.dataset.copy);
    if (!code || !navigator.clipboard) continue;
    button.hidden = false;
    const original = button.textContent;
    button.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(code.textContent.trim());
        button.textContent = "Copied";
        pulse(button);
      } catch (e) {
        button.textContent = "Couldn't copy";
      }
      setTimeout(() => { button.textContent = original; }, 1800);
    });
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
    const apply = () => {
      if (next === "system") delete root.dataset.theme;
      else root.dataset.theme = next;
      render();
    };
    // A soft cross-fade between themes where the browser can, instead of a flash.
    if (document.startViewTransition && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
      // A quick second click skips the first fade; that is fine, not an error.
      document.startViewTransition(apply).ready.catch(() => {});
    } else {
      apply();
    }
    pulse(toggle);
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
      pulse(button);
    });
  }
})();

// The Paste text / Upload PDF switch.
(() => {
  "use strict";
  const radios = [document.getElementById("mode-text"), document.getElementById("mode-pdf")];
  const seg = document.querySelector(".seg");
  if (!seg || radios.some((radio) => !radio)) return;

  // Frequency of use: open on whichever way this browser used last (kept only in this browser).
  if (!document.querySelector(".notice-error")) {
    try {
      const last = localStorage.getItem("hp-mode");
      if (last === "pdf") radios[1].checked = true;
    } catch (e) { /* storage blocked: start on Paste text */ }
  }
  for (const radio of radios) {
    radio.addEventListener("change", () => {
      try { localStorage.setItem("hp-mode", radio.value); } catch (e) { /* storage blocked */ }
    });
  }

  // Rubberband past the edge: drag the thumb; beyond either end it stretches with growing resistance,
  // and on release it springs to the nearer side. A plain click still goes to the label.
  const thumb = seg.querySelector(".seg-thumb");
  const rubber = (x, limit) => Math.sign(x) * (1 - 1 / (Math.abs(x) * 0.55 / limit + 1)) * limit;
  let startX = null, base = 0, width = 0, dragging = false;
  seg.addEventListener("pointerdown", (event) => {
    if (event.pointerType === "mouse" && event.button !== 0) return;
    startX = event.clientX;
    width = thumb.offsetWidth;
    base = radios[1].checked ? width : 0;
    dragging = false;
  });
  seg.addEventListener("pointermove", (event) => {
    if (startX === null) return;
    const dx = event.clientX - startX;
    if (!dragging) {
      if (Math.abs(dx) < 6) return;
      dragging = true;
      seg.classList.add("is-dragging");
      seg.setPointerCapture(event.pointerId);
    }
    let x = base + dx;
    if (x < 0) x = rubber(x, width * 0.3);
    else if (x > width) x = width + rubber(x - width, width * 0.3);
    thumb.style.transform = `translateX(${x}px)`;
  });
  const end = (event) => {
    if (startX === null) return;
    const x = base + (event.clientX - startX);
    startX = null;
    if (!dragging) return;
    seg.classList.remove("is-dragging");
    thumb.style.transform = "";
    const pick = radios[x > width / 2 ? 1 : 0];
    if (!pick.checked) {
      pick.checked = true;
      pick.dispatchEvent(new Event("change", { bubbles: true }));
    }
  };
  seg.addEventListener("pointerup", end);
  seg.addEventListener("pointercancel", end);
  // A click that ends a drag should not also flip the switch through a label.
  seg.addEventListener("click", (event) => { if (dragging) { event.preventDefault(); dragging = false; } }, true);
})();

// Reveal with a mask: uncover marked parts as they scroll into view (they are visible without this script).
(() => {
  "use strict";
  const parts = document.querySelectorAll(".reveal");
  if (!parts.length) return;
  if (!("IntersectionObserver" in window)) { for (const part of parts) part.classList.add("in"); return; }
  const watcher = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      entry.target.classList.add("in");
      watcher.unobserve(entry.target);
    }
  }, { threshold: 0.2 });
  for (const part of parts) watcher.observe(part);
})();

// Doherty threshold: fetch a page while the pointer rests on its link, so it opens almost at once.
(() => {
  "use strict";
  const done = new Set();
  const warm = (event) => {
    const link = event.target.closest && event.target.closest("a[href^='/']");
    if (!link || link.origin !== location.origin || link.pathname === location.pathname) return;
    if (link.pathname.startsWith("/static/") || done.has(link.href)) return;
    done.add(link.href);
    const hint = document.createElement("link");
    hint.rel = "prefetch";
    hint.href = link.href;
    document.head.append(hint);
  };
  for (const type of ["pointerover", "focusin", "touchstart"]) {
    document.addEventListener(type, warm, { passive: true });
  }
})();

// The animated background (bg.js, built from frontend/ with three.js). Decoration only: it loads after the page
// is ready, and only when the device can afford it. Without it the CSS backdrop (glow and dot grid) stays.
(() => {
  "use strict";
  const host = document.querySelector("[data-backdrop]");
  if (!host || !window.matchMedia || matchMedia("print").matches) return;
  const connection = navigator.connection || {};
  if (connection.saveData || /(^|-)2g$/.test(connection.effectiveType || "")) return;
  if (navigator.deviceMemory && navigator.deviceMemory < 2) return;
  let gl = null;
  try {
    const probe = document.createElement("canvas");
    gl = probe.getContext("webgl2") || probe.getContext("webgl");
  } catch (e) { gl = null; }
  if (!gl) return;
  const lose = gl.getExtension("WEBGL_lose_context");
  if (lose) lose.loseContext();
  const go = () => {
    import(host.dataset.backdrop).then((background) => {
      const stop = background.start(host, {
        still: matchMedia("(prefers-reduced-motion: reduce)").matches,
        small: matchMedia("(max-width: 700px)").matches,
        quiet: document.body.dataset.bg === "quiet",
      });
      if (stop) document.documentElement.classList.add("bg-on");
    }).catch(() => { /* the CSS backdrop stays */ });
  };
  const later = () => ("requestIdleCallback" in window ? requestIdleCallback(go, { timeout: 1500 }) : setTimeout(go, 400));
  if (document.readyState === "complete") later();
  else window.addEventListener("load", later, { once: true });
})();

// Pointer feel: presses show on iPhones too, and cards light up where the mouse is.
(() => {
  "use strict";
  // iOS Safari only applies :active styles when the page listens for touches.
  document.addEventListener("touchstart", () => {}, { passive: true });
  if (!window.matchMedia || !matchMedia("(hover: hover) and (pointer: fine)").matches) return;
  const CARDS = ".tile, .checks-grid li, .flow li";
  let card = null;
  let x = 0;
  let y = 0;
  let frame = 0;
  const paint = () => {
    frame = 0;
    if (!card) return;
    const box = card.getBoundingClientRect();
    card.style.setProperty("--mx", `${Math.round(x - box.left)}px`);
    card.style.setProperty("--my", `${Math.round(y - box.top)}px`);
  };
  document.addEventListener("pointermove", (event) => {
    card = event.target instanceof Element ? event.target.closest(CARDS) : null;
    x = event.clientX;
    y = event.clientY;
    if (card && !frame) frame = requestAnimationFrame(paint);
  }, { passive: true });
})();
