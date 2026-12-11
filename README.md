# OfferSeal

[![CI](https://github.com/vishnuatgit/OfferSeal/actions/workflows/ci.yml/badge.svg)](https://github.com/vishnuatgit/OfferSeal/actions/workflows/ci.yml) [![CodeQL](https://github.com/vishnuatgit/OfferSeal/actions/workflows/codeql.yml/badge.svg)](https://github.com/vishnuatgit/OfferSeal/actions/workflows/codeql.yml) [![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/vishnuatgit/OfferSeal/badge)](https://scorecard.dev/viewer/?uri=github.com/vishnuatgit/OfferSeal) [![Licence: MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)

Proof that a job or internship offer is real, not another guess.

## The problem

A student holding an offer letter in India can't tell whether the company really sent it. Letterheads, logos and recruiter names are easy to copy. Big employers prove their offers with signatures or QR codes; small companies and startups, who hire most freshers, have no free way to do the same. The free checkers that exist only guess.

## The solution

- **For companies, free:** publish one small file, `/.well-known/hiring.json`, on your own website. It lists your signing keys and your official hiring channels: email domains, hiring numbers, agencies, and "we never charge a fee". Then seal each offer letter in the browser at `/sign` (nothing to install); the signature goes on the letter as a QR code. Companies can also screen CVs against a job description at `/screen`, with the matching lines quoted for every requirement.
- **For students:** scan the QR code to see who signed the letter and whether it was changed. Or check whether the number, email or agency that contacted you is one the company lists. OfferSeal also finds the company an offer names, links its official website and says whether the offer's addresses match it.
- **For placement cells, free:** publish your list of campus recruiters and the domains they wrote from as `/.well-known/placements.json` on the college's website (the `/college` page makes it from your spreadsheet rows), then share one link, `/college/<your college>`, and print the poster. Every offer a student checks is compared with the list: an offer that uses a campus recruiter's name but writes from another address is flagged. No student data goes in the file.
- **For students' CVs:** check your CV against a job description at `/ats`: your match, what a recruiter sees first, what an ATS needs, and what to add, remove or improve, with your own lines quoted and the three most important changes first. Built for Indian students and freshers, with advice for jobs abroad, and it warns you if the job post itself asks for a fee.
- **No proof?** Paste the offer or upload the PDF, and OfferSeal shows the usual warning signs (fees, payment details, OTP requests, free-mail senders, pressure, chat-only hiring, risky links), each with the exact words that triggered it.

It never calls a company a fraud. A signature proves who sent a letter, not that the employer is honest, so the domain and the warning signs are always shown too. Open standards (JWS and JWK with Ed25519). Offers are never stored; the only optional database holds counts.

**Status: v0.1 is built and being tested.** Free and open source under the MIT licence: see [CONTRIBUTING.md](CONTRIBUTING.md) to help, and [SECURITY.md](SECURITY.md) to report a vulnerability privately.

## Run it locally

Python 3.11 or 3.12.

```bash
python -m venv .venv
.venv/Scripts/activate            # Windows; on macOS or Linux: source .venv/bin/activate
pip install --require-hashes -r requirements.txt   # locked with hashes
pip install -e ".[dev]"
uvicorn offerseal.web.app:app --reload
```

Open http://127.0.0.1:8000. Example offers (synthetic, all names made up) are at `/examples`, and the demo letters at `/demo`; to scan one with a phone, run on your network (`--host 0.0.0.0`) and open the demo page using your computer's IP address.

## Use the CLI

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
report.warnings.kind        # "serious", "caution" or "none"
report.checks[0].evidence   # the quoted words behind each signal

offerseal.check_file("offer.pdf")                                     # PDF, screenshot, photo, .docx, .txt or .eml
offerseal.verify("https://…/v#eyJ…", letter_text=open("letter.txt").read())
offerseal.screen_cvs(["cv1.pdf", "cv2.docx"], jd=open("jd.txt").read(), blind=True)  # a ranked shortlist
```

An OfferSeal QR code is checked against the company's `hiring.json` (one HTTPS request). `online=True` also looks up the domain's age, the company's website and the official website of the company the offer names (only the name is sent). Nothing is stored.

## API

```bash
curl -s localhost:8000/api/v1/check  -H 'content-type: application/json' -d '{"text": "Pay Rs. 999 registration fee"}'
curl -s localhost:8000/api/v1/verify -H 'content-type: application/json' -d '{"code": "<code or link>", "letter_text": ""}'
curl -s localhost:8000/api/v1/screen -F jd='Must have: SQL, Python' -F cvs=@cv1.pdf -F cvs=@cv2.pdf
curl -s localhost:8000/health
```

Every field, answer and error is in [docs/api.md](docs/api.md).

`/api/v1/screen` takes `cvs` (files) and either `jd` or `must` and `nice` (one per line), with optional `min_cgpa` and `blind`, and returns the ranked shortlist. The check and verify endpoints return the same report: `proof` and `warnings` (the two summary lines), `signed` (the signed details), `checks` (each with `status`, `severity` and quoted `evidence`) and `next_steps`.

## Tests and the harness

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

**Harness results, 11 Dec 2026. All samples are synthetic: these numbers show the checks are wired correctly, not how well they work on real offers.** The seed samples were written alongside the rules, so they are not a fair test. A real, consented set is the next step (see the [data plan](https://github.com/vishnuatgit/OfferSeal/blob/main/docs/data-plan.md)).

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

## Deploy (Render, free)

`render.yaml` describes a free Docker web service in Singapore. One-time setup by the owner:

1. In Render, **New > Blueprint**, pick this repository (give Render access to it first), and apply.
2. In the new service, **Settings > Deploy Hook**: copy the URL.
3. In GitHub, **Settings > Secrets and variables > Actions**: add the secret `RENDER_DEPLOY_HOOK_URL` with that URL, and the variable `RENDER_SERVICE_URL` with the service's address (for example `https://offerseal.onrender.com`).

After that, every push to `main` that passes CI deploys. CI then waits until `/health` reports the new commit and runs `scripts/smoke.py` against the live site. Optional: set `OFFERSEAL_DEMO_KEY` in Render to a key from `offerseal keys new`, so printed demo QR codes keep working after restarts, and `OFFERSEAL_CONTACT` to a contact URL or email to also look companies up on Wikidata (its policy asks for one).

`render.yaml` also makes a random `OFFERSEAL_SECRET` once, so "Was this right?" keeps working after the free service sleeps. Running OfferSeal somewhere else, set it to any long random text.

Three more optional extras:
- **AI rewrites in the CV check:** make a free Groq API key and set it as `OFFERSEAL_GROQ_KEY` in Render. Students then see a box to ask for AI rewrites and a summary; without the key, the box doesn't appear and the server's own rewrites are still shown. To stay inside the free plan it uses `openai/gpt-oss-120b`, then `openai/gpt-oss-20b` when the first is rate-limited (change with `OFFERSEAL_GROQ_MODEL`, comma-separated), and at most 300 AI checks a day (`OFFERSEAL_AI_DAILY`). The meaning model needs nothing: the Docker image downloads it.
- **Impact counts that survive restarts:** make a free Neon Postgres database and set its connection string as `OFFERSEAL_DATABASE_URL` in Render. Only counts are saved (see `/impact`).
- **The Telegram bot:** make a bot with @BotFather, set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_WEBHOOK_SECRET` (16 or more letters and digits you choose) in Render, then on your computer set the same two in a terminal and run `python scripts/telegram_webhook.py https://<your-site>.onrender.com`.

## Documents

- [Business requirements (BRD)](https://github.com/vishnuatgit/OfferSeal/blob/main/docs/brd.md): the problem, the solution, requirements and phase one acceptance.
- [Scope](https://github.com/vishnuatgit/OfferSeal/blob/main/docs/scope.md): the full design, the 22 checks built and 3 planned, privacy, measurement and the dated market check.
- [hiring.json spec, draft 0.1](https://github.com/vishnuatgit/OfferSeal/blob/main/docs/hiring-json.md), with a [JSON Schema](https://github.com/vishnuatgit/OfferSeal/blob/main/docs/hiring.schema.json) and an [example](https://github.com/vishnuatgit/OfferSeal/blob/main/docs/examples/hiring.json).
- [For companies](https://github.com/vishnuatgit/OfferSeal/blob/main/docs/companies.md): sealing letters one at a time or from an HR system's CSV export, keys, and DigiLocker.
- [Architecture](https://github.com/vishnuatgit/OfferSeal/blob/main/docs/architecture.md): the code layout, how a check runs, and every setting.
- [Phase one plan](https://github.com/vishnuatgit/OfferSeal/blob/main/docs/phase-1-plan.md) and [build plan](https://github.com/vishnuatgit/OfferSeal/blob/main/docs/build-plan.md): what is done and what comes next.
- [Data plan](https://github.com/vishnuatgit/OfferSeal/blob/main/docs/data-plan.md): how samples and fixtures are made, labelled and kept private.
- [placements.json spec, draft 0.1](https://github.com/vishnuatgit/OfferSeal/blob/main/docs/placements-json.md): a college's recruiter list.
- [Legal and ethics](https://github.com/vishnuatgit/OfferSeal/blob/main/docs/legal.md): licences, company names, synthetic data and personal data.
- [Security](https://github.com/vishnuatgit/OfferSeal/blob/main/SECURITY.md).

Built for Indian students, freshers and small companies first. MIT licence.
