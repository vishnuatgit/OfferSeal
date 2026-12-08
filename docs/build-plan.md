# HireProof: build plan, from zero to production

Companion to [scope.md](scope.md), which says what HireProof does and why. This file says how to build it, in order, and what "done" means at each step. Estimates are focused hours for one person.

## Phase 0. Foundations (3 h)

- **Repository:**
  - `pyproject.toml` with a `src/hireproof` layout, Python 3.11 and 3.12, pinned dependencies;
  - Ruff for lint and format, pytest with coverage.
- **CI (GitHub Actions):**
  - lint, tests on 3.11 and 3.12, and `pip-audit` on every pull request and on `main`;
  - Dependabot for pip, Actions and Docker.
- **Ways of working:** short-lived branches, pull requests to `main`, a changelog from the first release.
- **Repository settings:** the "protect main" ruleset and CodeQL. GitHub's free plan only offers these on public repositories, so they come in Phase 8, when the repository goes public.

**Done when:** an empty package installs, CI is green, and Dependabot is on.

## Phase 1. The result model and the engine (4 h)

- **`Document`:** the extracted text, the sender, the links, the email headers, the PDF metadata and the source type.
- **`CheckResult`:**
  - `id`, `title`;
  - `status`: warning, passed, not applicable or unverified;
  - `severity`: serious, caution or info;
  - `evidence`: the quoted text;
  - `why`: one sentence;
  - `next_step`.
- **`Report`:**
  - the overall result (serious, some warnings, or none found, with the "does not prove it is real" line);
  - the results;
  - the next steps;
  - the timings;
  - the version.
- **The engine:** a registry of checks; each check is a pure function `Document -> CheckResult`, so every check can be tested alone.

**Done when:** the engine runs an empty registry and produces a valid report, and the model has tests.

## Phase 2. Offline checks (12 h)

Build in this order, most valuable first. Each check gets unit tests for:
- a clear hit;
- a near miss that must not fire (for example, "no fee is charged");
- an empty input;
- Hindi or Hinglish phrasing where it is common.

1. `fee_request`, `payment_details`, `sensitive_request`
2. `free_mail_sender`, `brand_impersonation`, `lookalike_domain` (needs the reviewed list of official employer domains in `data/`, about 150 companies at first, each with its source)
3. `company_ids`: own CIN parser (21 characters: listed or unlisted, 5-digit industry code, state, year, company type, registration number); GSTIN and PAN through python-stdnum; consistency between them
4. `pressure_language`, `chat_only_process`, `government_claim`
5. `risky_links`, `missing_identity`, `pdf_metadata`, `email_auth`

**Done when:**
- every check has at least 4 tests;
- no check fires on a set of 10 synthetic genuine offers;
- every warning quotes its evidence.

## Phase 3. Getting text out of anything (6 h)

- **Paste:** normalise Unicode (the look-alike-character lesson from ArchLens) and strip invisible characters (the SupplyTrace lesson).
- **PDF:** pypdf text and metadata. A PDF with no text layer goes to OCR.
- **Image:** Tesseract through pytesseract, after a light clean-up (greyscale, upscale small screenshots). The text that was read is shown back to the user. If Tesseract is missing, the report says "could not read the image" and nothing crashes.
- **Email:** `.eml` or pasted raw headers through the standard library `email` module: sender, reply-to, `Authentication-Results`, links and attachments (attached PDFs are read too).
- **Limits:**
  - 5 MB per upload;
  - 30 PDF pages;
  - an image size cap;
  - reading time-boxed, so one file cannot stall the server.

**Done when:** each input type has fixture tests, including malformed and oversized files, and none can crash the app.

## Phase 4. Online checks (5 h)

- **`domain_age`:** RDAP through the IANA bootstrap file, then the TLD's RDAP server. Where a TLD has no RDAP service, the result is `unverified` with the reason.
- **`website`:** HTTPS homepage loads within 5 s; looks for careers, jobs or contact links. No crawling beyond two pages.
- **Shared:** one httpx client, short timeouts, a small in-memory cache and a per-host rate limit. Online checks never block the report; a failure becomes `unverified`.
- **Switches:** off by default in the CLI (`--online` to enable, for privacy) and on in the web app.

**Done when:** the network is mocked in tests (no real calls in CI), and timeouts and errors produce `unverified`.

## Phase 5. Interfaces (8 h)

