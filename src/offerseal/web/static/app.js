// OfferSeal: progressive enhancement only. Every form works without this file.
// Pulse to confirm: a ring grows and fades around something that was just accepted.
const pulse = (element) => {
  element.classList.remove("pulse");
  requestAnimationFrame(() => element.classList.add("pulse"));  // the next frame, so no layout is forced now
  element.addEventListener("animationend", () => element.classList.remove("pulse"), { once: true });
};

// Motion. One rule keeps it fast: the page changes at once, and the movement only decorates a change that has
// already happened. Nothing waits for an animation, so it can be cut short, skipped or turned off (the
// reduced-motion setting) and everything still works. Only transform, opacity, clip-path and small blurs move.
const calm = matchMedia("(prefers-reduced-motion: reduce)");
const EASE = "cubic-bezier(.2, .8, .2, 1)";
const SPRING = "cubic-bezier(.34, 1.4, .64, 1)";
const play = (element, frames, options) =>
  element && element.animate && !calm.matches ? element.animate(frames, { easing: EASE, duration: 200, ...options }) : null;
const svgIcon = (d, name = "i") => {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 20 20");
  svg.setAttribute("class", name);
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", d);
  svg.append(path);
  return svg;
};
const tick = () => svgIcon("M4.5 10.5l3.5 3.5 7.5-8", "i tick");  // draws itself (app.css)

// Text state swap: new words in the same place.
const swapText = (element, text) => {
  if (!element || element.textContent === text) return;
  element.textContent = text;
  play(element, [{ opacity: 0, transform: "translateY(.45em)", filter: "blur(3px)" }, { opacity: 1, transform: "none", filter: "blur(0)" }], { duration: 180 });
};
// A button's words in a <span>, so they can be swapped without touching its icon.
const labelOf = (button) => {
  const found = button.querySelector("span:not(.spinner)");
  if (found) return found;
  const node = [...button.childNodes].find((n) => n.nodeType === 3 && n.textContent.trim());
  const span = document.createElement("span");
  span.className = "label";
  span.textContent = node ? node.textContent.trim() : "";
  if (node) node.replaceWith(span); else button.append(span);
  return span;
};
// Icon swap: the button's icon turns into a tick for a moment, then back.
const confirmIcon = (button) => {
  const icon = button.querySelector("svg.i:not(.tick)");
  if (!icon || button.querySelector(".tick")) return;
  const done = tick();
  icon.replaceWith(done);
  setTimeout(() => {
    done.replaceWith(icon);
    play(icon, [{ opacity: 0, transform: "scale(.5)" }, { opacity: 1, transform: "none" }], { easing: SPRING });
  }, 1600);
};
// Error shake: short, and only for something the person just tried.
const shake = (element) => play(element, [0, -7, 6, -4, 2, 0].map((x) => ({ transform: `translateX(${x}px)` })), { duration: 300, easing: "ease-out" });

// Toast: one short message at a time, above the phone's bottom bar. Screen readers hear it too.
const toasts = document.createElement("div");
toasts.className = "toasts no-print";
toasts.setAttribute("role", "status");
document.body.append(toasts);
let closeToast = null;
const toast = (text, { action, run } = {}) => {
  if (closeToast) closeToast(true);
  const box = document.createElement("div");
  box.className = "toast";
  const words = document.createElement("span");
  words.textContent = text;
  box.append(tick(), words);
  let timer = 0;
  const close = (now) => {
    clearTimeout(timer);
    if (closeToast === close) closeToast = null;
    const out = now ? null : play(box, [{ opacity: 1, transform: "none" }, { opacity: 0, transform: "translateY(8px) scale(.96)" }], { duration: 140, fill: "forwards" });
    if (out) out.finished.then(() => box.remove(), () => box.remove()); else box.remove();
  };
  const wait = () => { clearTimeout(timer); timer = setTimeout(close, action ? 7000 : 2600); };
  if (action) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = action;
    button.addEventListener("click", () => { close(); run(); });
    box.append(button);
  }
  for (const type of ["pointerenter", "focusin"]) box.addEventListener(type, () => clearTimeout(timer));
  for (const type of ["pointerleave", "focusout"]) box.addEventListener(type, wait);
  toasts.append(box);
  closeToast = close;
  play(box, [{ opacity: 0, transform: "translateY(14px) scale(.92)" }, { opacity: 1, transform: "none" }], { duration: 240, easing: SPRING });
  wait();
};

// Confetti: only when a company has sealed a letter. Never after an offer check, where it would look like
// "this offer is safe", which OfferSeal never says.
const confetti = (from) => {
  if (calm.matches || !from || !from.animate) return;
  const box = from.getBoundingClientRect();
  const layer = document.createElement("div");
  layer.className = "confetti";
  layer.setAttribute("aria-hidden", "true");
  const ended = [];
  for (let i = 0; i < 28; i++) {
    const bit = document.createElement("i");
    bit.className = `bit-${i % 4}`;
    bit.style.left = `${box.left + box.width / 2}px`;
    bit.style.top = `${box.top + box.height / 2}px`;
    layer.append(bit);
    const angle = -Math.PI / 2 + (Math.random() - 0.5) * 2.4;
    const speed = 90 + Math.random() * 150;
    const x = Math.cos(angle) * speed;
    const y = Math.sin(angle) * speed;
    const turn = (Math.random() - 0.5) * 900;
    ended.push(bit.animate([
      { transform: "translate(0, 0) rotate(0)", opacity: 1 },
      { transform: `translate(${x}px, ${y}px) rotate(${turn * 0.6}deg)`, opacity: 1, offset: 0.4, easing: "cubic-bezier(.4, 0, .9, .6)" },
      { transform: `translate(${x * 1.35}px, ${y + 230}px) rotate(${turn}deg)`, opacity: 0 },
    ], { duration: 800 + Math.random() * 450, easing: "cubic-bezier(.1, .8, .3, 1)", fill: "forwards" }).finished);
  }
  document.body.append(layer);
  Promise.allSettled(ended).then(() => layer.remove());
};

// Words or digits that arrive one after another. The plain text goes back as soon as they have landed, and screen
// readers are given the whole text all along.
const arrive = (element, pieces, frames, options, gap) => {
  if (calm.matches || !element.animate || element.childElementCount || !element.textContent.trim()) return;
  const text = element.textContent;
  const heard = document.createElement("span");
  heard.className = "sr";
  heard.textContent = text;
  const seen = document.createElement("span");
  seen.setAttribute("aria-hidden", "true");
  const moving = pieces(text).map((piece) => {
    const span = document.createElement("span");
    span.className = "piece";
    span.textContent = piece;
    seen.append(span);
    return span;
  });
  element.replaceChildren(heard, seen);
  const ended = moving.map((span, i) => span.animate(frames, { delay: i * gap, fill: "backwards", ...options }).finished);
  Promise.allSettled(ended).then(() => { element.textContent = text; });
};
// Each digit springs up from small. Opacity stays up throughout, so the number — often the biggest thing on the
// page and the one being waited for — is painted on the first frame and the movement never delays it.
const popNumber = (element) => arrive(element, (text) => [...text.trim()],
  [{ transform: "translateY(.3em) scale(.4)" }, { transform: "none" }], { duration: 420, easing: SPRING }, 34);

