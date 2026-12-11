// A real browser run of /sign, the one flow that is browser code: make a key, refuse a past end date, seal a
// letter with an end date, check its signature against the public key the page shows, then stamp a PDF and
// check the original bytes are kept. Sealing sends nothing (the QR is drawn in the page); only the stamp sends
// the PDF and the link to the server.
//
//   node scripts/browser_sign.mjs http://127.0.0.1:8000 [letter.pdf]
//
// Needs Node 22 or later (built-in WebSocket) and Chrome (CHROME_PATH, or google-chrome on Linux).
import { spawn } from "node:child_process";
import { createPublicKey, verify } from "node:crypto";
import { existsSync, mkdtempSync, readdirSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";

const base = (process.argv[2] || "http://127.0.0.1:8000").replace(/\/$/, "");
const pdfPath = resolve(process.argv[3] || "eval/proof/sealed-letter/letter.pdf");
const chrome =
  process.env.CHROME_PATH ||
  (process.platform === "win32" ? "C:/Program Files/Google/Chrome/Application/chrome.exe" : "google-chrome");
const downloads = mkdtempSync(join(tmpdir(), "offerseal-dl-"));
const port = 9300 + Math.floor(Math.random() * 500);
const args = ["--headless=new", `--remote-debugging-port=${port}`, "--no-first-run", "about:blank"];
args.unshift(`--user-data-dir=${mkdtempSync(join(tmpdir(), "offerseal-chrome-"))}`);
if (process.env.CI) args.unshift("--no-sandbox"); // GitHub's Linux runners restrict the sandbox's namespaces
const proc = spawn(chrome, args, { stdio: "ignore" });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let ws;
const done = (code, message) => {
  console.log(message);
  try { ws?.close(); } catch {}
  proc.kill();
  process.exit(code);
};
const fail = (message) => done(1, `FAIL ${message}`);
const pass = (message) => console.log(`PASS ${message}`);
if (typeof WebSocket === "undefined") fail("this Node has no built-in WebSocket; use Node 22 or later");

let target;
for (let i = 0; i < 75 && !target; i++) {
  try {
    target = (await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()).find((t) => t.type === "page");
  } catch {
    await sleep(200);
  }
}
if (!target) fail(`Chrome did not start (${chrome})`);
ws = new WebSocket(target.webSocketDebuggerUrl);
await new Promise((r) => ws.addEventListener("open", r, { once: true }));
let id = 0;
const pending = new Map();
ws.addEventListener("message", (e) => {
  const m = JSON.parse(e.data);
  if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); }
  if (m.method === "Network.requestWillBeSent" && m.params.request.url.startsWith(base)) sent.push(m.params.request);
});
const sent = [];  // requests the page made to OfferSeal
const send = (method, params = {}) =>
  new Promise((r) => { const n = ++id; pending.set(n, r); ws.send(JSON.stringify({ id: n, method, params })); });
const js = async (expression) =>
  (await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true })).result.result?.value;
const until = async (expression, what, seconds = 15) => {
  for (let i = 0; i < seconds * 5; i++) {
    const value = await js(expression);
    if (value) return value;
    await sleep(200);
  }
  fail(`timed out waiting for ${what}`);
};
const fill = (name, value) =>
  js(`(() => { const el = document.querySelector('[data-sign-form] [name=${name}]');
    el.value = ${JSON.stringify(value)}; el.dispatchEvent(new Event('input', { bubbles: true })); })()`);
const submit = () => js("document.querySelector('[data-sign-form] button[type=submit]').click()");
const b64url = (s) => Buffer.from(s, "base64url");

await send("Page.enable");
await send("Network.enable");
await send("Page.setDownloadBehavior", { behavior: "allow", downloadPath: downloads });
await send("Page.navigate", { url: `${base}/sign` });
await until("document.readyState === 'complete' && !!document.querySelector('[data-make-key]')", "the /sign page");

