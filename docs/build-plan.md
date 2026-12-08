# HireProof: build plan, from zero to production

Companion to [scope.md](scope.md), which says what HireProof does and why. This file says how to build it, in order, and what "done" means at each step.

Estimates are focused hours for one person writing the code by hand, about 75 in total. When Claude Code writes most of the code, the calendar is set by something else: the author's reviews, and the steps only the author can do.

## Sprint to 10 Dec: what can be done in three days

**Goal:** by the end of 10 Dec, a private, deployed first version that shows the new part (signed letters and official channels) working end to end, plus the most common scam checks. It is not the whole of v0.1; the rest follows the phases below.

| Day | Claude Code builds | The author does |
|---|---|---|
| Mon 8 Dec (evening) | These documents, the synthetic seed set, Phase 0 | Review and merge the documents pull request |
| Tue 9 Dec | Phase 1, and the core of Phase 2: the spec draft, signing and verifying, the company-file fetch, the CLI, the signed-letter fixtures | Send the consent message for real samples; ask 2 or 3 possible pilot issuers |
| Wed 10 Dec | Seven warning checks on pasted text and text PDFs; the web app (check, verify, recruiter check, company page, demo issuer); Docker; the Render deploy | Give Render access to the private repository, create the service, add the deploy-hook secret |

**In the 10 Dec version:**
- **The proof:**
  - `hiring.json` draft 0.1;
  - `hireproof keys new`, `init`, `sign` and `verify`;
  - QR codes as PNG and SVG;
  - the verify page that a QR code opens;
  - the recruiter-channel check;
  - the demo issuer.
- **10 of the 19 v0.1 checks:**
  - proof: `signature`, `claims_match`, `official_channels`;
  - warning signs: `fee_request`, `payment_details`, `sensitive_request`, `free_mail_sender`, `pressure_language`, `chat_only_process`, `risky_links`.
- **Inputs:** pasted text and text PDFs.
- **Measuring:** the seed set, the harness and the CI gate.
- **Interfaces:** the web page, the JSON API and the CLI.
- **Safety and deployment:**
  - security headers, a rate limit and an upload limit;
  - the safe fetcher (HTTPS only, public addresses only);
  - Docker on Render.

**Not by 10 Dec, and why:**
- **Real samples and pilot companies:** they need other people's consent and time. Start asking now.
- **Screenshots (OCR), email files and QR codes read from photos:** after the hackathon. The main path doesn't need them: a phone camera reads the QR code and opens the verify page.
- **The domain age, website, company ID, brand and look-alike checks:** the brand list needs a cited source for every official domain, which is careful hand work.
- **The security review, the beta, going public and PyPI:** these need the rest to exist first, and the author's approval.

**If it slips:** the deploy moves to 11 or 12 Dec. From 13 Dec the hackathon comes first.

## Phase 0. Foundations and the seed set (6 h)

- **Seed set:** the 40 synthetic samples in `eval/seed/` ([data-plan.md](data-plan.md) section 6), written first, because Phases 2 and 3 are only done when no check fires on the synthetic genuine offers.
- **Repository:**
  - `pyproject.toml` with a `src/hireproof` layout, Python 3.11 and 3.12, pinned dependencies;
  - Ruff for lint and format, pytest with coverage.
- **CI (GitHub Actions):**
  - lint, tests on 3.11 and 3.12, and `pip-audit` on every pull request and on `main`;
  - Dependabot for pip, Actions and Docker.
- **Ways of working:** short-lived branches, pull requests to `main`, a changelog from the first release.
- **Repository settings:** the "protect main" ruleset and CodeQL. GitHub's free plan only offers these on public repositories, so they come in Phase 9, when the repository goes public.

**Done when:** an empty package installs, CI is green, Dependabot is on, and the seed set has 40 samples, each marked `synthetic`.

## Phase 1. The result model and the engine (4 h)

