# HireProof: project scope

Draft 1, 8 Dec 2026. Builds on the 5 Nov proposal (`saas-market-research/docs/plan/flagship-offer-verifier.md`) and the checks run on 8 Dec (sources at the end).

## 1. In one paragraph

A student who receives a job or internship offer pastes it, uploads the PDF or screenshot, or drops in the email, and gets a report in seconds. The report lists the **warning signs** it found, each with the exact text that triggered it. It also lists **what checked out**, **what could not be verified**, and **what to check next and where**. HireProof never says "this company is a fraud". It shows evidence and the student decides.

## 2. Decisions so far

| Topic | Decision | Why |
|---|---|---|
| Name | HireProof (`hireproof` is free on PyPI, checked 8 Dec) | Proof before you accept a hire. It sits alongside ArchLens, DeepBell and SupplyTrace. |
| Repository | Private on GitHub until v0.1 is ready, then public under the MIT licence | The user asked for a private repo while it is being built. Portfolio projects are public MIT. |
| Cost | Free tools only: open-source libraries, Render free tier, no paid APIs | A standing rule for portfolio projects. |
| Language and stack | Python 3.11+, FastAPI, server-rendered pages with a strict CSP | The same proven stack as the other three projects. |
| Default mode | Rules only, with no key and no AI call. An optional LLM comes in v0.2. | The rules must be correct and testable on their own. The LLM has to beat them on the benchmark to earn its place. |
| Storage | Documents are processed in memory and never stored or logged | Offer letters contain personal data. |
| Output wording | "Serious warning signs", "Some warning signs", "No warning signs found (this does not prove the offer is real)" | Avoids accusing a real company. "Could not verify" is a normal result. |

## 3. Who it is for

- **Primary:** Indian students and freshers holding an offer they are unsure about, often received on WhatsApp, Telegram, email or LinkedIn.
- **Secondary:** placement cells and student clubs that get asked "is this real?"
- **Also the author,** who is applying for internships from 15 Dec 2026.

User stories for v0.1:

1. I paste an offer message and see in plain words whether it shows the usual scam signs, such as a fee, a Gmail sender or pressure to decide fast.
2. I upload the PDF letter, and the company identifiers in it (CIN, GSTIN, PAN) are checked for a valid format and consistency.
3. I upload a screenshot and the text is read for me.
4. I drop in the raw email and learn whether the sender's domain passed SPF, DKIM and DMARC, and how old the domain is.
5. I get the exact next steps: the company's official careers page, the MCA register, the AICTE internship portal, PIB Fact Check, cybercrime.gov.in, and helpline 1930.
6. A developer can run `hireproof check offer.pdf` offline, so nothing leaves the laptop.

## 4. Scope by version

**v0.1, the production-ready core (this build)**
- **Inputs:**
  - pasted text;
  - text PDFs;
  - images through OCR (English);
  - `.eml` files or pasted raw email headers.
- **The offline checks** in section 5, marked v0.1.
- **The online checks**, where the report says plainly when they could not run:
  - domain age through RDAP;
  - the company website: does it load, and does it have a careers or contact page.
- **Ways to use it:**
  - a web page;
  - a JSON API (`POST /api/v1/check`);
  - a CLI (`hireproof check`);
  - a Python library (`hireproof.check_text`).
- **Quality:**
  - tests;
  - a benchmark harness with a seed set clearly labelled synthetic;
  - a CI gate on the benchmark;
  - security headers, rate limits and upload limits.
- **Deployment:**
  - a Docker image with Tesseract;
  - a Render Blueprint;
  - a CI deploy hook (the same pattern as the other three projects).

**v0.2**
- **Company register lookup:** an offline index of the MCA company master data from data.gov.in, checking that the name matches the CIN and whether the company is active or struck off.
- **Template matching** against known scam letters.
- **More inputs:** Hindi and Telugu OCR.
- **Optional LLM** (Groq, Gemini or local Ollama):
  - pulls the fields out of messy text;
  - writes a plain-language summary that may only use the signals already found;
  - is measured against the rules-only baseline and a "just ask a chatbot" baseline.
- **Sharing:** a shareable result card, and a share target so a phone can send a screenshot straight in.

**Later**
- A Telegram bot (free API).
- A browser extension for Gmail and LinkedIn messages.
- A bulk mode for placement cells.

**Never**
- **Labels:** calling a company a fraud, or publishing lists of "fake companies".
- **Data:** storing documents by default; crowd-sourced accusations.
- **Sources:** scraping sites behind captchas (such as the MCA portal); paid APIs.
- **Channels:** a WhatsApp bot (the WhatsApp Business API costs money).

## 5. The checks

Each check returns one of four results:
- `warning`, with a severity (`serious` or `caution`);
- `passed`;
- `not_applicable`;
- `unverified`, with the reason.

Every warning quotes the text that triggered it and explains why it matters.