// 1. A key, made in the browser.
await js("document.querySelector('[data-make-key]').click()");
const x = await until("document.querySelector('[data-public-x]').textContent.trim()", "the public key");
if (!/^[A-Za-z0-9_-]{43}$/.test(x)) fail(`the public key is not 32 bytes of base64url: ${x}`);
pass("a key was made in the browser");

// 2. A past end date is refused.
for (const [k, v] of [["iss", "example.com"], ["kid", "2026-12"], ["name", "Asha Rao"], ["role", "Data Analyst Intern"],
  ["start", "2027-01-11"], ["pay", "INR 25,000 per month"], ["open_until", "2020-01-01"]]) await fill(k, v);
await submit();
const refused = await until("document.querySelector('[data-sign-error]').textContent", "the past-date error");
if (!refused.includes("has passed")) fail(`a past end date gave: ${refused}`);
pass("a past end date is refused");

// 3. Sealed with an end date: the code verifies against the page's public key.
await fill("open_until", "2099-12-31");
sent.length = 0;
await submit();
const link = await until("document.querySelector('[data-link]').textContent.trim()", "the verify link");
const code = link.split("#")[1] || "";
const [h, p, s] = code.split(".");
const header = JSON.parse(b64url(h).toString()), claims = JSON.parse(b64url(p).toString());
if (header.alg !== "EdDSA" || header.kid !== "2026-12") fail(`unexpected header ${JSON.stringify(header)}`);
const want = { iss: "example.com", name: "Asha Rao", role: "Data Analyst Intern", start: "2027-01-11" };
for (const [k, v] of Object.entries(want)) if (claims[k] !== v) fail(`claim ${k} is ${claims[k]}, not ${v}`);
if (claims.exp !== Date.parse("2099-12-31T23:59:59+05:30") / 1000) fail(`exp is ${claims.exp}`);
const key = createPublicKey({ key: { kty: "OKP", crv: "Ed25519", x }, format: "jwk" });
if (!verify(null, Buffer.from(`${h}.${p}`), key, b64url(s))) fail("the signature does not verify");
if (verify(null, Buffer.from(`${h}.${p}x`), key, b64url(s))) fail("a changed code still verifies");
pass("sealed: the signature verifies, a changed code doesn't, and the end date is 23:59:59 India time");
await until("(() => { const i = document.querySelector('[data-qr]'); return i.complete && i.naturalWidth > 100 && i.src.startsWith('data:image/png'); })()", "the QR image");
const posts = sent.filter((r) => r.method !== "GET");
if (posts.length) fail(`sealing sent ${posts.map((r) => r.method + " " + r.url).join(", ")}`);
pass("the QR code was drawn in the page: sealing sent nothing to the server");

// 4. The QR code stamped onto a PDF: the original bytes stay at the start of the file.
if (!existsSync(pdfPath)) fail(`no PDF at ${pdfPath}`);
const { root } = (await send("DOM.getDocument")).result;
const { nodeId } = (await send("DOM.querySelector", { nodeId: root.nodeId, selector: "[data-stamp-file]" })).result;
await send("DOM.setFileInputFiles", { nodeId, files: [pdfPath] });
const status = await until(
  "(t => /^Done|error|could|must|choose/i.test(t) && t)(document.querySelector('[data-stamp-status]').textContent)",
  "the stamp", 30);
if (!status.startsWith("Done")) fail(`stamping said: ${status}`);
let file = null;
for (let i = 0; i < 50 && !file; i++) {
  const got = readdirSync(downloads).filter((f) => f.endsWith(".pdf"));
  if (got.length) file = join(downloads, got[0]);
  else await sleep(200);
}
if (!file) fail("the stamped PDF was not downloaded");
const original = readFileSync(pdfPath), stamped = readFileSync(file);
if (stamped.length <= original.length || !stamped.subarray(0, original.length).equals(original)) {
  fail("the stamped PDF does not keep the original bytes at its start");
}
pass(`stamped: ${original.length} bytes kept, ${stamped.length - original.length} added`);
done(0, "browser /sign: all passed");