- **`Document`:** the extracted text, the sender, the links, the email headers, the PDF metadata, any signed code found, and the source type.
- **`CheckResult`:**
  - `id`, `title`;
  - `status`: warning, passed, not applicable or unverified;
  - `severity`: serious, caution or info;
  - `evidence`: the quoted text;
  - `why`: one sentence;
  - `next_step`.
- **`Report`:**
  - the proof line (signed, not signed, signature does not match, could not verify);
  - the warning line (serious, some warnings, or none found, with the "does not prove it is real" line);
  - the results;
  - the next steps;
  - the timings;
  - the version.
- **The engine:** a registry of checks; each check is a pure function `Document -> CheckResult`, so every check can be tested alone.

**Done when:** the engine runs an empty registry and produces a valid report, and the model has tests.

## Phase 2. The proof (17 h)

1. **The spec (3 h):** `docs/hiring-json.md` draft 0.1:
   - the company file and its fields;
   - key status (active, retired, revoked);
   - the signed-letter header and details;
   - the QR content;
   - the verification steps and the security notes from [scope.md](scope.md) section 7.

   It comes with a JSON Schema and two example files.
2. **Signing and verifying (4 h):** a small JWS module on `cryptography` that accepts EdDSA only. Its tests:
   - pass the RFC 8037 Appendix A test vector;
   - refuse `none`, HS256, RS256 and any unknown `alg`;
   - refuse `jku`, `jwk`, `x5u` and `x5c` headers;
   - refuse oversized codes and bad base64url.
3. **The company file (3 h):** a pydantic model, and the fetch through the safe client in `online.py`:
   - HTTPS only;
   - public IP addresses only, checked after DNS resolution;
   - redirects only within the same registrable domain, at most 3;
   - a 64 KB cap, a 5-second timeout and a 10-minute cache.

   Phases 5 and 6 reuse this client.
4. **The CLI and QR codes (4 h):**
   - **`hireproof keys new`:** writes the private key with owner-only permissions where the OS allows, and prints the public JWK.
   - **`hireproof init`:** asks a few questions and writes `hiring.json`.
   - **`hireproof sign`:** outputs the signed code, a PNG and an SVG (segno).
   - **`hireproof verify CODE|FILE`:** uses `--key-file` for fully offline checks.
   - **Reading QR codes** from images and from images inside PDFs (zxing-cpp).
5. **The checks (3 h):** `signature`, `claims_match` and `official_channels`, with the fixtures from [data-plan.md](data-plan.md) section 7.

**Done when:**
- every signed-letter fixture gives its expected result (100%), in CI;
- a letter signed by the CLI verifies in the CLI against a local test server;
- a test shows no request is ever made to a private or loopback address;
- the printed QR code scans from a phone at the size we recommend.

## Phase 3. Offline warning checks (12 h)

Build in this order, most valuable first. Each check gets unit tests for:
- a clear hit;
- a near miss that must not fire (for example, "no fee is charged");
- an empty input;
- Hindi or Hinglish phrasing where it is common.

1. `fee_request`, `payment_details`, `sensitive_request`
2. `free_mail_sender`, `pressure_language`, `chat_only_process`, `risky_links`
3. `brand_impersonation`, `lookalike_domain` (needs the reviewed list of official employer domains in `data/`, about 150 companies at first, each with its source)
4. `company_ids`: own CIN parser (21 characters: listed or unlisted, 5-digit industry code, state, year, company type, registration number); GSTIN and PAN through python-stdnum; consistency between them
5. `government_claim`, `missing_identity`, `pdf_metadata`, `email_auth`

**Done when:**
- every check has at least 4 tests;
- no check fires on the synthetic genuine offers in the seed set;
- every warning quotes its evidence.

## Phase 4. Getting text out of anything (6 h)

