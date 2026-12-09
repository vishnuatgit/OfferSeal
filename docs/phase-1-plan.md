# HireProof: phase one plan (the prototype)

Phase one builds a working prototype of HireProof as a personal project. It shows the new idea from start to finish:
- a company signs an offer letter;
- a student scans the QR code on it and sees who signed it and whether it was changed.

It also includes the seven most common scam checks.

**Status, 9 Dec 2026:** steps 0, 1, 2, 3, 6 and 7 are done, and step 8 is done except the Render setup, which needs the author (see the README). All of it is in one pull request. The [BRD](brd.md) section 11 tracks acceptance.

Phase two is the rest of v0.1, then the beta and the public launch; it follows the steps in [build-plan.md](build-plan.md). What HireProof is and why is in [scope.md](scope.md).

## Goal

When phase one is done, there is:
1. **A live link** on the Render free tier, where anyone can:
   - paste an offer and see its warning signs, each with the text that triggered it;
   - scan the QR code on a demo letter with a phone and see "Signed by …, unchanged since";
   - see that a demo letter edited after signing is flagged;
   - check whether a recruiter's number, email address or agency is one the company lists.
2. **A CLI** that makes a key, writes `hiring.json`, signs a letter and verifies one.
3. **Tests and CI** on every pull request.

The repository stays private. Nothing claims real-world accuracy, because every sample is synthetic.

## What is in phase one, and what waits

| In phase one | Waits for phase two |
|---|---|
| Pasted text, plus text PDFs if time allows | Screenshots (OCR), `.eml` files, QR codes read from photos |
| The proof: spec draft 0.1, signing, verifying, the company-file fetch, QR codes as PNG and SVG, a demo issuer | Signing in the browser and CSV batch signing (both v0.2) |
| 10 checks: `signature`, `claims_match`, `official_channels`, `fee_request`, `payment_details`, `sensitive_request`, `free_mail_sender`, `pressure_language`, `chat_only_process`, `risky_links` | The other 9 v0.1 checks: brand and look-alike (they need the cited list of official domains), company IDs, domain age, website, government claim, missing identity, PDF metadata, email authentication |
| 20 synthetic seed samples, about 12 signed-letter fixtures, a harness that prints the results | All 40 samples, about 30 fixtures, and the CI gate on the benchmark |
| A web page, a JSON API, a CLI | The page for companies that builds `hiring.json` from a form |
| Security headers, a rate limit, an upload limit, the safe fetch, no document text in logs | The full security review |
| Docker and Render, with a deploy after every green build on `main` | Tesseract in the image, PyPI, going public |

## Steps

Each step is one pull request. The step numbers match [build-plan.md](build-plan.md), and phase one takes all or part of steps 0, 1, 2, 3, 6, 7 and 8. Hours are for one person writing the code by hand.

### Step 0. Setup and seed set (4 h): done

- **Project:** `pyproject.toml` with a `src/hireproof` layout, Python 3.11 and 3.12, pinned dependencies; Ruff; pytest with coverage.
- **CI:** lint, tests on 3.11 and 3.12, and `pip-audit`; Dependabot.
- **Seed set:** 20 synthetic samples in `eval/seed/`, chosen from the patterns in [data-plan.md](data-plan.md) section 6:
  - 10 scam patterns, each citing the public report it follows;
  - 10 genuine patterns, including 2 hard cases ("no fee is charged", a genuine startup using Gmail);
  - every file marked `synthetic`.

**Done when:** the empty package installs, CI is green, and the 20 samples load.

### Step 1. Result model and engine (4 h): done

- **Models:** `Document`, `CheckResult` and `Report` in pydantic. `Report` carries both the proof line and the warning line.
- **Engine:** a registry of checks, each a pure function of the document.

**Done when:** an empty registry produces a valid report, and the model has tests.

### Step 2, core. The proof (13 h): done

- **The spec (2 h):** `docs/hiring-json.md`, draft 0.1, with a JSON Schema and an example file.
- **Signing and verifying (4 h):** a JWS module on `cryptography` that accepts EdDSA only.
  - It passes the RFC 8037 Ed25519 test vector.
  - It refuses any other `alg`, any key carried in the header, and oversized or malformed codes.