- **Library:** `hireproof.check_text(...)` and `hireproof.check_file(...)`.
- **CLI:**
  - `hireproof check FILE|-` with `--online`, `--json` and an exit code for scripts;
  - readable plain-text output.
- **Web app (FastAPI and Jinja):**
  - a home page with paste and upload;
  - a report page (overall result first, then warnings with quotes, then what passed, what could not be verified, and the next steps);
  - an About page (method, limits, privacy);
  - `POST /api/v1/check` (JSON);
  - `GET /health`.
- **Security from the start:**
  - strict CSP with no inline script;
  - HSTS and nosniff;
  - upload limits;
  - a per-client rate limit, proxy-aware as in ArchLens;
  - no document text in logs, with a test that proves it;
  - HTML escaping of every quote.
- **Accessibility:** keyboard use, labels, contrast; an axe-core scan before launch.

**Done when:**
- API and page tests pass;
- a log-capture test shows no document text;
- the page works at phone width.

## Phase 6. Measuring it (6 h, then ongoing)

- **Seed set:** 40 synthetic samples, 20 scam-pattern and 20 genuine-pattern, written from public reporting. Every file is marked `synthetic`, and each scam sample cites the report its pattern came from.
- **Harness:** `python -m eval.run` prints recall on scams, false alarms on genuine samples, precision, the share of "could not verify" results, and p95 time.
- **CI gate:** the build fails if seed-set recall or false alarms get worse than the last recorded result.
- **Real samples (starts now, needs the author):**
  - a one-paragraph consent note;
  - a redaction checklist (names, phone numbers, emails, addresses, salary, signatures);
  - storage outside the public repository.

**Done when:** the harness runs in CI and the numbers are in the README, labelled as synthetic.

## Phase 7. Packaging and deployment (5 h)

- **Docker:**
  - `python:3.11-slim` pinned by digest;
  - `tesseract-ocr` with English;
  - a non-root user, a health check and one Uvicorn worker.
- **Render:**
  - `render.yaml`: a free web service in Singapore with `healthCheckPath: /health`;
  - Render needs access to the private repository, which the author grants once in Render's GitHub settings.
- **Deploy:**
  - a CI `deploy` job calls the Render deploy hook (the `RENDER_DEPLOY_HOOK_URL` secret) after every green build on `main`, the same pattern as the other three projects;
  - a smoke test then checks that the live `/health` answers and that a sample check returns the expected result.
- **PyPI:** a release workflow with Trusted Publishing and signed provenance, used when the repository goes public.

**Done when:**
- the image builds and passes its smoke test in CI;
- the live URL serves a report;
- a deploy happens on a green push to `main`.

## Phase 8. Hardening and documents (5 h)

- **Security review:**
  - upload abuse (zip bombs, huge images, PDF tricks);
  - escaping;
  - rate-limit bypass;
  - server-side request forgery (SSRF) through the website check: only public hosts, no redirects to private IP ranges;
  - log safety.
- **Documents:**
  - README (what, why, demo, install, method, limits, privacy, the "never a verdict" rule);
  - `SECURITY.md`;
  - `docs/sdlc.md`;
  - `CHANGELOG.md`;
  - the check catalogue generated from the code.
- **When public:** enable CodeQL, the "protect main" ruleset, secret scanning and private vulnerability reporting.

**Done when:** every review item is fixed or recorded as accepted, with its reason.

## Phase 9. Beta and launch (spread over 2 weeks)

- **Private beta:** 10 classmates run real offers through it, and every confusing result becomes an issue.
- **Go public:**
  - repository public under MIT;
  - `hireproof` released on PyPI;
  - portfolio card and case study;
  - one résumé line, with numbers only from the benchmark;
  - LinkedIn post.
- **After launch:** count checks run (no content stored) and turn every reported miss into a test.

**Done when:** the repository is public, the live demo works, there is a PyPI release, and at least 10 people other than the author have used it.

## Order of work and dates

| Dates | Phases |
|---|---|
| 9 to 12 Dec | 0, 1, and the first half of 2 |
| 13 to 21 Dec | Hackathon first; finish 2 in small sessions |
| 22 to 31 Dec | 3, 4, 5, 7 (deployed privately) |
| 1 to 10 Jan | 6, 8, then 9 (beta, then public launch) |

About 60 focused hours in total.

## What only the author can do

- Collect genuine offer letters (with consent) and scam examples. Start now.
- Grant Render access to the private repository and add the deploy-hook secret (the same steps as before).
- Add the PyPI pending publisher before the first release.
- Choose the launch date and approve making the repository public.