| ID | What it looks for | Data | Severity | Version |
|---|---|---|---|---|
| `fee_request` | Money asked of the candidate: registration, training, security deposit, kit, "refundable" fee, with an amount | Offline | Serious | v0.1 |
| `payment_details` | A UPI ID, bank account, IFSC or payment link inside an offer | Offline | Serious | v0.1 |
| `sensitive_request` | Asks for an OTP, a card PIN, a password or banking login (serious); or for Aadhaar or PAN copies before any interview (caution) | Offline | Serious or caution | v0.1 |
| `free_mail_sender` | A company offer sent from, or asking replies to, Gmail, Yahoo, Outlook, Rediff and similar | Offline | Caution | v0.1 |
| `brand_impersonation` | Names a well-known employer, but the sender or link domain is not one of that employer's official domains | Offline (curated list of official domains) | Serious | v0.1 |
| `lookalike_domain` | A domain that imitates a known employer's domain (`infosys-careers.in`, `tcs-hr.com`, near-misspellings) | Offline | Serious | v0.1 |
| `company_ids` | CIN format and what it encodes (listed or unlisted, state, incorporation year, company type); GSTIN and PAN check digits; the PAN inside the GSTIN matching the stated PAN; the GSTIN state matching the address | Offline (python-stdnum for GSTIN and PAN, own CIN parser) | Serious for a failed check digit; caution for a recent incorporation or a mismatch | v0.1 |
| `pressure_language` | "Accept within 24 hours", "limited seats", "do not share this", "final reminder" | Offline | Caution | v0.1 |
| `chat_only_process` | Selected without an interview, or joining and onboarding done only over WhatsApp or Telegram | Offline | Caution | v0.1 |
| `government_claim` | Claims to be a government, AICTE or ministry internship; points to PIB Fact Check and the AICTE portal | Offline | Caution | v0.1 |
| `risky_links` | Link shorteners, Google Forms asking for "registration", `.apk` downloads, `upi://` and payment-gateway links | Offline | Serious for payment or APK links, caution for the rest | v0.1 |
| `missing_identity` | A formal letter with no company address, no website and no registration number | Offline | Caution | v0.1 |
| `pdf_metadata` | PDF made with an online design tool, or edited after it was created | Offline | Info only, never a warning on its own | v0.1 |
| `email_auth` | SPF, DKIM and DMARC results from the email's own `Authentication-Results` header | Offline (headers) | Caution | v0.1 |
| `domain_age` | Sender or website domain registered recently (under 30 days serious, under 180 days caution) | Online: RDAP through the IANA bootstrap file | Serious or caution | v0.1 |
| `website` | The company domain loads over HTTPS and has a careers, jobs or contact page | Online | Caution, or `unverified` if it does not load | v0.1 |
| `register_match` | The company name and CIN match the MCA master data; status active or struck off | Offline index built from the data.gov.in download | Serious if struck off or mismatched | v0.2 |
| `template_match` | Near-identical text to a known scam letter | Offline (MinHash) | Serious | v0.2 |

**Overall result:**
- **Serious warning signs:** any serious warning.
- **Some warning signs:** one or more cautions.
- **No warning signs found:** otherwise, always followed by "this does not prove the offer is real".

## 6. How it is built

```
src/hireproof/
  extract/      text from paste, PDF (pypdf), image (Tesseract), email (stdlib email)
  checks/       one module per group of checks; each check is a pure function of the extracted document
  data/         official employer domains, free-mail domains, link shorteners (reviewed, versioned)
  engine.py     runs the checks, builds the report
  report.py     result model (pydantic), overall result, next steps
  online.py     RDAP and website checks (httpx, timeouts, cache, never required)
  cli.py        hireproof check FILE [--online] [--json]
  web/          FastAPI app, Jinja templates, static CSS and JS
eval/           labelled samples, harness, results
tests/          unit tests per check, engine, API, CLI, the eval gate
```

| Need | Choice | Licence |
|---|---|---|
| PDF text and metadata | pypdf (not PyMuPDF, which is AGPL) | BSD |
| OCR | Tesseract through pytesseract, installed in the Docker image | Apache-2.0 |
| GSTIN and PAN validation | python-stdnum 2.2 (has `in_.gstin` and `in_.pan`; tested 8 Dec) | LGPL, fine to depend on |
| Fuzzy domain matching | rapidfuzz | MIT |
| HTTP | httpx | BSD |
| Web | FastAPI, Uvicorn, Jinja2, python-multipart | MIT and BSD |
| Hosting | Render free web service (Docker, Singapore), CI deploy hook | Free tier |

## 7. Privacy, safety and legal