- **The company file (3 h):** the `hiring.json` model and the safe fetch:
  - HTTPS only;
  - public addresses only;
  - redirects only within the same registrable domain;
  - a size cap, a timeout and a cache.
- **The CLI (2 h):**
  - `hireproof keys new` and `hireproof init`;
  - `hireproof sign`, which outputs the code plus a PNG and an SVG (segno);
  - `hireproof verify`, with `--key-file` for offline use.
- **The checks (2 h):** `signature`, `claims_match` and `official_channels`, with about 12 fixtures:
  - a valid letter;
  - a valid letter signed with a retired key;
  - signed details edited after signing;
  - a key the company file does not list;
  - a real code copied onto a letter with another name;
  - a revoked key;
  - no company file;
  - a redirect to another domain;
  - `alg: none`;
  - a `jku` header;
  - an `iss` that is an IP address;
  - a WhatsApp number the company does not list.

**Done when:**
- every fixture gives its expected result;
- a letter signed by the CLI verifies against a local test server;
- a test shows that no request goes to a private or loopback address.

### Step 3, part. Seven warning checks (6 h): done

- **The checks:** `fee_request`, `payment_details`, `sensitive_request`, `free_mail_sender`, `pressure_language`, `chat_only_process`, `risky_links`.
- **Tests for each check:**
  - a clear hit;
  - a near miss that must not fire (for example, "no fee is charged");
  - an empty input;
  - a Hinglish phrasing.

**Done when:**
- each check has at least 4 tests;
- no check fires on the 10 genuine seed samples;
- every warning quotes its evidence.

### Step 6, first cut. The web app (7 h): done

- **Pages:**
  - the home page: paste, plus PDF upload if time allows;
  - the report page;
  - `/v`, the verify page, which reads the code from the URL fragment;
  - the recruiter check;
  - an About page.
- **The demo issuer:**
  - `/.well-known/hiring.json` for "HireProof Demo Labs (fictional)";
  - one valid demo letter and one edited after signing.
- **API:** `POST /api/v1/check`, `POST /api/v1/verify` and `GET /health`.
- **Security:**
  - strict CSP with no inline script, HSTS and nosniff;
  - a rate limit and a 5 MB upload limit;
  - escaping of every quote;
  - a log-capture test proving no document text or signed details reach the logs.

**Done when:** the page and API tests pass, and the pages work at phone width.

### Step 7, part. The harness (1 h): done

- **The command:** `python -m eval.run` prints:
  - the fixture results;
  - recall on the seed scams;
  - false alarms on the seed genuine offers.
- **Labelling:** all the numbers are labelled synthetic.
- **No gate yet:** CI does not block on these numbers.

**Done when:** the numbers print, and they are in the README, labelled synthetic.

### Step 8, first cut. Deploy (3 h): done, waiting on the Render setup

- **Docker:** `python:3.11-slim` pinned by digest, a non-root user, a health check; no Tesseract yet.
- **Render:** `render.yaml` for a free web service in Singapore.
- **Deploy:** a CI job calls the `RENDER_DEPLOY_HOOK_URL` secret after a green build on `main`, then runs a smoke test.

**Done when:** a push to `main` deploys, and a phone scan of the demo letter's QR code shows the signed result on the live link.

## Time

About 38 hours by hand. With Claude Code writing the code, that is about two full days of sessions. The author's time is mostly reviews, plus about 15 minutes of Render setup at step 8.

## What the author does

- **Start:** say when to start.
- **Reviews:** review and merge each pull request, seven in all.
- **At step 8:**
  - give Render access to the private repository;
  - create the service from `render.yaml`;
  - add the `RENDER_DEPLOY_HOOK_URL` secret.
- **Optional, any time:** start asking for real samples ([data-plan.md](data-plan.md) section 3). Phase two needs them.

## After phase one

- **Showing it to others:** the prototype is enough to show people. It could be proposed to the university placement cell as a one-month pilot; that is the author's call.
- **Phase two:** the rest of v0.1 in [build-plan.md](build-plan.md), then the beta and the public launch.