- **Paste:** normalise Unicode (the look-alike-character lesson from ArchLens) and strip invisible characters (the SupplyTrace lesson).
- **PDF:** pypdf text and metadata. A PDF with no text layer goes to OCR.
- **Image:** Tesseract through pytesseract, after a light clean-up (greyscale, upscale small screenshots). The text that was read is shown back to the user. If Tesseract is missing, the report says "could not read the image" and nothing crashes.
- **Email:** `.eml` or pasted raw headers through the standard library `email` module: sender, reply-to, `Authentication-Results`, links and attachments (attached PDFs are read too).
- **Signed codes:** look for one in the text, in QR codes in images and PDFs, and in verify links.
- **Limits:**
  - 5 MB per upload;
  - 30 PDF pages;
  - an image size cap;
  - reading time-boxed, so one file cannot stall the server.

**Done when:** each input type has fixture tests, including malformed and oversized files, and none can crash the app.

## Phase 5. Online checks (4 h)

- **`domain_age`:** RDAP through the IANA bootstrap file, then the TLD's RDAP server. Where a TLD has no RDAP service, the result is `unverified` with the reason. Runs on the sender, website and signing domains.
- **`website`:** HTTPS homepage loads within 5 s; looks for careers, jobs or contact links. No crawling beyond two pages.
- **Shared:** the safe client from Phase 2, with a per-host rate limit. Online checks never block the report; a failure becomes `unverified`.
- **Switches:** off by default in the CLI (`--online` to enable, for privacy) and on in the web app. `hireproof verify` fetches the company file unless `--key-file` is given.

**Done when:** the network is mocked in tests (no real calls in CI), and timeouts and errors produce `unverified`.

## Phase 6. Interfaces (10 h)

- **Library:** `hireproof.check_text(...)`, `hireproof.check_file(...)` and `hireproof.verify(...)`.
- **CLI:**
  - `hireproof check FILE|-` with `--online`, `--json` and an exit code for scripts;
  - the proof commands from Phase 2;
  - readable plain-text output.
- **Web app (FastAPI and Jinja):**
  - a home page with paste and upload, and a field for a pasted code;
  - a report page: the proof line and the warning line first, then warnings with quotes, then what passed, what could not be verified, and the next steps;
  - `/v`, the verify page a QR code opens: it reads the code from the URL fragment with a static script and posts it; it shows the domain in large type, the signed name and "Is this your name?";
  - a "check a recruiter" form: a company domain plus a number, email address or agency;
  - a page for companies: what the file is, a form that builds `hiring.json`, and how to sign with the CLI;
  - the demo issuer: `/.well-known/hiring.json` for "HireProof Demo Labs (fictional)", with demo letters;
  - an About page (method, limits, privacy);
  - `POST /api/v1/check` and `POST /api/v1/verify` (JSON);
  - `GET /health`.
- **Security from the start:**
  - strict CSP with no inline script;
  - HSTS and nosniff;
  - upload limits;
  - a per-client rate limit, proxy-aware as in ArchLens;
  - no document text or signed details in logs, with a test that proves it;
  - HTML escaping of every quote.
- **Accessibility:** keyboard use, labels, contrast; an axe-core scan before launch.

**Done when:**
- API and page tests pass;
- a log-capture test shows no document text and no signed details;
- the page works at phone width, and a phone camera scan of a demo letter opens a correct result.

## Phase 7. Measuring it (3 h, then ongoing)

- **Harness:** `python -m eval.run` prints:
  - the proof-fixture results;
  - recall on scams;
  - false alarms on genuine samples;
  - precision;
  - the share of "could not verify" results;
  - p95 time.
- **CI gate:** the build fails if any proof fixture fails, or if seed-set recall or false alarms get worse than the last recorded result.
- **Real samples (starts now, needs the author):**
  - a one-paragraph consent note;
  - a redaction checklist (names, phone numbers, emails, addresses, salary, signatures);
  - storage outside the public repository.

**Done when:** the harness runs in CI and the numbers are in the README, labelled as synthetic.