// 3D tilt: a flat thing that stands for a real one leans towards the mouse. Mouse only, one update a frame.
const tilt = (element, most = 9) => {
  if (!element || !matchMedia("(hover: hover) and (pointer: fine)").matches) return;
  let queued = false, x = 0, y = 0;
  element.addEventListener("pointermove", (event) => {
    if (calm.matches) return;
    x = event.offsetX / element.offsetWidth - 0.5;
    y = event.offsetY / element.offsetHeight - 0.5;
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => {
      queued = false;
      element.style.transform = `perspective(700px) rotateX(${(-y * most).toFixed(2)}deg) rotateY(${(x * most).toFixed(2)}deg)`;
    });
  });
  element.addEventListener("pointerleave", () => requestAnimationFrame(() => { element.style.transform = ""; }));
};

// Phone photos are often over the upload limit. Shrink one in the browser (long side at most 2600 px, which keeps
// letters and QR codes readable) and save it as JPEG. Anything else, or a photo the browser can't open, comes back as is.
const MB = 1048576;
const fitImage = async (file, maxBytes) => {
  if (file.size <= maxBytes || !/^image\/(jpeg|png|webp)$/.test(file.type)) return file;
  try {
    const bitmap = await createImageBitmap(file);
    for (const [side, quality] of [[2600, 0.88], [2000, 0.8], [1600, 0.72]]) {
      const scale = Math.min(1, side / Math.max(bitmap.width, bitmap.height));
      const canvas = document.createElement("canvas");
      canvas.width = Math.round(bitmap.width * scale);
      canvas.height = Math.round(bitmap.height * scale);
      const g = canvas.getContext("2d");
      g.fillStyle = "#fff";
      g.fillRect(0, 0, canvas.width, canvas.height);
      g.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
      const blob = await new Promise((done) => canvas.toBlob(done, "image/jpeg", quality));
      if (blob && blob.size <= maxBytes) {
        return new File([blob], file.name.replace(/\.\w+$/, "") + ".jpg", { type: "image/jpeg", lastModified: file.lastModified });
      }
    }
  } catch (e) { /* the browser can't decode it: leave it to the size check */ }
  return file;
};
const sizeText = (bytes) => bytes < MB ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / MB).toFixed(1)} MB`;

(() => {
  "use strict";

  // The page is the answer to a form: make its history entry a plain one, so Back and Forward don't send the
  // form again (the browser keeps no copy of the answer, to keep the offer private).
  if (document.body.hasAttribute("data-posted") && history.replaceState) {
    history.replaceState(history.state, "", location.href);
  }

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

  // One file at a time (check and verify): a big photo is shrunk to fit; anything else too big is explained now,
  // not after a long upload.
  for (const input of document.querySelectorAll("input[type=file][data-max-mb]:not([multiple])")) {
    const limit = Number(input.dataset.maxMb) * MB;
    const note = document.querySelector(`[data-paste-file-msg="${input.id}"]`);
    let busy = false;
    input.addEventListener("change", async () => {
      const file = input.files && input.files[0];
      if (busy || !file || file.size <= limit || typeof DataTransfer === "undefined") return;
      busy = true;
      if (note) note.textContent = `Making ${file.name} smaller to upload…`;
      const fitted = await fitImage(file, limit);
      const list = new DataTransfer();
      if (fitted.size <= limit) {
        list.items.add(fitted);
        if (note) note.textContent = `${file.name} was ${sizeText(file.size)}, so it was made smaller (${sizeText(fitted.size)}) to upload.`;
      } else if (note) {
        note.textContent = `${file.name} is ${sizeText(file.size)}; the limit is ${input.dataset.maxMb} MB. Upload a screenshot of the page with the offer, or paste its text.`;
      }
      input.files = list.files;
      input.dispatchEvent(new Event("change", { bubbles: true }));
      busy = false;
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

  // Peak-end: a result ends with something kind to do next. Only the site's address is shared, never the result.
  for (const button of document.querySelectorAll("[data-share-site]")) {
    button.hidden = false;
    button.addEventListener("click", async () => {
      const url = location.origin + "/";
      try {
        if (navigator.share) {
          await navigator.share({ title: "OfferSeal", text: "Check a job offer for warning signs before you reply. Free, nothing stored.", url });
          return;
        }
        await navigator.clipboard.writeText(url);
        toast("Link copied");
      } catch (e) { /* closed the share sheet */ }
    });
  }


  // Share a result from a phone (WhatsApp, Messages...): the headline and the names of the signs, never the offer's
  // own words. Computers keep "Copy summary", which is quicker there.
  for (const button of document.querySelectorAll("[data-share-result]")) {
    const summary = document.getElementById(button.dataset.shareResult);
    if (!summary || !navigator.share || !matchMedia("(pointer: coarse)").matches) continue;
    button.hidden = false;
    button.addEventListener("click", async () => {
      try { await navigator.share({ text: summary.textContent.trim() }); } catch (e) { /* closed the share sheet */ }
    });
  }

  // "Add to my phone": shown only when the browser says OfferSeal can be installed, and gone once it is.
  const installButtons = document.querySelectorAll("[data-install]");
  if (installButtons.length) {
    let offer = null;
    const show = (on) => { for (const button of installButtons) button.hidden = !on; };
    addEventListener("beforeinstallprompt", (event) => { event.preventDefault(); offer = event; show(true); });
    addEventListener("appinstalled", () => { offer = null; show(false); });
    for (const button of installButtons) {
      button.addEventListener("click", async () => {
        if (!offer) return;
        offer.prompt();
        await offer.userChoice;
        offer = null;  // the browser allows one prompt for each offer
        show(false);
      });
    }
  }

  // "Was this result right?": one tap sends only "yes" or "no" to the counts on /impact; nothing about the offer.
  for (const box of document.querySelectorAll("[data-feedback]")) {
    box.hidden = false;
    for (const button of box.querySelectorAll("[data-answer]")) {
      button.addEventListener("click", async () => {
        const thanks = document.createElement("span");
        thanks.textContent = "Thanks. That helps make OfferSeal more accurate.";
        box.replaceChildren(tick(), thanks);
        play(thanks, [{ opacity: 0, transform: "translateY(.45em)" }, { opacity: 1, transform: "none" }]);
        try {
          await fetch("/api/v1/feedback", {
            method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ answer: button.dataset.answer, token: box.dataset.feedback || "" }),
          });
        } catch (e) { /* offline: the thanks still stands */ }
      });
    }
  }

  // An error from the server: bring it into view, so on a phone it isn't hidden above the fold.
  const serverError = document.querySelector(".notice-error:not([hidden])");
  if (serverError) {
    serverError.setAttribute("tabindex", "-1");
    serverError.scrollIntoView({ block: "center" });
    serverError.focus({ preventScroll: true });
    shake(serverError);
  }

  // An empty form: say so at once instead of sending it.
  // The CV check: a CV file or pasted text is needed; say so at once instead of after a round trip.
  for (const form of document.querySelectorAll("form[data-need-cv]")) {
    const box = form.querySelector("[data-empty-error]");
    form.addEventListener("submit", (event) => {
      const file = form.querySelector("input[type=file]");
      const text = form.querySelector("textarea[name=cv_text]");
      if ((file && file.files.length) || (text && text.value.trim()) || !box) return;
      event.preventDefault();
      box.hidden = false;
      box.scrollIntoView({ block: "center" });
      box.focus({ preventScroll: true });
      shake(box);
    });
    form.addEventListener("input", () => { if (box) box.hidden = true; });
    form.addEventListener("change", () => { if (box) box.hidden = true; });
  }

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
      shake(box);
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
      const label = labelOf(button);
      button.dataset.label = label.textContent;
      swapText(label, form.dataset.busy);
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
      // A quick answer needs no more than the button. A slower one shows the outline of the result on its way.
      const waits = [setTimeout(() => skeleton(form), 280), setTimeout(() => {
        const long = form.dataset.busyLong || "Still reading… photos take a few seconds";
        swapText(label, long);
        swapText(form.querySelector(".skel-say"), long);
      }, 3000)];
      addEventListener("pagehide", () => waits.forEach(clearTimeout), { once: true });
    }, 0));
  }
  // Skeleton: the shape of a result, laid over the form while the server works. The form stays underneath.
  const skeleton = (form) => {
    if (!form.matches(".card") || form.querySelector(".skel")) return;
    const part = (name, ...inside) => { const e = document.createElement("div"); e.className = name; e.append(...inside); return e; };
    const row = () => part("skel-row", part("skel-dot"), part("skel-lines", part("skel-line is-title"), part("skel-line"), part("skel-line is-short")));
    const say = part("skel-say", form.dataset.busy);
    const cover = part("skel", say, row(), row(), part("skel-lines", part("skel-line"), part("skel-line"), part("skel-line is-short")));
    cover.setAttribute("aria-hidden", "true");
    form.append(cover);
    play(cover, [{ opacity: 0 }, { opacity: 1 }], { duration: 160 });
  };
  window.addEventListener("pageshow", (event) => {
    if (!event.persisted) return;
    document.documentElement.classList.remove("is-busy");
    for (const cover of document.querySelectorAll(".skel")) cover.remove();
    for (const button of document.querySelectorAll("button.is-busy")) {
      labelOf(button).textContent = button.dataset.label;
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
  // Tesler's law: the person shouldn't have to find the upload box. A file dropped anywhere on the page goes to it,
  // and the form switches to upload by itself.
  if (pasteTarget && typeof DataTransfer !== "undefined") {
    const box = pasteTarget.closest("form");
    const hasFiles = (event) => event.dataTransfer && [...event.dataTransfer.types].includes("Files");
    let depth = 0;
    window.addEventListener("dragenter", (event) => { if (hasFiles(event)) { depth += 1; box.classList.add("is-file-over"); } });
    window.addEventListener("dragleave", () => { depth = Math.max(0, depth - 1); if (!depth) box.classList.remove("is-file-over"); });
    window.addEventListener("dragover", (event) => { if (hasFiles(event)) event.preventDefault(); });
    window.addEventListener("drop", (event) => {
      depth = 0;
      box.classList.remove("is-file-over");
      if (event.defaultPrevented || !hasFiles(event) || !event.dataTransfer.files.length) return;
      event.preventDefault();
      const list = new DataTransfer();
      list.items.add(event.dataTransfer.files[0]);
      pasteTarget.files = list.files;
      const mode = pasteTarget.dataset.pasteMode && document.getElementById(pasteTarget.dataset.pasteMode);
      if (mode) { mode.checked = true; mode.dispatchEvent(new Event("change", { bubbles: true })); }
      const details = pasteTarget.closest("details");
      if (details) details.open = true;
      pasteTarget.dispatchEvent(new Event("change", { bubbles: true }));
      box.scrollIntoView({ behavior: "smooth", block: "center" });
    });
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

  // Clear: the box is empty at once and the old words dissolve above it. Undo puts them back (kept in this page only).
  for (const button of document.querySelectorAll("[data-clear]")) {
    const box = document.getElementById(button.dataset.clear);
    if (!box) continue;
    const sync = () => {
      const full = box.value.trim() !== "";
      button.hidden = !full;
      box.classList.toggle("has-text", full);
    };
    const fill = (text) => { box.value = text; box.dispatchEvent(new Event("input", { bubbles: true })); };
    box.addEventListener("input", sync);
    sync();
    button.addEventListener("click", () => {
      const text = box.value;
      const ghost = document.createElement("div");
      ghost.className = "ghost-text";
      ghost.setAttribute("aria-hidden", "true");
      ghost.textContent = text.slice(0, 1500);
      const gone = play(ghost, [{ opacity: 1, filter: "blur(0)", transform: "none" }, { opacity: 0, filter: "blur(7px)", transform: "translateY(-6px) scale(1.01)" }], { duration: 320 });
      if (gone) { box.parentElement.append(ghost); gone.finished.then(() => ghost.remove(), () => ghost.remove()); }
      fill("");
      box.focus({ preventScroll: true });
      toast(button.dataset.done, { action: button.dataset.undo, run: () => { fill(text); box.focus(); } });
    });
  }

  // Text boxes grow with what is pasted, and Ctrl+Enter (Cmd+Enter on a Mac) checks.
  // Browsers that can do it size the box themselves, so typing in a long offer stays quick. In the others it is
  // measured at most once a frame, and from scratch only when text was removed.
  const fluid = CSS.supports("field-sizing", "content");
  for (const box of document.querySelectorAll("textarea[data-grow]")) {
    if (fluid) {
      if (box.offsetHeight) box.style.minHeight = `${Math.min(box.offsetHeight, Math.round(window.innerHeight * 0.6))}px`;
      box.classList.add("is-fluid");
      continue;
    }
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
        if (warning) { warning.hidden = false; warning.scrollIntoView({ block: "center" }); shake(warning); }
      }
    });
  }

  // The student's college website: remembered on this device only, so every later check is compared with the
  // college's recruiter list. Clearing the box and checking an offer forgets it.
  for (const input of document.querySelectorAll("[data-remember-college]")) {
    const KEY = "offerseal-college";
    try {
      if (!input.value) {
        const saved = localStorage.getItem(KEY) || "";
        if (saved) {
          input.value = saved;
          const box = input.closest("details");
          if (box) box.open = true;
        }
      }
      if (input.value) localStorage.setItem(KEY, input.value);
      input.form?.addEventListener("submit", () => {
        const value = input.value.trim().slice(0, 253);
        if (value) localStorage.setItem(KEY, value);
        else localStorage.removeItem(KEY);
      });
    } catch {
      // Storage blocked (private mode): the box still works for this check.
    }
  }

  // Print buttons (shown only when this script runs).
  for (const button of document.querySelectorAll("[data-print]")) {
    button.hidden = false;
    button.addEventListener("click", () => window.print());
  }

  // Copy buttons on code blocks, with a pulse to confirm. A button with a <span> keeps its icon.
  for (const button of document.querySelectorAll("[data-copy]")) {
    const code = document.getElementById(button.dataset.copy);
    if (!code || !navigator.clipboard) continue;
    button.hidden = false;
    const label = labelOf(button);
    const original = label.textContent;
    let back = 0;
    button.addEventListener("click", async () => {
      let copied = true;
      try { await navigator.clipboard.writeText(code.textContent.trim()); } catch (e) { copied = false; }
      if (button.dataset.toast && copied) { toast(button.dataset.toast); return; }
      swapText(label, copied ? "Copied" : "Couldn't copy");
      if (copied) { pulse(button); confirmIcon(button); } else { shake(button); }
      clearTimeout(back);
      back = setTimeout(() => swapText(label, original), 1800);
    });
  }

  // "Share or save": the button opens into its own menu, in place. Escape, a click elsewhere or a choice closes it.
  for (const box of document.querySelectorAll("[data-morph]")) {
    const open = box.querySelector(".morph-open");
    const menu = box.querySelector(".morph-menu");
    const items = [...menu.querySelectorAll(".morph-item:not([hidden])")];
    if (!items.length) continue;
    box.hidden = false;
    const small = () => `inset(0 0 ${Math.max(0, menu.offsetHeight - open.offsetHeight)}px 0 round 14px)`;
    const set = (on, refocus) => {
      if (on === !menu.hidden) return;
      open.setAttribute("aria-expanded", String(on));
      if (on) {
        menu.hidden = false;
        play(menu, [{ clipPath: small(), opacity: 0.4 }, { clipPath: "inset(0 0 0 0 round 18px)", opacity: 1 }], { duration: 220 });
        items.forEach((item, i) => play(item, [{ opacity: 0, transform: "translateY(-6px)" }, { opacity: 1, transform: "none" }], { duration: 180, delay: 30 + i * 22, fill: "backwards" }));
        menu.scrollIntoView({ block: "nearest", behavior: calm.matches ? "auto" : "smooth" });
        items[0].focus({ preventScroll: true });
      } else {
        menu.hidden = true;
        play(open, [{ transform: "scale(.97)", opacity: 0.5 }, { transform: "none", opacity: 1 }], { duration: 140 });
        if (refocus) open.focus({ preventScroll: true });
      }
    };
    open.addEventListener("click", () => set(true));
    for (const item of items) item.addEventListener("click", () => set(false, true));
    box.addEventListener("keydown", (event) => {
      if (menu.hidden) return;
      const at = items.indexOf(document.activeElement);
      if (event.key === "Escape") { event.stopPropagation(); set(false, true); }
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        items[(at + (event.key === "ArrowDown" ? 1 : items.length - 1)) % items.length].focus();
      }
    });
    document.addEventListener("pointerdown", (event) => { if (!box.contains(event.target)) set(false); });
    box.addEventListener("focusout", (event) => { if (event.relatedTarget && !box.contains(event.relatedTarget)) set(false); });
  }

  // A number pops in once, the first time it is seen. The headline it sits under is left alone, so the answer the
  // person is waiting for paints at once.
  if (!document.documentElement.classList.contains("is-busy")) {
    const seen = new IntersectionObserver((entries) => {
      for (const entry of entries) if (entry.isIntersecting) { seen.unobserve(entry.target); popNumber(entry.target); }
    });
    for (const number of document.querySelectorAll(".ats-big strong, .ats-mini strong, .stat strong")) seen.observe(number);
  }

  // Download a table as a spreadsheet file, made in the browser: nothing is sent anywhere.
  for (const button of document.querySelectorAll("[data-download-csv]")) {
    const source = document.getElementById(button.dataset.downloadCsv);
    if (!source) continue;
    button.addEventListener("click", () => {
      // The byte-order mark makes Excel read the file as UTF-8.
      const blob = new Blob(["\ufeff" + source.textContent], { type: "text/csv;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = button.dataset.filename || "download.csv";
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 2000);
      pulse(button);
    });
  }

  // History, opt in: a short list of past results in this browser only (localStorage). Only the headline,
  // warning names and company are kept, never the offer's text, and nothing is sent anywhere.
  const HISTORY = "offerseal-history", HISTORY_ON = "offerseal-history-on";
  const pastResults = () => { try { return JSON.parse(localStorage.getItem(HISTORY) || "[]"); } catch { return []; } };
  const historyOpt = document.querySelector("[data-history]");
  if (historyOpt) {
    historyOpt.hidden = false;
    const box = historyOpt.querySelector("[data-history-on]");
    const entry = { ...JSON.parse(historyOpt.dataset.history), at: new Date().toISOString() };
    const keep = () => localStorage.setItem(HISTORY, JSON.stringify([entry, ...pastResults()].slice(0, 30)));
    box.checked = localStorage.getItem(HISTORY_ON) === "1";
    if (box.checked) keep();
    box.addEventListener("change", () => {
      if (box.checked) { localStorage.setItem(HISTORY_ON, "1"); keep(); } else localStorage.removeItem(HISTORY_ON);
    });
  }
  const historyList = document.querySelector("[data-history-list]");
  if (historyList) {
    const items = pastResults();
    const ol = historyList.querySelector("[data-history-items]");
    for (const item of items) {
      const li = document.createElement("li");
      const when = document.createElement("span");
      when.className = "small muted";
      when.textContent = new Date(item.at).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
      const what = document.createElement("strong");
      const who = String(item.company || "").replace(/\.$/, "") || (item.kind === "recruiter" ? "A recruiter" : "An offer");
      what.textContent = [who, item.headline === "Not signed" ? "" : item.headline].filter(Boolean).join(": ");
      const signs = document.createElement("span");
      signs.textContent = item.signs && item.signs.length ? `${item.warnings}: ${item.signs.join(", ")}` : item.warnings;
      li.append(when, what, signs);
      ol.append(li);
    }
    historyList.hidden = !items.length;
    historyList.querySelector("[data-history-clear]").addEventListener("click", () => {
      localStorage.removeItem(HISTORY); historyList.hidden = true;
    });
    historyList.querySelector("[data-history-off]").addEventListener("click", () => {
      localStorage.removeItem(HISTORY); localStorage.removeItem(HISTORY_ON); historyList.hidden = true;
    });
  }

  // The screener's decision and notes for each CV: kept in this page and written into the spreadsheet you
  // download or copy. Nothing is sent. Cells are quoted as Python's csv module does, and never start a formula.
  const sheet = document.getElementById("screen-csv");
  if (sheet && sheet.dataset.rows) {
    const rows = JSON.parse(sheet.dataset.rows);
    const cell = (value) => {
      const s = /^[=+\-@\t\r]/.test(String(value)) ? `'${value}` : String(value);
      return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
    };
    const write = (event) => {
      if (!event.target.closest("[data-decide]")) return;
      for (const box of document.querySelectorAll("[data-decide]")) {
        const row = rows[Number(box.dataset.decide)];
        if (!row) continue;
        row[row.length - 2] = box.querySelector("[data-decide-status]").value;
        row[row.length - 1] = box.querySelector("[data-decide-notes]").value.trim();
      }
      sheet.textContent = rows.map((r) => r.map(cell).join(",")).join("\r\n") + "\r\n";
    };
    document.addEventListener("input", write);
    document.addEventListener("change", write);
  }

  // Many files at once (CV screening): choose them, drag them or a whole folder in, or paste screenshots.
  // Every file is listed with a Remove button, and files that can't be used are named before anything is sent.
  const multi = document.querySelector("[data-multi-drop]");
  const multiInput = multi && document.getElementById(multi.htmlFor);
  if (multi && multiInput && typeof DataTransfer !== "undefined") {
    const max = Number(multiInput.dataset.max) || 20;
    const maxMb = Number(multiInput.dataset.maxMb) || 2;
    const USABLE = /\.(pdf|docx|txt|png|jpe?g|webp)$/i;
    const list = document.querySelector("[data-file-list]");
    const count = document.querySelector("[data-file-count]");
    const problem = document.querySelector("[data-files-error]");
    const chosen = [];
    let pasted = 0;
    const say = (text) => {
      if (!problem) return;
      problem.querySelector("p").textContent = text || "";
      problem.hidden = !text;
      if (text) shake(problem);
    };
    const size = (bytes) => bytes < 1048576 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1048576).toFixed(1)} MB`;
    const sync = () => {
      const files = new DataTransfer();
      for (const file of chosen) files.items.add(file);
      multiInput.files = files.files;
      multi.classList.toggle("has-file", chosen.length > 0);
      if (count) count.textContent = chosen.length ? `${chosen.length} of ${max} chosen` : "";
      list.replaceChildren(...chosen.map((file, index) => {
        const row = document.createElement("li");
        const name = document.createElement("span");
        name.className = "file-name";
        name.textContent = file.name;
        const info = document.createElement("span");
        info.className = "small muted";
        info.textContent = size(file.size);
        const remove = document.createElement("button");
        remove.type = "button";
        remove.className = "file-remove";
        remove.textContent = "Remove";
        remove.setAttribute("aria-label", `Remove ${file.name}`);
        remove.addEventListener("click", () => {
          chosen.splice(index, 1);
          sync();
          say("");
          (list.querySelector(".file-remove") || multi).focus();
        });
        row.append(name, info, remove);
        return row;
      }));
    };
    // Big photos are made smaller first, then everything is checked and listed.
    const add = async (files) => addFitted(await Promise.all([...files].map((f) => fitImage(f, maxMb * MB))));
    const addFitted = (files) => {
      const skipped = [];
      for (const file of files) {
        if (file.name.startsWith(".")) continue; // hidden files from a folder
        if (!USABLE.test(file.name)) skipped.push(`${file.name} isn't a PDF, Word, text or image file`);
        else if (!file.size) skipped.push(`${file.name} is empty`);
        else if (file.size > maxMb * 1048576) skipped.push(`${file.name} is over ${maxMb} MB`);
        else if (chosen.some((c) => c.name === file.name && c.size === file.size)) continue;
        else if (chosen.length >= max) skipped.push(`${file.name}: only ${max} at a time`);
        else chosen.push(file);
      }
      sync();
      const more = skipped.length > 3 ? ` and ${skipped.length - 3} more` : "";
      say(skipped.length ? `Not added: ${skipped.slice(0, 3).join("; ")}${more}.` : "");
      if (files.length) pulse(multi);
    };
    multiInput.addEventListener("change", () => {
      // The picker replaces the input's files: add them to the list, then put the whole list back.
      const picked = [...multiInput.files].filter((f) => !chosen.includes(f));
      if (picked.length) add(picked);
    });
    const folder = document.querySelector("[data-folder]");
    const pickFolder = document.querySelector("[data-pick-folder]");
    if (folder && pickFolder && "webkitdirectory" in folder) {
      pickFolder.addEventListener("click", () => folder.click());
      folder.addEventListener("change", () => { add([...folder.files]); folder.value = ""; });
    } else if (pickFolder) {
      pickFolder.hidden = true;
    }
    // A dropped folder is walked (two levels deep, at most 200 files), so a folder of CVs is one drag.
    const walk = async (entry, out, depth) => {
      if (out.length >= 200) return;
      if (entry.isFile) {
        out.push(await new Promise((ok, no) => entry.file(ok, no)));
      } else if (entry.isDirectory && depth < 2) {
        const reader = entry.createReader();
        for (;;) {
          const batch = await new Promise((ok, no) => reader.readEntries(ok, no));
          if (!batch.length) break;
          for (const child of batch) await walk(child, out, depth + 1);
        }
      }
    };
    for (const type of ["dragenter", "dragover"]) {
      multi.addEventListener(type, (event) => { event.preventDefault(); multi.classList.add("is-over"); });
    }
    for (const type of ["dragleave", "drop"]) multi.addEventListener(type, () => multi.classList.remove("is-over"));
    multi.addEventListener("drop", async (event) => {
      event.preventDefault();
      const transfer = event.dataTransfer;
      if (!transfer) return;
      // Entries must be taken while the drop event is still running.
      const entries = [...(transfer.items || [])].map((item) => item.webkitGetAsEntry && item.webkitGetAsEntry()).filter(Boolean);
      const plain = [...transfer.files];
      if (!entries.some((entry) => entry.isDirectory)) return add(plain);
      const out = [];
      for (const entry of entries) {
        try { await walk(entry, out, 0); } catch (e) { /* an unreadable entry is skipped */ }
      }
      add(out);
    });
    const screenshot = (file) => {
      pasted += 1;
      const ext = (file.type.split("/")[1] || "png").replace("jpeg", "jpg");
      return new File([file], `pasted-screenshot-${pasted}.${ext}`, { type: file.type });
    };
    document.addEventListener("paste", (event) => {
      const data = event.clipboardData;
      if (!data || !data.files || !data.files.length || data.getData("text/plain").trim()) return;
      event.preventDefault();
      add([...data.files].map((file) => file.name && !/^image\.\w+$/.test(file.name) ? file : screenshot(file)));
    });
    // The plus opens into the other ways to add CVs. Its drops of colour part like liquid (a filter that is on only
    // while they move); the real buttons sit on top, sharp, and work from the first frame.
    const goo = document.querySelector("[data-goo]");
    const pasteCvs = document.querySelector("[data-paste-cvs]");
    if (pasteCvs) {
      pasteCvs.hidden = !(navigator.clipboard && navigator.clipboard.read);
      pasteCvs.addEventListener("click", async () => {
        try {
          const found = [];
          for (const item of await navigator.clipboard.read()) {
            const type = item.types.find((t) => /^image\/(png|jpeg|webp)$/.test(t));
            if (type) found.push(screenshot(await item.getType(type)));
          }
          if (found.length) add(found); else say("There's no picture on your clipboard. Copy a screenshot first.");
        } catch (e) {
          say("The browser didn't allow reading the clipboard. Press Ctrl+V on this page instead.");
        }
      });
    }
    if (goo) {
      const plus = goo.querySelector(".goo-plus");
      const ways = goo.querySelector(".goo-items");
      const drops = [...goo.querySelectorAll(".goo-shapes i:not(.goo-dot)")];
      const buttons = [...ways.querySelectorAll("button")];
      buttons.forEach((button, i) => { drops[i].hidden = button.hidden; });
      goo.hidden = buttons.every((button) => button.hidden);
      plus.addEventListener("click", () => {
        const on = plus.getAttribute("aria-expanded") !== "true";
        plus.setAttribute("aria-expanded", String(on));
        goo.classList.toggle("is-open", on);
        ways.hidden = !on;
        if (!on || calm.matches || !plus.animate) return;
        goo.classList.add("is-moving");
        const start = plus.getBoundingClientRect();
        const ended = drops.filter((drop) => !drop.hidden).map((drop, i) => {
          const gap = drop.getBoundingClientRect().left - start.left;
          return drop.animate([{ transform: `translateX(${-gap}px) scaleX(.35)` }, { transform: "none" }], { duration: 360, delay: i * 40, easing: SPRING, fill: "backwards" }).finished;
        });
        buttons.forEach((button, i) => play(button, [{ opacity: 0 }, { opacity: 1 }], { duration: 160, delay: 110 + i * 50, fill: "backwards" }));
        Promise.allSettled(ended).then(() => goo.classList.remove("is-moving"));
      });
    }
    const form = multi.closest("form");
    if (form) {
      form.addEventListener("submit", (event) => {
        if (chosen.length) return;
        event.preventDefault();
        say("Choose the CVs to screen first.");
        problem.focus({ preventScroll: false });
      });
    }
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
      if (next === "system") localStorage.removeItem("offerseal-theme");
      else localStorage.setItem("offerseal-theme", next);
    } catch (e) { /* storage blocked: the choice lasts for this page only */ }
    const apply = () => {
      if (next === "system") delete root.dataset.theme;
      else root.dataset.theme = next;
      render();
      if (globalThis.offersealThemeBar) globalThis.offersealThemeBar();
    };
    // A soft cross-fade between themes on computers, instead of a flash. Phones switch at once: the fade needs a
    // picture of the whole page first, which a slow phone takes a fifth of a second to make.
    if (document.startViewTransition && !calm.matches && matchMedia("(pointer: fine)").matches) {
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
      const last = localStorage.getItem("offerseal-mode");
      if (last === "pdf") radios[1].checked = true;
    } catch (e) { /* storage blocked: start on Paste text */ }
  }
  for (const radio of radios) {
    radio.addEventListener("change", () => {
      try { localStorage.setItem("offerseal-mode", radio.value); } catch (e) { /* storage blocked */ }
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

// Presses show on iPhones too: iOS Safari only applies :active styles when the page listens for touches.
document.addEventListener("touchstart", () => {}, { passive: true });

// Sealing an offer letter in the browser (/sign). The private key is made or opened here and never sent anywhere;
// only the finished code, which is public and printed on the letter anyway, is sent to draw its QR image.
(() => {
  "use strict";
  const app = document.querySelector("[data-sign-app]");
  if (!app) return;
  const subtle = window.crypto && crypto.subtle;
  const ED = { name: "Ed25519" };
  const $ = (selector) => document.querySelector(selector);
  const b64url = (bytes) => btoa(String.fromCharCode(...new Uint8Array(bytes))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  const utf8 = (text) => new TextEncoder().encode(text);
  let key = null;

  const supported = async () => {
    if (!subtle) return false;
    try { await subtle.generateKey(ED, false, ["sign"]); return true; } catch (e) { return false; }
  };
  const showPublic = async (privateKey) => {
    const jwk = await subtle.exportKey("jwk", privateKey);
    $("[data-public-x]").textContent = jwk.x;
    $("[data-key-public]").hidden = false;
    step("letter");
    const kid = $("[data-kid]").value.trim() || new Date().toISOString().slice(0, 7);
    $("[data-kid]").value = kid;
    $("[data-to-companies]").href = `/companies?key=${encodeURIComponent(jwk.x)}&kid=${encodeURIComponent(kid)}#build`;
  };
  const pem = (der) => {
    const body = btoa(String.fromCharCode(...new Uint8Array(der))).match(/.{1,64}/g).join("\n");
    return `-----BEGIN PRIVATE KEY-----\n${body}\n-----END PRIVATE KEY-----\n`;
  };
  const say = (text) => { const box = $("[data-sign-error]"); box.textContent = text || ""; box.hidden = !text; if (text) shake(box); };
  tilt($("[data-qr]"));

  for (const radio of document.querySelectorAll("[data-doc]")) {
    radio.addEventListener("change", () => {
      if (!radio.checked) return;
      $("[data-date-label]").textContent = { interview: "Interview date", certificate: "Completion date" }[radio.value] || "Start date";
    });
  }
    const step = (name) => {
    const order = ["key", "letter", "qr"];
    for (const item of document.querySelectorAll("[data-sign-step]")) {
      const at = order.indexOf(item.dataset.signStep);
      const now = order.indexOf(name);
      item.classList.toggle("is-done", at < now || (name === "qr" && at === now));
      item.classList.toggle("is-now", at === now && name !== "qr");
      if (at === now) item.setAttribute("aria-current", "step"); else item.removeAttribute("aria-current");
    }
  };
  supported().then((ok) => {
    if (!ok) { $("[data-sign-unsupported]").hidden = false; return; }
    app.hidden = false;
    $("[data-sign-steps]").hidden = false;
  });

  $("[data-make-key]").addEventListener("click", async () => {
    const pair = await subtle.generateKey(ED, true, ["sign", "verify"]);
    key = pair.privateKey;
    const kid = $("[data-kid]").value.trim() || new Date().toISOString().slice(0, 7);
    $("[data-kid]").value = kid;
    const file = new Blob([pem(await subtle.exportKey("pkcs8", key))], { type: "application/x-pem-file" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(file);
    link.download = `offerseal-key-${kid}.pem`;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href), 2000);
    $("[data-key-status]").textContent = `New key made and downloaded as ${link.download}. Keep that file safe.`;
    await showPublic(key);
  });

  $("[data-key-file]").addEventListener("change", async (event) => {
    const file = event.target.files[0];
    if (!file) return;
    try {
      const text = await file.text();
      const body = text.replace(/-----(BEGIN|END) PRIVATE KEY-----/g, "").replace(/\s+/g, "");
      const der = Uint8Array.from(atob(body), (c) => c.charCodeAt(0));
      key = await subtle.importKey("pkcs8", der, ED, true, ["sign"]);
      $("[data-key-status]").textContent = `Using ${file.name}. It stays in this browser.`;
      await showPublic(key);
    } catch (e) {
      key = null;
      $("[data-key-status]").textContent = "That file isn't an OfferSeal private key (a PEM file from 'Make a new key' or 'offerseal keys new').";
    }
    event.target.value = "";
  });

  // One sealed code: the claims, signed with the key in this browser, and its verify link.
  const cleanDomain = (value) => String(value).trim().toLowerCase().replace(/^https?:\/\//, "").replace(/[/?#].*$/, "")
    .replace(/^www\./, "").replace(/\.$/, "");
  const seal = async (details, iss, kid, doc, extra = {}) => {
    const random = crypto.getRandomValues(new Uint8Array(8));
    const claims = {
      iss,
      jti: [...random].map((b) => b.toString(16).padStart(2, "0")).join(""),
      iat: Math.floor(Date.now() / 1000),
      doc,
      name: String(details.name || "").trim(),
      role: String(details.role || "").trim(),
      start: String(details.start || "").trim(),
      pay: String(details.pay || "").trim(),
      ...extra,
    };
    // An optional end date: the last second of that day in India. After it, checks say the offer has ended.
    const until = String(details.open_until || "").trim();
    if (until) {
      const exp = Math.floor(Date.parse(`${until}T23:59:59+05:30`) / 1000);
      if (!Number.isFinite(exp)) throw new Error("Write the 'open until' date as YYYY-MM-DD.");
      if (exp <= claims.iat) throw new Error("The 'open until' date has passed. Pick a later day or leave it empty.");
      claims.exp = exp;
    }
    for (const name of Object.keys(claims)) if (claims[name] === "") delete claims[name];
    const header = { alg: "EdDSA", kid, typ: "hiring-doc+jws" };
    const input = `${b64url(utf8(JSON.stringify(header)))}.${b64url(utf8(JSON.stringify(claims)))}`;
    const code = `${input}.${b64url(await subtle.sign(ED, key, utf8(input)))}`;
    if (code.length > 4096) throw new Error("The details are too long for a QR code. Shorten the role or pay text.");
    return { claims, link: `${location.origin}/v#${code}` };
  };
  // Drawn here (static/qr.js), so the signed link is never sent anywhere to make its picture.
  const qrBlob = (link) => window.OfferSealQR.png(link);
  const slug = (text) => String(text || "letter").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "letter";
  const save = (blob, name) => {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = name;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href), 4000);
  };
  const settings = () => {
    const form = new FormData($("[data-sign-form]"));
    const iss = cleanDomain(form.get("iss"));
    if (!/^[a-z0-9-]+(\.[a-z0-9-]+)+$/.test(iss)) throw new Error("Enter your website as a plain domain, such as example.com.");
    const kid = String(form.get("kid")).trim();
    if (!kid) throw new Error("Enter the key name (kid).");
    const doc = ["interview", "certificate"].includes(form.get("doc")) ? form.get("doc") : "offer";
    return { form, iss, kid, doc };
  };
  let lastLink = null;
  let lastName = "letter";
  let lastSeal = null;  // what was sealed last, to seal again with the letter's PDF fingerprint when stamping
  // Show a sealed letter's QR code, link and ID (again after stamping, so the page matches the PDF).
  const showSeal = async (claims, link) => {
    const image = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = reject;
      qrBlob(link).then((blob) => reader.readAsDataURL(blob), reject);
    });
    lastLink = link;
    lastName = slug(claims.name);
    $("[data-qr]").src = image;
    $("[data-qr-download]").href = image;
    $("[data-qr-download]").download = `offerseal-${lastName}.png`;
    $("[data-link]").textContent = link;
    $("[data-letter-id]").textContent = claims.jti;
    $("#sealed-link").textContent = link;
    $("[data-open-link]").href = link;
  };

  $("[data-sign-form]").addEventListener("submit", async (event) => {
    event.preventDefault();
    say("");
    if (!key) { say("Make a key or open your key file first (step 1)."); return; }
    try {
      const { form, iss, kid, doc } = settings();
      const details = Object.fromEntries(form);
      const { claims, link } = await seal(details, iss, kid, doc);
      lastSeal = { details, iss, kid, doc };
      await showSeal(claims, link);
      $("[data-stamp-status]").textContent = "";
      const result = $("[data-sign-result]");
      result.hidden = false;
      step("qr");
      result.scrollIntoView({ behavior: calm.matches ? "auto" : "smooth", block: "start" });
      setTimeout(() => confetti(result.querySelector(".sealed-mark svg")), 260);  // once the page has scrolled there
    } catch (e) {
      say(e.message || "That didn't work. Try again.");
    }
  });

  // Put the QR code onto the letter's PDF (the server does it in memory and keeps nothing).
  $("[data-stamp-file]").addEventListener("change", async (event) => {
    const file = event.target.files[0];
    const status = $("[data-stamp-status]");
    event.target.value = "";
    if (!file || !lastLink || !lastSeal) return;
    status.textContent = "Putting the QR code on the letter…";
    try {
      // Seal again with this PDF's fingerprint, so the code proves the whole file, not only the details.
      const bytes = await file.arrayBuffer();
      const fingerprint = { pdf_sha256: b64url(await subtle.digest("SHA-256", bytes)), pdf_bytes: bytes.byteLength };
      const { claims, link } = await seal(lastSeal.details, lastSeal.iss, lastSeal.kid, lastSeal.doc, fingerprint);
      const body = new FormData();
      body.append("file", file);
      body.append("link", link);
      const response = await fetch("/api/v1/stamp", { method: "POST", body });
      if (!response.ok) {
        const answer = await response.json().catch(() => ({}));
        throw new Error(answer.error || "That PDF couldn't be stamped.");
      }
      save(await response.blob(), `${file.name.replace(/\.pdf$/i, "")}-sealed.pdf`);
      await showSeal(claims, link);
      status.textContent = "Done: the sealed letter was downloaded. Its code also seals the PDF file itself, so a " +
        "student who checks this PDF sees that every word is what you sent. Send it as it is; printing or saving " +
        "it again makes a different file. The link and QR code above are now the ones on this PDF.";
    } catch (e) {
      status.textContent = e.message;
    }
  });

  // Many letters at once: a CSV in, a ZIP of QR codes and a list of links out. Nothing leaves the browser but the
  // finished public codes, to draw their QR images.
  const parseCsv = (text) => {
    const rows = [];
    let row = [], cell = "", quoted = false;
    for (let i = 0; i < text.length; i += 1) {
      const ch = text[i];
      if (quoted) {
        if (ch === '"' && text[i + 1] === '"') { cell += '"'; i += 1; } else if (ch === '"') quoted = false; else cell += ch;
      } else if (ch === '"') quoted = true;
      else if (ch === ",") { row.push(cell); cell = ""; }
      else if (ch === "\n" || ch === "\r") {
        if (ch === "\r" && text[i + 1] === "\n") i += 1;
        row.push(cell); rows.push(row); row = []; cell = "";
      } else cell += ch;
    }
    if (cell || row.length) { row.push(cell); rows.push(row); }
    return rows.filter((r) => r.some((c) => c.trim()));
  };
  const CRC = (() => {
    const table = new Uint32Array(256);
    for (let n = 0; n < 256; n += 1) {
      let c = n;
      for (let k = 0; k < 8; k += 1) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
      table[n] = c >>> 0;
    }
    return table;
  })();
  const crc32 = (bytes) => {
    let c = 0xffffffff;
    for (const b of bytes) c = CRC[(c ^ b) & 0xff] ^ (c >>> 8);
    return (c ^ 0xffffffff) >>> 0;
  };
  const zip = (files) => { // stored (not compressed): PNGs are compressed already
    const parts = [], central = [];
    let offset = 0;
    for (const f of files) {
      const name = utf8(f.name), crc = crc32(f.data), size = f.data.length;
      const head = new DataView(new ArrayBuffer(30));
      head.setUint32(0, 0x04034b50, true); head.setUint16(4, 20, true); head.setUint16(6, 0x0800, true);
      head.setUint16(12, 0x21, true); head.setUint32(14, crc, true); head.setUint32(18, size, true);
      head.setUint32(22, size, true); head.setUint16(26, name.length, true);
      parts.push(new Uint8Array(head.buffer), name, f.data);
      const entry = new DataView(new ArrayBuffer(46));
      entry.setUint32(0, 0x02014b50, true); entry.setUint16(4, 20, true); entry.setUint16(6, 20, true);
      entry.setUint16(8, 0x0800, true); entry.setUint16(14, 0x21, true); entry.setUint32(16, crc, true);
      entry.setUint32(20, size, true); entry.setUint32(24, size, true); entry.setUint16(28, name.length, true);
      entry.setUint32(42, offset, true);
      central.push(new Uint8Array(entry.buffer), name);
      offset += 30 + name.length + size;
    }
    const length = central.reduce((n, p) => n + p.length, 0);
    const end = new DataView(new ArrayBuffer(22));
    end.setUint32(0, 0x06054b50, true); end.setUint16(8, files.length, true); end.setUint16(10, files.length, true);
    end.setUint32(12, length, true); end.setUint32(16, offset, true);
    return new Blob([...parts, ...central, new Uint8Array(end.buffer)], { type: "application/zip" });
  };
  const csvCell = (value) => /^[=+\-@\t\r]/.test(value) ? `'${value}` : value; // never a formula in a spreadsheet
  const csvLine = (cells) => cells.map((c) => `"${csvCell(String(c)).replace(/"/g, '""')}"`).join(",");

  $("[data-batch-file]").addEventListener("change", async (event) => {
    const file = event.target.files[0];
    const status = $("[data-batch-status]");
    event.target.value = "";
    if (!file) return;
    if (!key) { status.textContent = "Make a key or open your key file first (step 1)."; return; }
    try {
      const { iss, kid, doc } = settings();
      const rows = parseCsv((await file.text()).replace(/^﻿/, ""));
      const head = (rows.shift() || []).map((h) => h.trim().toLowerCase());
      const at = (name) => head.indexOf(name);
      if (at("name") < 0) throw new Error("The first row must name the columns: name, role, start, pay (and, if you like, open_until).");
      if (!rows.length) throw new Error("There are no candidates in that file.");
      if (rows.length > 200) throw new Error("Seal at most 200 letters at a time.");
      const sealed = [], list = [["name", "role", "start", "pay", "letter_id", "link"]];
      for (const [i, row] of rows.entries()) {
        status.textContent = `Sealing ${i + 1} of ${rows.length}…`;
        const details = Object.fromEntries(["name", "role", "start", "pay", "open_until"].map((c) => [c, at(c) >= 0 ? (row[at(c)] || "").trim() : ""]));
        if (!details.name) throw new Error(`Row ${i + 2} has no name.`);
        for (const c of ["start", "open_until"]) if (details[c] && !/^\d{4}-\d{2}-\d{2}$/.test(details[c])) throw new Error(`Row ${i + 2}: write the date as YYYY-MM-DD, such as 2027-01-11.`);
        const { claims, link } = await seal(details, iss, kid, doc);
        sealed.push({ details, link });
        list.push([details.name, details.role, details.start, details.pay, claims.jti, link]);
      }
      const files = [];
      for (const [i, s] of sealed.entries()) {
        status.textContent = `Drawing QR code ${i + 1} of ${sealed.length}…`;
        files.push({
          name: `${String(i + 1).padStart(3, "0")}-${slug(s.details.name)}.png`,
          data: new Uint8Array(await (await qrBlob(s.link)).arrayBuffer()),
        });
      }
      files.push({ name: "links.csv", data: utf8("﻿" + list.map(csvLine).join("\r\n") + "\r\n") });
      save(zip(files), "offerseal-letters.zip");
      status.textContent = `Sealed ${rows.length} letters. The ZIP has a QR code for each and links.csv with every link.`;
      confetti(status);
    } catch (e) {
      status.textContent = e.message || "That file couldn't be read as a CSV.";
    }
  });

  // Seal letters: one example to fill in, so anyone can try sealing without real details. Empty fields only.
  document.querySelector("[data-sign-example]")?.addEventListener("click", () => {
    const form = document.querySelector("[data-sign-form]");
    const start = new Date(Date.now() + 30 * 86400000).toISOString().slice(0, 10);
    const values = { iss: "example.com", kid: "2026-12", name: "Ananya Rao", role: "Software Engineering Intern", start, pay: "INR 25,000 per month" };
    for (const [name, value] of Object.entries(values)) {
      const field = form.querySelector(`[name=${name}]`);
      if (field && !field.value) {
        field.value = value;
        field.dispatchEvent(new Event("input", { bubbles: true }));
      }
    }
    form.querySelector("[name=name]").focus();
  });
})();
