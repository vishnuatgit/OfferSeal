# OfferSeal

**Proof that a job or internship offer is real, not another guess.** Companies seal offer letters with a QR code; students scan it to see who signed the letter and whether it was changed.

A FastAPI web app, REST API, CLI and Python library. A company publishes one small file, `/.well-known/hiring.json`, with its signing keys and official hiring channels, and seals each letter in the browser. Every offer, sealed or not, also gets 21 checks, and each warning quotes the words that triggered it. It never calls a company a fraud, and offers are never stored.

[![CI](https://github.com/vishnuatgit/OfferSeal/actions/workflows/ci.yml/badge.svg)](https://github.com/vishnuatgit/OfferSeal/actions/workflows/ci.yml)
[![CodeQL](https://github.com/vishnuatgit/OfferSeal/actions/workflows/codeql.yml/badge.svg)](https://github.com/vishnuatgit/OfferSeal/actions/workflows/codeql.yml)
![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12-blue)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](https://github.com/vishnuatgit/OfferSeal/blob/main/LICENSE)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/vishnuatgit/OfferSeal/badge)](https://scorecard.dev/viewer/?uri=github.com/vishnuatgit/OfferSeal)

**Live demo:** [offerseal.onrender.com](https://offerseal.onrender.com) (free hosting: the first visit can take about a minute to wake it up) · [How it works](#how-it-works) · [API reference](https://github.com/vishnuatgit/OfferSeal/blob/main/docs/api.md) · [For companies](https://github.com/vishnuatgit/OfferSeal/blob/main/docs/companies.md)

![An OfferSeal report for a synthetic scam offer: not signed, serious warning signs, the registration fee quoted from the message, and what to do next](https://raw.githubusercontent.com/vishnuatgit/OfferSeal/main/docs/screenshots/report.png)

<p>
  <img src="https://raw.githubusercontent.com/vishnuatgit/OfferSeal/main/docs/screenshots/home.png" alt="OfferSeal home page: paste an offer or upload a file, with an example to try" width="72%" />
  <img src="https://raw.githubusercontent.com/vishnuatgit/OfferSeal/main/docs/screenshots/verified-mobile.png" alt="A sealed demo letter checked on a phone: signed by demo.offerseal.test, no warning signs found" width="24%" />
</p>

A student or fresher holding an offer letter in India can't tell whether the company really sent it. Letterheads, logos and recruiter names are easy to copy. Big employers prove their offers with signatures or QR codes; small companies and startups, who hire most freshers, have no free way to do the same. The free checkers that exist only guess. OfferSeal works for both sides: companies get a free way to prove their offers, and students get the evidence, not a guess, when there is no proof.

Built first for Indian students, freshers and small companies. All screenshots use synthetic offers and fictional companies.

---

## What it does

Free for everyone, with no sign-up. Each page has one example to try.

**For students and freshers**

| Page | What you get |
|:--|:--|
| [Check an offer](https://offerseal.onrender.com/) | Paste an offer or upload it (PDF, Word, screenshot, photo or `.eml` email). See the warning signs, the exact words behind each one, and what to do next |
| [Verify a letter](https://offerseal.onrender.com/v) | Scan the QR code on a sealed letter: who signed it, and whether it was changed |
| [Check a recruiter](https://offerseal.onrender.com/recruiter) | Is the number, email or agency that contacted you one the company lists? |
| [Check your CV](https://offerseal.onrender.com/ats) | Your match with a job description, what a recruiter sees first, and what to add, remove or improve, with your own lines quoted |
| [Internships this month](https://offerseal.onrender.com/internships) | A hand-checked calendar of free internships, fellowships, scholarships and open-source programs for students in India, with when each one usually opens; pick your graduation year to see what fits |

**For companies**

| Page | What you get |
|:--|:--|
| [Make your company file](https://offerseal.onrender.com/companies) | A `hiring.json` for your website: your signing keys, official email domains, hiring numbers and agencies. [Check it](https://offerseal.onrender.com/companies/check) once it's published |
| [Seal offer letters](https://offerseal.onrender.com/sign) | A QR code for each letter, made in your browser: one at a time, or up to 200 from a CSV. The private key never leaves your computer |
| [Screen CVs](https://offerseal.onrender.com/screen) | CVs ranked against your job description, with the matching lines quoted and names hidden by default |

**For placement cells:** the [college page](https://offerseal.onrender.com/college) turns your spreadsheet of campus recruiters into a `placements.json` for the college's website, with a link and a poster to share. An offer that uses a campus recruiter's name but writes from another address is then flagged. No student data goes in the file.

## Features

- **Sealed offers:** Ed25519 signatures as a compact JWS inside a QR code. The verifier checks the signature, the key's status and dates, and whether the letter was changed. Keys can be rotated, retired or revoked, letters withdrawn, and offers given an end date.
- **21 checks on every offer:** 3 about the seal and 18 about the offer itself, such as fees and deposits, payment details, OTP requests, free-mail senders, big-employer names on other domains, pressure, chat-only hiring and risky links. A 22nd compares the offer with your college's recruiter list. Every warning quotes its words, and "could not verify" is a normal result.
- **English, Hinglish and Hindi:** in text, PDFs, Word files, emails, screenshots and phone photos (OCR), including QR codes in photos.
- **Company lookup:** finds the official website of the company an offer names, and says whether the offer's addresses match it.
- **What to do next:** a note to confirm the offer with the company, and a cybercrime complaint draft if you have already paid.
- **On your phone:** add OfferSeal to an Android phone and share an offer straight to it, share the result with family or friends (never the offer's own words), read the Hindi pages (beta), or connect the optional Telegram bot.
- **For a company's careers page:** a ready-made badge that invites candidates to check their letter. It loads nothing from OfferSeal and never claims a result.
- **Private:** offers are read in memory and never stored or logged, there is no access log, and [`/impact`](https://offerseal.onrender.com/impact) shows only counts.

## How it works

1. **The company publishes its keys.** It makes a key pair (`offerseal keys new`, or in the browser) and puts the public key in `/.well-known/hiring.json` on its own website, with its official email domains, hiring numbers and agencies.
2. **It seals a letter.** The offer's details are signed with Ed25519 as a compact JWS. The QR code holds a link with the code after `#`, so it never reaches a server log.
3. **A student scans it.** OfferSeal fetches the company's `hiring.json` over HTTPS (public addresses only), checks the signature, the key and the letter, and shows which domain signed it.
4. **The warning signs run anyway.** A signature proves who sent a letter, not that the employer is honest, so every report also shows the warning-sign checks with quoted evidence and what to do next.

## Tech stack

| Layer | Choice |
|:--|:--|
| Web app and API | Python 3.11+, FastAPI, Uvicorn, Jinja2, pydantic |
| Signatures | `cryptography` (Ed25519), compact JWS and JWK |
| Reading files | pypdf, Pillow, Tesseract OCR, zxing-cpp for QR codes in photos |
| QR codes | segno on the server; a small encoder in the page for browser sealing |
| Domains | tldextract with its bundled public suffix list, python-stdnum |
| Meaning match (CV check) | model2vec with `potion-base-8M` |
| AI rewrites (optional) | Groq free tier |
| Storage | none; optional Neon Postgres (pg8000) for counts only |
| Frontend | HTML, CSS and plain JavaScript; strict CSP with Trusted Types |
| Quality | pytest, pytest-cov, Ruff, mypy, pip-audit, CodeQL, OpenSSF Scorecard, GitHub Actions (Python 3.11 and 3.12) |
| Hosting | Render (Docker; Blueprint in `render.yaml`) |

## Install the command-line tool

From [PyPI](https://pypi.org/project/offerseal/), with Python 3.11 or later:

```bash
pip install offerseal        # or: pipx install offerseal
```

For the newest code, install from this repository: `pip install "git+https://github.com/vishnuatgit/OfferSeal"`.

```bash
offerseal keys new --out hiring-key.pem --kid 2026-12
offerseal init --domain example.com --name "Example Labs" --key hiring-key.pem --kid 2026-12 --out hiring.json
offerseal sign --key hiring-key.pem --kid 2026-12 --iss example.com \
  --name "Ananya Rao" --role "Software Engineering Intern" --start 2027-01-11 \
  --pay "INR 25,000 per month" --open-until 2027-01-31 --out-dir signed/   # --open-until is optional
offerseal keys rotate --hiring hiring.json --out new-key.pem   # new key; the old one is retired, its letters stay valid
offerseal verify @signed/link.txt --key-file hiring.json     # offline
offerseal check offer.pdf                                     # warning signs in a PDF, screenshot, Word, text or .eml file
```

`verify` and `check` exit with 0 (signed, no serious warnings), 1 (signature mismatch or serious warnings) or 2 (could not verify, or bad input).

Companies can also make `hiring.json` with the form on the `/companies` page. It takes only the public key and refuses a pasted private key.

## Use it from Python

```python
import offerseal

report = offerseal.check_text("Pay the registration fee of Rs 1,500 to confirm your seat.")
report.warnings.kind  # "serious", "caution" or "none"
report.checks[0].evidence  # the quoted words behind each signal

offerseal.check_file("offer.pdf")  # PDF, screenshot, photo, .docx, .txt or .eml
offerseal.verify("https://…/v#eyJ…", letter_text=open("letter.txt").read())
offerseal.screen_cvs(["cv1.pdf", "cv2.docx"], jd=open("jd.txt").read(), blind=True)  # a ranked shortlist
```

An OfferSeal QR code is checked against the company's `hiring.json` (one HTTPS request). `online=True` also looks up the domain's age, the company's website and the official website of the company the offer names (only the name is sent). Nothing is stored.

## Run locally

Python 3.11 or 3.12.

```bash
python -m venv .venv
.venv/Scripts/activate            # Windows; on macOS or Linux: source .venv/bin/activate
pip install --require-hashes -r requirements.txt   # locked with hashes
pip install -e ".[dev]"
uvicorn offerseal.web.app:app --reload
```

Open http://127.0.0.1:8000. Every section has one example to try (synthetic, all names made up), and the demo letter is at `/demo`; to scan one with a phone, run on your network (`--host 0.0.0.0`) and open the demo page using your computer's IP address.

### Run with Docker

```bash
docker build -t offerseal .
docker run --rm -p 8000:8000 offerseal
```

The image includes Tesseract (English and Hindi) and the meaning model, and runs as a non-root user.

### Configuration

Every setting is an environment variable, and none is needed to run locally. The main ones:

| Variable | What it does |
|:--|:--|
| `OFFERSEAL_SECRET` | Signs the "Was this right?" links; `render.yaml` makes one |
| `OFFERSEAL_DEMO_KEY` | A fixed demo key, so printed demo QR codes keep working after restarts |
| `OFFERSEAL_GROQ_KEY` | Turns on AI rewrites in the CV check |
| `OFFERSEAL_DATABASE_URL` | A Postgres URL that keeps the `/impact` counts across restarts |
| `OFFERSEAL_READ_SLOTS` | How many uploaded files are read (OCR) at once |
| `OFFERSEAL_TRUSTED_PROXIES` | How many proxies to trust for the client address |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET` | Turn on the Telegram bot |

Every setting is listed in [docs/architecture.md](https://github.com/vishnuatgit/OfferSeal/blob/main/docs/architecture.md).

## Evaluation

**Harness results, 12 Dec 2026. All samples are synthetic: these numbers show the checks are wired correctly, not how well they work on real offers.** The seed samples were written alongside the rules, so they are not a fair test. A real, consented set is the next step (see the [data plan](https://github.com/vishnuatgit/OfferSeal/blob/main/docs/data-plan.md)).

| Set | Result |
|---|---|
| Signed-letter fixtures (`eval/proof/`) | 28 of 28 give their expected result |
| Seed scams with at least one warning (`eval/seed/`) | 32 of 32 |
| Seed genuine offers with a false alarm | 0 of 28 (2 hard cases get an expected caution) |
| Of those: Hinglish and Hindi | scams 6 of 6 warned, genuine 0 of 4 flagged |
| Of those: screenshots, read by OCR | scams 3 of 3 warned, genuine 0 of 2 flagged |
| Of those: job posts | scams 3 of 3 warned, genuine 0 of 2 flagged |
| Time per sample, offline (p95) | under 10 ms for text, about 1 s for a screenshot |

CI fails if a fixture fails, if these results get worse than the recorded baseline (`eval/baseline.json`), or if they fall below fixed floors (at least 90% of scams warned about, at most 5% of genuine offers flagged). CI installs Tesseract for this step, so the screenshots are read there too. After a change that improves them, record the new baseline with `python -m eval.run --update-baseline`.

## Tests

1,230 tests at 96% coverage. CI runs them on Python 3.11 and 3.12 with Ruff, mypy, pip-audit, the accuracy gate and an end-to-end test of the Docker image.

```bash
pytest --cov=offerseal          # every unit test
ruff check src tests eval scripts
mypy                            # type check of src/
python -m eval.run --gate       # fixture results, recall, false alarms; fails if worse than eval/baseline.json
python scripts/smoke.py http://127.0.0.1:8000   # end-to-end test of a running copy
node scripts/browser_sign.mjs http://127.0.0.1:8000   # /sign in headless Chrome (Node 22+)
python -m eval.meaning_check --sweep   # the meaning thresholds on 50 labelled pairs (needs the model)
```

`scripts/smoke.py` uses only the standard library. It opens every page, checks the security headers, runs example offers, verifies both demo letters, uploads a photo of a QR code and an email file, and calls the API. CI runs it inside the Docker image and against the live site after each deploy.

## Deploy on Render

`render.yaml` describes a free Docker web service in Singapore. One-time setup by the owner:

1. In Render, **New > Blueprint**, pick this repository, and apply.
2. In the new service, **Settings > Deploy Hook**: copy the URL. Keep it secret: anyone with it can start a deploy.
3. In GitHub, **Settings > Environments > production**: add the environment secret `RENDER_DEPLOY_HOOK_URL` with that URL, and the environment variable `RENDER_SERVICE_URL` with the service's address (for example `https://offerseal.onrender.com`). Only `main` may use the `production` environment, so pull requests and other branches can never read the hook.

After that, every push to `main` that passes CI deploys. CI then waits until `/health` reports the new commit and runs `scripts/smoke.py` against the live site. Optional: set `OFFERSEAL_DEMO_KEY` in Render to a key from `offerseal keys new`, so printed demo QR codes keep working after restarts, and `OFFERSEAL_CONTACT` to a contact URL or email to also look companies up on Wikidata (its policy asks for one).

`render.yaml` also makes a random `OFFERSEAL_SECRET` once, so "Was this right?" keeps working after the free service sleeps. Running OfferSeal somewhere else, set it to any long random text.

Three more optional extras:
- **AI rewrites in the CV check:** make a free Groq API key and set it as `OFFERSEAL_GROQ_KEY` in Render. Students then see a box to ask for AI rewrites and a summary; without the key, the box doesn't appear and the server's own rewrites are still shown. To stay inside the free plan it uses `openai/gpt-oss-120b`, then `openai/gpt-oss-20b` when the first is rate-limited (change with `OFFERSEAL_GROQ_MODEL`, comma-separated), and at most 300 AI checks a day (`OFFERSEAL_AI_DAILY`). The meaning model needs nothing: the Docker image downloads it.
- **Impact counts that survive restarts:** make a free Neon Postgres database and set its connection string as `OFFERSEAL_DATABASE_URL` in Render. Only counts are saved (see `/impact`).
- **The Telegram bot:** make a bot with @BotFather, set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_WEBHOOK_SECRET` (16 or more letters and digits you choose) in Render, then on your computer set the same two in a terminal and run `python scripts/telegram_webhook.py https://<your-site>.onrender.com`.

## API overview

```bash
curl -s localhost:8000/api/v1/check  -H 'content-type: application/json' -d '{"text": "Pay Rs. 999 registration fee"}'
curl -s localhost:8000/api/v1/verify -H 'content-type: application/json' -d '{"code": "<code or link>", "letter_text": ""}'
curl -s localhost:8000/api/v1/screen -F jd='Must have: SQL, Python' -F cvs=@cv1.pdf -F cvs=@cv2.pdf
curl -s localhost:8000/health
```

Every field, answer and error is in [docs/api.md](https://github.com/vishnuatgit/OfferSeal/blob/main/docs/api.md).

`/api/v1/screen` takes `cvs` (files) and either `jd` or `must` and `nice` (one per line), with optional `min_cgpa` and `blind`, and returns the ranked shortlist. The check and verify endpoints return the same report: `proof` and `warnings` (the two summary lines), `signed` (the signed details), `checks` (each with `status`, `severity` and quoted `evidence`) and `next_steps`.

## Project structure

```
src/offerseal/
  engine.py           runs the checks and builds the report
  checks/             the warning-sign checks
  proof/              signatures: JWS, keys, hiring.json, verify, QR codes, PDF stamp
  extract.py          reads PDFs, Word files, images (OCR), email files and QR codes
  employer.py         which company an offer names, and its real website
  lookups.py          domain age, website and company lookups
  online.py           the safe HTTP client for every outbound request
  ats.py, screen.py   the CV check and the CV screener
  jobpost.py          the parts of a job post: duties, must-haves, nice-to-haves, company story
  coach.py, meaning.py, rewrite.py   CV suggestions, meaning match, optional AI rewrites
  followup.py         what to send next: confirm with the company, complaint draft
  api.py, cli.py      the Python library and the command line
  web/                the FastAPI app: routes/, templates/, static/, security headers, Telegram, counts
eval/                 synthetic samples, signed-letter fixtures and the accuracy gate
scripts/              smoke test, browser test, Telegram webhook, model download
tests/                unit tests
docs/                 specs, plans, the API reference and screenshots
```

## Limitations

- Every evaluation sample is synthetic and was written alongside the rules, so the numbers show the checks are wired correctly, not how well they work on real offers. A real, consented set is next.
- A signature proves who controls the signing domain, not that the employer is honest. A scammer can sign from a domain they own, which is why the domain and the warning signs are always shown.
- Proof needs companies to publish `hiring.json`. Until they do, most offers get the warning-sign checks only.
- The checks are rules plus a small meaning model, not a trained classifier: new scam wording can slip through, and "no warning signs" never means an offer is real.
- OCR depends on the photo or screenshot. The Hindi pages are a beta, and the quoted evidence is in the offer's own language.
- The rate limit and the new-key notice live in one process's memory: they reset on restart and are not shared between instances.
- On Render's free plan the service sleeps after 15 minutes without visitors, and the first visit after that takes about a minute.

## Documents

- [Business requirements (BRD)](https://github.com/vishnuatgit/OfferSeal/blob/main/docs/brd.md): the problem, the solution, requirements and phase one acceptance.
- [Scope](https://github.com/vishnuatgit/OfferSeal/blob/main/docs/scope.md): the full design, the 22 checks and 3 more planned, privacy, measurement and the dated market check.
- [hiring.json spec, draft 0.1](https://github.com/vishnuatgit/OfferSeal/blob/main/docs/hiring-json.md), with a [JSON Schema](https://github.com/vishnuatgit/OfferSeal/blob/main/docs/hiring.schema.json) and an [example](https://github.com/vishnuatgit/OfferSeal/blob/main/docs/examples/hiring.json).
- [For companies](https://github.com/vishnuatgit/OfferSeal/blob/main/docs/companies.md): sealing letters one at a time or from an HR system's CSV export, keys, and DigiLocker.
- [Architecture](https://github.com/vishnuatgit/OfferSeal/blob/main/docs/architecture.md): the code layout, how a check runs, and every setting.
- [Phase one plan](https://github.com/vishnuatgit/OfferSeal/blob/main/docs/phase-1-plan.md) and [build plan](https://github.com/vishnuatgit/OfferSeal/blob/main/docs/build-plan.md): what is done and what comes next.
- [Data plan](https://github.com/vishnuatgit/OfferSeal/blob/main/docs/data-plan.md): how samples and fixtures are made, labelled and kept private.
- [placements.json spec, draft 0.1](https://github.com/vishnuatgit/OfferSeal/blob/main/docs/placements-json.md): a college's recruiter list.
- [Legal and ethics](https://github.com/vishnuatgit/OfferSeal/blob/main/docs/legal.md): licences, company names, synthetic data and personal data.
- [Security](https://github.com/vishnuatgit/OfferSeal/blob/main/SECURITY.md).

## Security

Offers are processed in memory and never stored or logged. Pages use a strict Content Security Policy with Trusted Types. Dependencies are pinned with hashes, GitHub Actions are pinned to commit SHAs, and CodeQL, pip-audit, Dependabot and OpenSSF Scorecard run on the repository. Releases go to PyPI by Trusted Publishing with build provenance. Report vulnerabilities privately; see [SECURITY.md](https://github.com/vishnuatgit/OfferSeal/blob/main/SECURITY.md).

## Contributing

See [CONTRIBUTING.md](https://github.com/vishnuatgit/OfferSeal/blob/main/CONTRIBUTING.md).

## Author

Built by Chandana Vishnu Jayanth · [Portfolio](https://vishnuatgit.github.io)

## License

[MIT](https://github.com/vishnuatgit/OfferSeal/blob/main/LICENSE) © 2026 Chandana Vishnu Jayanth