## Phase 8. Packaging and deployment (5 h)

- **Docker:**
  - `python:3.11-slim` pinned by digest;
  - `tesseract-ocr` with English;
  - a non-root user, a health check and one Uvicorn worker.
- **Render:**
  - `render.yaml`: a free web service in Singapore with `healthCheckPath: /health`;
  - Render needs access to the private repository, which the author grants once in Render's GitHub settings.
- **Deploy:**
  - a CI `deploy` job calls the Render deploy hook (the `RENDER_DEPLOY_HOOK_URL` secret) after every green build on `main`, the same pattern as the other three projects;
  - a smoke test then checks that the live `/health` answers, that a sample check returns the expected result, and that a demo letter verifies.
- **PyPI:** a release workflow with Trusted Publishing and signed provenance, used when the repository goes public.

**Done when:**
- the image builds and passes its smoke test in CI;
- the live URL serves a report and verifies a demo letter;
- a deploy happens on a green push to `main`.

## Phase 9. Hardening and documents (6 h)

- **Security review:**
  - upload abuse (zip bombs, huge images, PDF tricks);
  - escaping;
  - rate-limit bypass;
  - server-side request forgery (SSRF) through the company-file fetch and the website check: only public hosts, no redirects to private IP ranges or other domains;
  - signature handling: algorithm confusion, key taken from the token, oversized input, revoked keys;
  - log safety.
- **Documents:**
  - README (what, why, demo, install, method, limits, privacy, the "never a verdict" rule);
  - the `hiring.json` spec, reviewed after the pilots;
  - a one-page guide for companies (make a key, publish the file, sign, revoke);
  - `SECURITY.md`;
  - `docs/sdlc.md`;
  - `CHANGELOG.md`;
  - the check catalogue generated from the code.
- **When public:** enable CodeQL, the "protect main" ruleset, secret scanning and private vulnerability reporting.

**Done when:** every review item is fixed or recorded as accepted, with its reason.

## Phase 10. Beta and launch (spread over 2 weeks)

- **Private beta:**
  - 10 classmates run real offers through it, and every confusing result becomes an issue;
  - the 2 or 3 pilot issuers publish `hiring.json` and sign a few letters; time how long it takes them and note which website hosts worked.
- **Go public:**
  - repository public under MIT;
  - `hireproof` released on PyPI;
  - portfolio card and case study;
  - one résumé line, with numbers only from the benchmark;
  - LinkedIn post.
- **After launch:** count checks run (no content stored), turn every reported miss into a test, and repeat the market check before claiming anything is new.

**Done when:**
- the repository is public, the live demo works and there is a PyPI release;
- at least 10 people other than the author have used it;
- at least one real domain publishes `hiring.json`.

## Order of work and dates

| Dates | Phases |
|---|---|
| 8 to 10 Dec | The sprint above: 0, 1, the core of 2, the first seven checks of 3, a first cut of 6 and 8 |
| 13 to 21 Dec | Hackathon first. Small sessions only: finish 2 (QR reading, print-size test) |
| 22 to 31 Dec | The rest of 3, then 4, 5 and 6; deployed privately |
| 1 to 10 Jan | 7, 9, then 10 (beta, then public launch) |

About 75 focused hours by hand (Draft 1 was 60; the proof adds about 17, and moving the seed set into Phase 0 saves a little in Phase 7).

**If behind, cut these to v0.2 first:** `pdf_metadata`, the `website` check, and the Hindi phrasing tests.

## What only the author can do

- **Collect samples:** genuine offer letters (with consent) and scam examples. Start now.
- **Find pilots:** 2 or 3 pilot issuers (scope.md section 14).
- **Set up deployment:** grant Render access to the private repository and add the deploy-hook secret (the same steps as before).
- **Before the first release:** add the PyPI pending publisher.
- **Approvals:** choose the launch date and approve making the repository public.
