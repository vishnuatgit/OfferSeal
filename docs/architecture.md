# OfferSeal: how it is built

Phase one, 9 Dec 2026; phase two inputs, checks, the companies form, the library, the company lookup, the CV screener and browser signing, 10–11 Dec 2026. The design decisions and their reasons are in [scope.md](scope.md) sections 3 and 8.

## Repository layout

```
src/offerseal/
  report.py        result model (pydantic): Document, CheckResult, Report; the proof line and warning line
  engine.py        verifies any signed code, loads the company file, runs every check, builds the report;
                   the text is split into sentences once per run (text.sentence_scope), not once per match
  text.py          normalisation (NFKC, invisible characters removed) and shared parsers
  online.py        the safe HTTP client: HTTPS only, public IPs only, same-site redirects, size and time caps
  lookups.py       the online lookups: registration dates (RDAP via the IANA bootstrap), the company website, and a
                   named company's official website (DuckDuckGo Instant Answer; Wikidata if OFFERSEAL_CONTACT is set)
  employer.py      finds the company an offer names and compares the offer's addresses with its official website
  extract.py       text and QR codes from PDFs, scans, images (Tesseract OCR, zxing-cpp) and email files, in memory
  screen.py        CVs against a job description: requirements from the JD (must / nice / either-or, CGPA),
                   matches with quoted lines, ranking, blind mode, CSV; skills.json is the vocabulary
  jobpost.py       the parts of a job post (duties, must-haves, nice-to-haves, company story, legal text), so that
                   only what the job asks for becomes a requirement
  ats.py           the CV check for students: match, the first-look view, what an ATS needs, the fit (region,
                   years, batch, school marks), prioritised suggestions with quoted lines, scam signs in the JD;
                   scan() reads as its parts in order: _the_match, _skim, _readable, _not_belonging,
                   _writing, _content, _fit, _abroad
  meaning.py       optional meaning match: model2vec embeddings on the server (OFFERSEAL_EMBED_MODEL)
  coach.py         suggestions made on the server: stronger starts for weak lines, the job's words a line lacks
  rewrite.py       optional AI rewrites and a summary (Groq), redacted, checked for faithfulness; model
                   fallback on rate limits and a daily cap to stay inside the free plan
  api.py           the library: check_text, check_file, verify, screen_cvs (also importable as offerseal.check_text, ...)
  cli.py           offerseal keys new | keys rotate | init | sign | verify | check
  proof/
    jws.py         compact JWS, EdDSA only; parse refuses bad headers and issuers before any fetch
    domains.py     what counts as a plain domain; registrable domains (bundled public suffix list)
    company.py     the hiring.json model; static and online sources with a 10-minute cache
    verify.py      a code + a company file -> passed / warning / unverified, with the reason
    keys.py        make, save and load Ed25519 keys; publish them as JWK
    qr.py          verify links and QR codes (PNG and SVG, segno)
    builder.py     the /companies form -> hiring.json; takes only a public key, refuses a private one
  checks/
    __init__.py    the registry and shared helpers (sentence quotes, scanning with negations)
    proof.py       signature, claims_match, official_channels
    signs.py       fee_request, easy_money, payment_details, sensitive_request, free_mail_sender,
                   pressure_language, chat_only_process, risky_links
    more.py        brand_impersonation, lookalike_domain, company_ids (python-stdnum), government_claim,
                   missing_identity, pdf_metadata (information only), email_auth
    network.py     domain_age, website: they read the lookups' results, never the network
  data/            reviewed lists (free-mail domains, link shorteners, payment hosts), brands.json
                   (big employers' hiring domains, each with a dated source) and samples.json,
                   the synthetic examples, one shown per section; skills.json (122 skills, 14 degrees,
                   with aliases) and screen_samples.json (a synthetic JD and three CVs)
  web/
    app.py         create_app(): settings, middleware, error pages and the helpers the routes share
    common.py      limits, form models, check titles and small helpers used by app.py and the routes
    routes/        one module per area, each with register(app, shared): offers (check, share, verify,
                   recruiter, their API), cv (/screen, /ats), companies (/companies, /sign, QR, stamp),
                   college, demo, site (feedback, /impact, about, learn, health), telegram_bot
    security.py    security headers, body-size cap, rate limit, proxy-aware client address
    demo.py        "OfferSeal Demo Labs (fictional)": its key, hiring.json and two letters
    templates/     Jinja pages; no inline script or style (strict CSP)
    static/        app.css (60/30/10: white, black, electric blue; dark swaps white
                   and black),
                   theme.js (applies a saved theme before paint), app.js (progressive enhancement
                   only), qr.js (QR codes drawn in the browser), favicon, og.png (link-preview image)
eval/
  seed/            60 synthetic samples (scam and genuine; text, .eml, job posts or screenshot .png), each with meta.json
  make_shots.py    draws some text samples as screenshots, so the OCR path is measured
  proof/           28 signed-letter fixtures and the test-only keys that made them
  make_fixtures.py regenerates eval/proof (deterministic)
  fixtures.py      loads fixtures and runs them against a fake company-file server
  run.py           the harness: python -m eval.run [--gate [--need-ocr] | --update-baseline]
  baseline.json    the last recorded results; CI fails if they get worse or fall below fixed floors
tests/             unit, proof, CLI, web and seed tests
docs/              scope, BRD, plans, the hiring.json spec and schema
```

## How a check runs