- Uploads are read in memory, size-limited (5 MB) and dropped after the response. Logs record the check IDs and timings, never document text.
- Results are rate-limited per client, with the same proxy-aware client address as ArchLens.
- No verdicts about companies. Every warning is about the text in front of the user, with the quote shown.
- Data sources are used within their terms: data.gov.in under the Government Open Data Licence. There is no scraping of captcha-protected portals; the user gets a link to check there instead.
- Benchmark data:
  - scam samples come from public reporting (news, PIB Fact Check, police advisories);
  - genuine samples come only with the owner's consent and with personal details removed;
  - real letters stay out of the public repository, which carries the synthetic set and the harness only.

## 8. Measuring it

- **Seed set (v0.1):** synthetic messages and letters written to match publicly reported scam patterns and ordinary genuine offers, labelled `synthetic` in every file. It proves the harness and catches regressions. It is **not** a real-world accuracy claim.
- **Real set (v0.2):**
  - **Size:** 60 documents to start, 30 genuine and 30 scam, growing to 300 or more, with a held-out split that is never tuned on.
  - **Metrics:**
    - scam recall (a missed scam is the costly error);
    - false alarms on genuine offers;
    - precision;
    - the share of "could not verify" results;
    - p95 time to a report;
    - cost per check (target ₹0).
  - **Baselines:** keyword rules only; a general chatbot asked "is this offer a scam?"
  - **Targets:** scam recall 0.9 or higher, false alarms 0.1 or lower.

## 9. Success after launch (first 30 days)

- **Checks run:** 100 or more, from 30 or more different people (counted without storing documents).
- **Partners:** one placement cell or student club using it.
- **Accuracy:** a public write-up of the real-set results, with every miss turned into a test.

## 10. Timeline

| Dates | Work |
|---|---|
| 8 to 12 Dec | Scope (this document), repository, the v0.1 core and its tests, CI, Docker, Render Blueprint. Start collecting real samples (needs consent, so it takes the longest). |
| 13 to 21 Dec | Hackathon first. HireProof gets light work: refine checks from new samples. |
| 22 to 31 Dec | Deploy, private beta with 10 classmates, fix what they hit. |
| 1 to 10 Jan | Real benchmark v1 and baselines, security review, make the repository public, publish to PyPI, launch posts. |
| Jan to Feb | v0.2: register index, template matching, Hindi and Telugu, optional LLM. |

## 11. Risks

| Risk | Handling |
|---|---|
| A real company is wrongly flagged | Quotes and reasons for every warning, cautious wording, "could not verify" as a normal result, a correction contact |
| OCR misreads WhatsApp screenshots | Show the text that was read, so the user can fix it and re-run; test on real screenshots |
| Too few real samples | Start collecting now; publish only what consent allows; be honest about the sample size |
| Free hosting sleeps | Say so on the page; the CLI works offline |
| No free LLM key on this account (Gemini 403, Groq sign-in failed) | Rules-only is the default; the LLM is optional and can run locally through Ollama |
| Scammers adapt | Every reported miss becomes a test and, where useful, a new check |

## 12. Needs the author

1. Ask friends and seniors for genuine offer letters, with consent and personal details removed. Only you can do this.
2. Collect scam examples you or classmates have received (screenshots are fine).
3. Approve going public at launch (the plan) and a launch date.

## 13. Sources

- 5 Nov evidence and competitor scan: `saas-market-research/docs/plan/flagship-offer-verifier.md` section 9 (O1 to O16).
- Rechecked 8 Dec: no dedicated offer-letter checker found. Amazon India verifies its own letters by QR code ([Amazon India](https://www.aboutamazon.in/news/amazon-india-news/identifying-and-protecting-against-recruitment-fraud)). Tech Mahindra flags letters from free email domains ([Naukri alert](https://companies.naukri.com/tech-mahindra-jobs/alert)). Guides say genuine Indian offers carry CIN, PAN and GSTIN ([Patrika](https://www.patrika.com/en/education-news/alert-job-offer-letter-can-also-be-fake-identify-it-before-getting-trapped-in-a-bad-way-19088322)). A fee case was reported in 2026 ([Business Today](https://www.businesstoday.in/latest/trends/story/company-ko-pocket-money-chahiye-techie-shares-rs23000-internship-offer-letter-but-with-an-unexpected-demand-533454-2026-05-27)). PIB flagged a fake MSME-MCA internship ([CAclubindia](https://www.caclubindia.com/news/msme-mca-internship-claim-false-pib-advises-citizens-not-to-share-personal-information-26659.asp)).
- Company master data: "Registrars of Companies (RoC)-wise Company Master Data" on data.gov.in, monthly, CSV or API, CIN in the `CORPORATE_IDENTIFICATION_NUMBER` column ([data.gov.in](https://www.data.gov.in/resource/registrars-companies-roc-wise-company-master-data)). The listed modified date was 14 Nov 2025; check freshness before v0.2.
- python-stdnum 2.2, LGPL: modules `in_.aadhaar`, `in_.epic`, `in_.gstin`, `in_.pan`, `in_.vid`; GSTIN check digit tested on 8 Dec.