```
text or PDF  ->  normalise  ->  find a signed code (paste, link, or printed in the letter)
                                        |
                                        v
                       jws.parse: header, size, issuer  (refusals happen here, before any fetch)
                                        |
                                        v
           company file for iss  (the app's own demo file, the cache, or the safe fetch)
                                        |
                                        v
                       verify: kid, key status, Ed25519 signature
                                        |
                                        v
  online lookups (web, or the CLI with --online): domain ages and the website, in parallel, 9 s at most
                                        |
                                        v
     checks, in order: the three proof checks, then the sixteen warning-sign checks
                                        |
                                        v
       Report: proof line + warning line + each check with quoted evidence + next steps
```

Each check is a pure function of a `Context` (the document, its normalised text, the verification outcome, the company file and the lookup results). Network access happens only in the engine, before the checks run, so every check can be tested without a network. A lookup that fails or runs late becomes an "unverified" result, never an error.

## The web app

- Server-rendered pages; every form works without JavaScript except `/sign`. `app.js` reads the code from the verify link's `#fragment`, removes it from the address bar and submits it in a POST body; it also adds multi-file and folder upload to the screener.
- `web/stats.py` keeps impact counts: a name and a number each (`signs.fee_request = 41`), never text, names, addresses, IP addresses or times. `/impact` shows them; "Was this right?" adds a yes or a no, once per result: each result page carries a signed one-time token. Counts are saved once a minute and on shutdown, in one transaction.
- `web/telegram.py` is the Telegram bot. Telegram posts each message to `/telegram` with the secret only in its `X-Telegram-Bot-Api-Secret-Token` header, never in the address; the reply is the webhook's answer, so the bot never sends anything itself. A photo or file is fetched once through `getFile` (the safe fetcher), read in memory and dropped. Each chat may send 10 messages a minute.
- `followup.py` drafts what a student sends next: a note asking the named company to confirm the offer, and, when there are warning signs, a cybercrime complaint with the quoted evidence and the contacts used. Both are made from the report in memory.
- `proof/college.py` reads a college's `placements.json` (the recruiter list, docs/placements-json.md) and builds it for `/college`; `checks/college.py` compares an offer with it. The list is fetched like a company file, only when the student gives their college, and the name search is bounded (word-for-word names only, at most 100 per offer) because the list comes from someone else's website.
- `proof/stamp.py` draws a letter's QR code onto the last page of its PDF in memory (pypdf); `proof/review.py` looks over a company's hiring.json for `/companies/check`.
- `web/hindi.py` holds the Hindi titles for `/hi` and the Hindi summary at the top of its results (beta).
- `/sign` makes the Ed25519 key and the signature in the browser (WebCrypto). The QR images are drawn in the browser too (`static/qr.js`, checked module for module against segno in the tests), so nothing is sent while sealing, one letter or a CSV of them; the key never leaves the browser. Only stamping a PDF sends the PDF and its link to `/api/v1/stamp`. `/api/v1/qr` and `/api/v1/qr/batch` stay for scripts and other tools.
- The app serves its own `/.well-known/hiring.json` for the demo company and answers for that domain from memory, so it never fetches itself.
- Middleware order: security headers (outermost), rate limit on POST (30 a minute per client by default; IPv6 per /64), body cap (5 MB, or 20 MB for a batch of CVs).
- Settings, all optional, from the environment:

| Variable | Default | Meaning |
|---|---|---|
| `OFFERSEAL_RATE_LIMIT` | `30` | POST requests per minute per client |
| `OFFERSEAL_TRUSTED_PROXIES` | `0` | Proxy hops to trust in `X-Forwarded-For` (Render: `1`) |
| `OFFERSEAL_PUBLIC_HOST` | Render's `RENDER_EXTERNAL_HOSTNAME`, else `demo.offerseal.test` | The demo company's domain |
| `OFFERSEAL_DEMO_KEY` | a new key at start | An Ed25519 PEM, so printed demo QR codes survive restarts |
| `OFFERSEAL_READ_SLOTS` | `2` | Uploads read (OCR) at once; others wait up to 25 s (Render free: `1`) |
| `OFFERSEAL_CONTACT` | unset | A contact URL or email; when set, companies are also looked up on Wikidata, whose policy asks for one |
| `OFFERSEAL_DATABASE_URL` | unset | A Postgres URL (Neon's free tier works) where the /impact counts are saved once a minute; without it they live in memory |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET` | unset | Turn on the Telegram bot at `/telegram` (the secret travels in a header); the secret is 16+ letters, digits, `_` or `-`. Run `scripts/telegram_webhook.py` once after deploying |
| `OFFERSEAL_SECRET` | a random key at start | Any long random text: keeps "Was this right?" links working after a restart (`render.yaml` makes one) |
| `OFFERSEAL_EMBED_MODEL` | unset | The folder of the meaning model (`scripts/get_model.py`); without it, meaning matches are skipped |
| `OFFERSEAL_GROQ_KEY` | unset | A free Groq API key: turns on AI rewrites in the CV check |
| `OFFERSEAL_GROQ_MODEL` | `openai/gpt-oss-120b,openai/gpt-oss-20b` | Groq models to try, in order |
| `OFFERSEAL_AI_DAILY` | `300` | AI rewrites allowed a day, across all students |
| `TESSERACT_CMD` | found on the PATH or in its Windows folder | Where Tesseract is, for screenshots and scans |
| `RENDER_GIT_COMMIT` | set by Render | Shown by `/health`, so the deploy job can wait for the new commit |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1` | uvicorn: whose `X-Forwarded-Proto` to trust (Render: `*`) |

What each server keeps in its own memory, and so per process: the rate limits, the company-file cache (3 minutes), the keys it has seen in each company's file (for the new-key notice), used "Was this right?" tokens, and the /impact counts between saves. That is right for one instance, which is all the free plan runs. Running several would need a shared store (for example the same Postgres) for the rate limits and counts; nothing else needs one.
