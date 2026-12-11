# OfferSeal: project scope

Draft 2, 8 Dec 2026. Draft 1 planned a warning-sign checker for offers. A market check the same day found many free checkers that already do that (section 15). So Draft 2 puts **proof** first, and the checker becomes the fallback for offers that carry no proof. Draft 1 is in the git history; it built on the 5 Nov proposal (`saas-market-research/docs/plan/flagship-offer-verifier.md`).

## 1. The problem

In Indian hiring there is no free, standard way to prove who issued a document.

- **Students can't confirm where an offer came from.** That covers the offer letter, the recruiter's WhatsApp number and an agency's "authorised partner of …" claim. Today's advice is "call the company yourself".
- **Only big employers can prove their offers.**
  - TCS, Cognizant and Tech Mahindra sign their letters digitally.
  - Amazon India puts a QR code on its letters.
  - IndianOil issues appointment letters through DigiLocker.

  Small companies and startups have nothing free, so their genuine offers look just like scams. The signing services that exist are paid.
- **Students have no proof that can't be edited.** In 2026, Oracle and Tech Mahindra withdrew or stalled offers to freshers. When that happens, the student's only record is a PDF or an email that anyone could have edited.
- **Today's free checkers only guess.** They look for warning signs, rarely show their evidence or accuracy, and ask students to upload documents full of personal data.

Colleges face the same gap from the other side: they can't confirm a student's internship certificate, and such certificates are sold online. That comes in v0.2.

## 2. The solution, in four parts

1. **One file on the company's website.**
   - **Where:** at `https://<company domain>/.well-known/hiring.json`.
   - **What it lists:**
     - the company's public signing keys;
     - its official hiring channels: the email domains its HR mail comes from, its hiring phone and WhatsApp numbers, its approved agencies and its job-portal pages;
     - the line "we never charge candidates a fee".
   - **How it works:** the company vouches for itself on its own domain, the way `security.txt` and DKIM work.
2. **Signed letters.**
   - The company signs each offer letter with its private key, on its own computer.
   - It puts the result on the letter as a QR code.
   - The QR code holds the signed details: the company's domain, the candidate's name, the role, the start date and the date of issue.
3. **Anyone can check.**
   - **A signed letter:** the student scans the QR code with a phone camera or uploads the letter. OfferSeal fetches the company's file and shows one of three answers:
     - "Signed by example.com on 5 Jan for [name], [role]; unchanged since";
     - "The signature does not match: the letter was changed, or the code was not made by example.com";
     - "Could not verify", with the reason (for example, the file could not be fetched or the key was revoked).
   - **A recruiter's message:** a student who was contacted by a recruiter can check whether that number, email address or agency is one the company lists.

   Nothing is stored.
4. **No file and no signature?** The warning-sign checker runs (section 6). It quotes the text behind every warning and publishes its benchmark (section 10).

**What a signature proves, and what it doesn't.** A signature proves the letter came from whoever controls `example.com` and has not been changed since. It does not prove that `example.com` is an honest employer: a scammer can sign letters from `examp1e-careers.in`. So the report always shows the domain in large type, with its age and the results of the look-alike checks. A valid signature never hides a warning: a signed letter that asks for a fee is still flagged.

## 3. Decisions so far

| Topic | Decision | Why |
|---|---|---|
| Core idea | Proof first; warning signs as the fallback | Free warning-sign checkers already exist (section 15). The 8 Dec searches found no free, self-serve way for a small company to prove its offers. |
| The company file | `/.well-known/hiring.json`, an open spec kept in this repository under MIT like the code. The name is product-neutral, so any tool can read the file | Well-known URIs are defined in RFC 8615. The IANA registry has no hiring entry (checked 8 Dec). |
| Signature format | JWS (RFC 7515) using EdDSA with Ed25519 keys (RFC 8037). Keys are published as JWK (RFC 7517). Only EdDSA is accepted, in a small implementation of our own built on `cryptography` | Open standards with free libraries in every language, so other tools can verify letters without OfferSeal. Accepting a single algorithm rules out the usual JWS algorithm-confusion attacks. |
| Trust anchor | The company's own domain over HTTPS. OfferSeal keeps no registry, approves no one and issues no "verified" badge | Nothing to sell and nothing to fake, with no accounts and no database |
| Private keys | Each company makes and keeps its own key on its own computer; OfferSeal never sees it | A key on our server would make OfferSeal the target |
| Verification | Done on the server in v0.1. The signed code travels in the URL fragment (`#…`), so it never reaches access logs. The CLI can verify offline | Simple, and private enough; checking in the browser comes later |
| Name | OfferSeal (`offerseal` is free on PyPI, checked 8 Dec) | Proof before you accept a hire. It sits alongside ArchLens, DeepBell and SupplyTrace |
| Repository | Private on GitHub until v0.1 is ready, then public under the MIT licence | The author asked for a private repo while it is being built |
| Cost | Free tools only: open-source libraries, the Render free tier, no paid APIs | A standing rule for portfolio projects |
| Language and stack | Python 3.11+, FastAPI, server-rendered pages with a strict CSP | The same proven stack as the other three projects |
| Default mode | Rules only, with no key and no AI call. An optional LLM comes in v0.2 | The rules must be correct and testable on their own. The LLM has to beat them on the benchmark to earn its place |
| Storage | Documents are processed in memory and never stored or logged | Offer letters contain personal data |
| Output wording | Two lines, side by side. The **proof line**: "Signed by example.com", "Not signed", "Signature does not match" or "Could not verify". The **warning line**: "Serious warning signs", "Some warning signs" or "No warning signs found (this does not prove the offer is real)" | Neither line hides the other. "Could not verify" is a normal result |

## 4. Who it is for

- **Students and freshers** in India holding an offer they are unsure about, often received on WhatsApp, Telegram, email or LinkedIn.
- **Small companies and startups** that want their genuine offers to be checkable without paying for a signing service.
- **Placement cells and student clubs** that get asked "is this real?" and, later, need to check internship certificates.
- **Also the author,** who is applying for internships from 15 Dec 2026.

User stories for v0.1:

**Students**
1. I scan the QR code on my letter with my phone camera and see who signed it, for whom, and whether it was changed.
2. A "recruiter" messages me on WhatsApp. I enter the number and the company's website, and see whether the company lists that number.
3. My letter has no QR code. I paste the message, or upload the PDF, screenshot or email, and see the usual scam signs, each with the exact text that triggered it.
4. The company identifiers in the letter (CIN, GSTIN, PAN) are checked for a valid format and consistency.
5. I drop in the raw email and learn whether the sender's domain passed SPF, DKIM and DMARC, and how old the domain is.
6. I get the exact next steps: the company's official careers page, the MCA register, the AICTE internship portal, PIB Fact Check, cybercrime.gov.in and helpline 1930.

**Companies**

7. For free, and in about fifteen minutes, I make a key and a `hiring.json`, put the file on my website and sign my first letter.
8. If my key leaks, I mark it revoked in the file. Every letter signed with it then shows "could not verify; confirm with the company".

**Developers**

9. I run `offerseal check offer.pdf` or `offerseal verify` offline, so nothing leaves my laptop. I can also read `hiring.json` and verify a signature in any language from the spec alone.

## 5. Scope by version

**v0.1, the production-ready core (this build)**
- **The proof:**
  - the `hiring.json` spec (draft 0.1), with a JSON Schema and examples;
  - the signed-letter format and its QR code;
  - a CLI:
    - `offerseal keys new` makes a key pair;
    - `offerseal init` writes `hiring.json`;
    - `offerseal sign` outputs the QR code as PNG and SVG;
    - `offerseal verify` checks a letter or a code;
  - web pages:
    - a verify page, which the QR code opens;
    - a "check a recruiter" form;
    - a page for companies that builds `hiring.json` from a form (no keys involved);
  - a demo issuer: the deployed app publishes its own `hiring.json` for a fictional "OfferSeal Demo Labs" and signs sample letters, all labelled as demos.
- **Inputs:**
  - pasted text;
  - text PDFs;
  - images through OCR (English);
  - `.eml` files or pasted raw email headers;
  - QR codes read from photos and from PDFs.
- **The checks** in section 6 marked v0.1. When an online check could not run, the report says so plainly.
- **Ways to use it:**
  - a web page;
  - a JSON API (`POST /api/v1/check` and `POST /api/v1/verify`);
  - a CLI;
  - a Python library (`offerseal.check_text`, `offerseal.verify`).
- **Quality:**
  - tests;
  - signed-letter fixtures covering every way we know to tamper with a letter;
  - a benchmark harness with a seed set clearly labelled synthetic;
  - a CI gate on both;
  - security headers, rate limits and upload limits.
- **Deployment:**
  - a Docker image with Tesseract;
  - a Render Blueprint;
  - a CI deploy hook (the same pattern as the other three projects).

**v0.2**
- **Signing in the browser,** so HR staff can sign without the CLI. The key never leaves the browser: Ed25519 is in the Web Crypto API of Chrome 137+, Firefox 129+ and Safari 17+.
- **More signing tools:** CSV batch signing for campus drives, and stamping the QR code straight onto a PDF.
- **Signed internship certificates** that colleges can check.
- **A DNS TXT record** as a second place for the key, for websites that cannot serve `/.well-known/` files.
- **`pdf_signature`:** reads a DSC signature inside a PDF (through pyHanko) and shows who signed and whether the file changed after signing. Phone PDF viewers often can't do this.
- **Company register lookup:** an offline index of the MCA company master data from data.gov.in, checking that the name matches the CIN and whether the company is active or struck off.
- **Template matching** against known scam letters.
- **Hindi and Telugu OCR.**
- **Optional LLM** (Groq, Gemini or local Ollama):
  - pulls the fields out of messy text;
  - writes a plain-language summary that may only use the signals already found;
  - is measured against the rules-only baseline and a "just ask a chatbot" baseline.
- **Sharing:** a shareable result card, and a share target so a phone can send a screenshot straight in.
- **Registering `hiring.json`** as a provisional entry in the IANA well-known URI registry. Registration is free but needs a published spec.

**Later**
- A one-month pilot proposed to the author's university placement cell, once the prototype works.
- Verifying in the browser, so a letter's details never leave the phone.
- A Telegram bot (free API).
- A browser extension for Gmail and LinkedIn messages.
- A bulk mode for placement cells.

**Never**
- **Labels:** calling a company a fraud; publishing lists of "fake companies"; a paid or approved "verified by OfferSeal" badge.
- **Data:** storing documents by default; crowd-sourced accusations; holding anyone's private key.
- **Sources:** scraping sites behind captchas (such as the MCA portal); paid APIs.
- **Channels:** a WhatsApp bot (the WhatsApp Business API costs money).

## 6. The checks

Each check returns one of four results:
- `warning`, with a severity (`serious` or `caution`);
- `passed`;
- `not_applicable`;
- `unverified`, with the reason.

Every warning quotes the text that triggered it and explains why it matters.

**Proof checks.** These run first, whenever the letter or message carries a signed code or names a company domain.

| ID | What it looks for | Data | Severity | Version |
|---|---|---|---|---|
| `signature` | Verifies the signed code (from the QR code, the PDF or a paste) against the keys in the issuer's `hiring.json` | Online (one fetch of the company file), or a key file offline | Serious if the signature does not match; `passed` if it does; `unverified` if the file cannot be fetched or the key was revoked | v0.1 |
| `claims_match` | The signed name, role, start date and pay appear in the letter's text | Offline | Serious on a mismatch: the letter was edited after signing, or the code was copied from another letter | v0.1 |
| `sealed_file` | The PDF is exactly the file the company sealed, when the code carries the PDF's fingerprint (`pdf_sha256`) | Offline | Passed, or `unverified` if the PDF differs or only a photo or text was given | v0.1 |
| `official_channels` | The sender's email domain, phone or WhatsApp number, agency and links are listed in the company's `hiring.json`. Also flags an offer that asks for a fee when the company's file says it never charges one | Online (the company file) | Serious when the company publishes a file and the channel is not in it; `not_applicable` when the company publishes no file | v0.1 |
| `college_list` | The company is on the student's college recruiter list (`placements.json`), when the student names a college | Online (one HTTPS request) | Caution if not listed; `unverified` if the list can't be read | v0.1 |
| `pdf_signature` | A DSC signature inside the PDF: who signed and whether the file changed after signing | Offline (pyHanko) | Info, or serious if the file changed after signing | v0.2 |

**Warning-sign checks**

| ID | What it looks for | Data | Severity | Version |
|---|---|---|---|---|
| `fee_request` | Money asked of the candidate: registration, training, security deposit, kit, "refundable" fee, with an amount | Offline | Serious | v0.1 |
| `payment_details` | A UPI ID, bank account, IFSC or payment link inside an offer | Offline | Serious | v0.1 |
| `easy_money` | Paid "tasks" (liking videos, rating products), pay per day for little work, "recharge to unlock" earnings | Offline | Serious | v0.1 |
| `sensitive_request` | Asks for an OTP, a card PIN, a password or banking login (serious); or for Aadhaar or PAN copies before any interview (caution) | Offline | Serious or caution | v0.1 |
| `free_mail_sender` | A company offer sent from, or asking replies to, Gmail, Yahoo, Outlook, Rediff and similar | Offline | Caution | v0.1 |
| `brand_impersonation` | Names a well-known employer, but the sender or link domain is not one of that employer's official domains | Offline (curated list of official domains) | Serious | v0.1 |
| `lookalike_domain` | A domain that imitates a known employer's domain (a brand name plus words like `-careers` or `-hr` on another domain, near-misspellings) | Offline | Serious | v0.1 |
| `company_ids` | CIN format and what it encodes (listed or unlisted, state, incorporation year, company type); GSTIN and PAN check digits; the PAN inside the GSTIN matching the stated PAN; the GSTIN state matching the address | Offline (python-stdnum for GSTIN and PAN, own CIN parser) | Serious for a failed check digit; caution for a recent incorporation or a mismatch | v0.1 |
| `pressure_language` | "Accept within 24 hours", "limited seats", "do not share this", "final reminder" | Offline | Caution | v0.1 |
| `chat_only_process` | Selected without an interview, or joining and onboarding done only over WhatsApp or Telegram | Offline | Caution | v0.1 |
| `government_claim` | Claims to be a government, AICTE or ministry internship; points to PIB Fact Check and the AICTE portal | Offline | Caution | v0.1 |
| `risky_links` | Link shorteners, Google Forms asking for "registration", `.apk` downloads, `upi://` and payment-gateway links | Offline | Serious for payment or APK links, caution for the rest | v0.1 |
| `missing_identity` | A formal letter with no company address, no website and no registration number | Offline | Caution | v0.1 |
| `pdf_metadata` | PDF made with an online design tool, or edited after it was created | Offline | Info only, never a warning on its own | v0.1 |
| `email_auth` | SPF, DKIM and DMARC results from the email's own `Authentication-Results` header | Offline (headers) | Caution | v0.1 |
| `domain_age` | Sender, website or signing domain registered recently (under 30 days serious, under 180 days caution) | Online: RDAP through the IANA bootstrap file | Serious or caution | v0.1 |
| `website` | The company domain loads over HTTPS and has a careers, jobs or contact page | Online | Caution, or `unverified` if it does not load | v0.1 |
| `register_match` | The company name and CIN match the MCA master data; status active or struck off | Offline index built from the data.gov.in download | Serious if struck off or mismatched | v0.2 |
| `template_match` | Near-identical text to a known scam letter | Offline (MinHash) | Serious | v0.2 |

That is 25 checks: the 22 built in v0.1 and 3 planned for v0.2 (`pdf_signature`, `register_match`, `template_match`).

**The result, in two lines:**
- **Proof line:**
  - "Signed by example.com": the signature is valid;
  - "Signature does not match": the signature or the signed details failed;
  - "Withdrawn by example.com": the signature is valid, but the company lists the letter as withdrawn;
  - "Could not verify": a signed code was present but could not be checked;
  - "Not signed": there was no signed code.
- **Warning line:**
  - "Serious warning signs": any serious warning;
  - "Some warning signs": one or more cautions;
  - "No warning signs found": otherwise, always followed by "this does not prove the offer is real".

## 7. How the proof works

### The company file

```json
{
  "version": "0.1",
  "updated": "2026-12-08",
  "organisation": {
    "name": "Example Labs Private Limited",
    "cin": "<optional>",
    "careers_page": "https://example.com/careers"
  },
  "email_domains": ["example.com"],
  "phone_numbers": [{ "number": "<+91 hiring line>", "channels": ["call", "whatsapp"] }],
  "agencies": [{ "name": "Example Staffing", "domain": "examplestaffing.example" }],
  "job_portals": ["https://www.linkedin.com/company/<page>"],
  "never_charges_candidates": true,
  "keys": [
    { "kid": "2026-12", "kty": "OKP", "crv": "Ed25519", "x": "<public key, base64url>", "status": "active", "from": "2026-12-01" }
  ]
}
```

- **Key status** is one of three values:
  - `active`: in use;
  - `retired`: no new letters are signed with it, but old ones still verify;
  - `revoked`: the key leaked, so every letter signed with it shows "could not verify; confirm with the company". The signing date inside a letter can't be trusted once a key leaks.
- **The file is public and gets copied.** So it lists shared hiring lines and role addresses, never a staff member's personal number. oJobPub keeps contact data out of its job feed for the same reason (section 15).
- **The name and CIN are the company's own claim.** v0.2 checks them against the MCA master data.

### The signed letter

- **Header:** `{"alg": "EdDSA", "kid": "2026-12", "typ": "hiring-doc+jws"}`.
- **Signed details:** `iss` (the company domain), `jti` (the letter's own ID), `iat` (the date of issue), `doc` (`offer` now; `certificate` in v0.2), `name`, `role`, `start` and, optionally, `pay`.
- **The QR code** holds `https://<verifier>/v#<signed code>`.
  - **It stays out of logs.** The code sits after the `#`, so the browser never sends it in the request line and it never reaches server access logs. The page's script sends it to `/api/v1/verify` in the request body instead.
  - **It doesn't depend on OfferSeal.** Any verifier can read the code: the CLI, another deployment, or someone who pastes it in.
- **Size:** the signature is 64 bytes. With the header, the details and the address, the code is roughly 500 characters, which fits a QR code a few centimetres wide. Step 2 of the build plan tests real print sizes.
- **The QR code reveals nothing new.** The signed details are the ones already printed on the letter.

### How verification works

1. **Read the code:** from a camera scan, a photo, a PDF or a paste. Anything over 4 KB is refused.
2. **Check the header:** refuse anything but `alg: EdDSA`. Also refuse `jku`, `jwk`, `x5u` and `x5c` headers, so a key is never taken from the letter itself.
3. **Fetch the company file:** `iss` must be a plain domain name. OfferSeal fetches `https://<iss>/.well-known/hiring.json` with these limits:
   - HTTPS only;
   - public IP addresses only;
   - redirects only within the same registrable domain, at most 3;
   - a 64 KB cap and a 5-second timeout;
   - the result is cached for 10 minutes.
4. **Verify:** find the key by `kid`, check its status, and verify the signature.
5. **Compare (`claims_match`):** when there is a letter, check that its text carries the signed details.
6. **Check the domain:** run the domain checks on `iss` (age, look-alike, brand impersonation).
7. **Report:** show the result with the domain in large type and the line "This proves who signed it, not that the employer is honest".

### Attacks we expect, and the answers

| Attack | Answer |
|---|---|
| Signing from a look-alike domain | The domain is shown in large type with its age and the look-alike checks; a signature never hides a warning |
| A fake QR code that opens a look-alike "verifier" page that always says "signed" | Students are told to open OfferSeal themselves; the home page also accepts a photo of the QR code or a pasted code |
| A real QR code copied from someone else's letter | The verify page shows the signed name and asks "Is this your name?"; `claims_match` catches it when the letter is uploaded |
| A leaked key | The company revokes it in the file; letters signed with it then show "could not verify" |
| An edited letter with the original QR code | `claims_match` compares the text with the signed details |

## 8. How it is built

```
src/offerseal/
  extract/      text from paste, PDF (pypdf), image (Tesseract), email (stdlib email)
  proof/        hiring.json model and fetch, JWS sign and verify (EdDSA only), QR make and read
  checks/       one module per group of checks; each check is a pure function of the extracted document
  data/         official employer domains, free-mail domains, link shorteners (reviewed, versioned)
  engine.py     runs the checks, builds the report
  report.py     result model (pydantic), proof line, warning line, next steps
  online.py     safe HTTP client shared by the company-file fetch, RDAP and website checks
  cli.py        offerseal check | verify | sign | keys | init
  web/          FastAPI app, Jinja templates, static CSS and JS
eval/           labelled samples, signed-letter fixtures, harness, results
tests/          unit tests per check, proof, engine, API, CLI, the eval gate
```

| Need | Choice | Licence (checked on PyPI, 8 Dec) |
|---|---|---|
| Signing and verifying | cryptography 51 (Ed25519) | Apache-2.0 or BSD-3-Clause |
| Making QR codes | segno 1.6 | BSD |
| Reading QR codes from photos and PDFs | zxing-cpp 3.2 | Apache-2.0 |
| Registrable domains (redirect rule, look-alikes) | tldextract 5.4 | BSD-3-Clause |
| PDF text and metadata | pypdf (not PyMuPDF, which is AGPL) | BSD |
| OCR | Tesseract through pytesseract, installed in the Docker image | Apache-2.0 |
| GSTIN and PAN validation | python-stdnum 2.2 (has `in_.gstin` and `in_.pan`; tested 8 Dec) | LGPL, fine to depend on |
| Fuzzy domain matching | rapidfuzz | MIT |
| HTTP | httpx | BSD |
| Web | FastAPI, Uvicorn, Jinja2, python-multipart | MIT and BSD |
| DSC signatures in PDFs (v0.2) | pyHanko 0.38 | MIT |
| Hosting | Render free web service (Docker, Singapore), CI deploy hook | Free tier |

## 9. Privacy, safety and legal

- **Uploads** are read in memory, size-limited (5 MB) and dropped after the response. Logs record the check IDs and timings, never document text or signed details.
- **The signed code** travels in the URL fragment and the request body, never in the query string.
- **The company file** is fetched by OfferSeal's server, so the company sees OfferSeal's address, not the student's.
- **Private keys:**
  - OfferSeal never holds one.
  - Companies get short instructions: keep the key off shared drives, and here is how to revoke it.
- **Rate limits:** results are rate-limited per client, with the same proxy-aware client address as ArchLens.
- **No verdicts about companies.** Every warning is about the text in front of the user, with the quote shown. A valid signature is a fact about the document, not about the company.
- **Data sources** are used within their terms: data.gov.in under the Government Open Data Licence. There is no scraping of captcha-protected portals; the user gets a link to check there instead.
- **Benchmark data:**
  - scam samples come from public reporting (news, PIB Fact Check, police advisories);
  - genuine samples come only with the owner's consent and with personal details removed;
  - real letters stay out of the public repository, which carries only the synthetic set, the signed-letter fixtures and the harness;
  - the fixtures sign only for reserved example domains (`example.com`, `.example`, `.test`), never for a real company.

## 10. Measuring it

- **Proof fixtures (v0.1):**
  - they cover valid letters and every tampering case in [data-plan.md](data-plan.md) section 7;
  - signature checks are exact, so the target is 100%, and any miss fails CI;
  - the RFC 8037 Ed25519 test vector runs in the tests too.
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
- **The company side,** measured with the pilot companies:
  - the time to publish the file and sign a first letter (target: under 15 minutes);
  - which website hosts can serve the file (for example WordPress, Wix, GitHub Pages and Netlify, whichever the pilots use).

## 11. Success after launch (first 30 days)

- **Checks run:** 100 or more, from 30 or more different people (counted without storing documents).
- **Companies:** 3 real domains publishing `hiring.json`, for example pilot startups, a placement cell or a student club that issues internship letters.
- **Partners:** one placement cell or student club using it.
- **Accuracy:** a public write-up of the real-set results, with every miss turned into a test.

## 12. Timeline

Building starts when the author says so. OfferSeal is a personal project for now.

| Phase | Work | Size |
|---|---|---|
| One: the prototype | A live link and a CLI: signed letters, official channels, and the seven most common warning checks on pasted text ([phase-1-plan.md](phase-1-plan.md)) | About 38 hours by hand; about two days of Claude Code sessions |
| Two: v0.1 complete | The other nine v0.1 checks, screenshots and email files, the full fixtures and the benchmark gate, the security review, a private beta with 10 classmates and the pilot companies, then going public and a PyPI release ([build-plan.md](build-plan.md)) | About 37 hours by hand |
| v0.2 | Signing in the browser, certificates, the register index, template matching, Hindi and Telugu, an optional LLM | Not estimated yet |

**Known dates:** internship applications from 15 Dec.

**Start asking now** for real samples and pilot companies. Both need other people's time, so they take the longest.

## 13. Risks

| Risk | Handling |
|---|---|
| No company adopts the file | Start with 2 or 3 pilots the author knows. The app hosts a demo issuer. The warning-sign checker works with no adoption at all. |
| A scammer signs from a look-alike domain | The signature proves only who controls the domain. The domain is shown in large type with its age and the look-alike checks, and a signature never hides a warning. |
| A fake QR code points to a fake verifier page | Tell students to open OfferSeal themselves; accept a photo of the QR code or a pasted code on the home page. |
| A company loses or leaks its key | Key rotation and revocation in the file; a revoked key gives "could not verify". |
| A small company's site builder can't serve `/.well-known/` files | Test the pilots' hosts; a DNS TXT record for the key comes in v0.2. |
| The free Render address in printed QR codes changes | The signed code works in any verifier: the CLI, any deployment, or a paste. |
| A real company is wrongly flagged | Quotes and reasons for every warning, cautious wording, "could not verify" as a normal result, a correction contact. |
| OCR misreads WhatsApp screenshots | Show the text that was read, so the user can fix it and re-run; test on real screenshots. |
| Too few real samples | Start collecting now; publish only what consent allows; be honest about the sample size. |
| Free hosting sleeps | Say so on the page; the CLI works offline. |
| No free LLM key on this account (Gemini 403, Groq sign-in failed) | Rules-only is the default; the LLM is optional and can run locally through Ollama. |
| Scammers adapt | Every reported miss becomes a test and, where useful, a new check. |
| Overclaiming novelty | Claim only what the dated searches in section 15 found; repeat the market check before launch. |

## 14. Needs the author

1. Ask friends and seniors for genuine offer letters, with consent and personal details removed. Only you can do this.
2. Collect scam examples you or classmates have received (screenshots are fine).
3. **Find 2 or 3 pilot issuers:** a startup or small company you or a senior know, a placement cell, or a student club that issues internship letters. Each would publish `hiring.json` and sign a few letters during the beta. I can draft the message.
4. Approve going public at launch (the plan) and a launch date.

## 15. Sources

**Market check, 8 Dec 2026.** These were a handful of web searches, not a full survey.

- **Free warning-sign checkers already exist:**
  - **Websites:**
    - [ScamDekho](https://scamdekho.in/fake-offer-letter-checker), [InternLeaks](https://www.internleaks.in/), [Uncodemy](https://uncodemy.com/tool/fake-offer-letter-checker) and [OfferGuard AI](https://offerai.devtoolstack.in/);
    - [TrustScan AI](https://www.trustscanai.in/offer-letter-verification), which also checks the CIN and the HR email domain.
  - **Open-source projects:** [InternShield](https://github.com/hemant-rank/internshield), [OfferShield](https://github.com/Droquix/offershield) and [OfferCheck](https://github.com/NANDINISHARMA04/OfferCheck).
  - **On a job platform:** [Apna Safety](https://www.businesstoday.in/technology/news/story/apnaco-launches-ai-powered-tool-apna-safety-to-curb-job-scams-in-india-during-festive-hiring-495735-2025-09-25) checks CIN, GST and PAN on Apna's own platform.

  None of them published its accuracy on real offers. Draft 1's line "no dedicated offer-letter checker found" was wrong.
- **Big employers already prove their own offers:**
  - **Digital signatures:** TCS, Cognizant and Tech Mahindra sign their offer letters digitally, as reported in 2014 ([Business Standard](https://www.business-standard.com/article/pti-stories/techm-turns-to-digital-signatures-to-counter-fake-hiring-scams-114010500125_1.html), [People Matters](https://www.peoplematters.in/news/talent-acquisition/digital-signatures-to-deter-job-hoaxes-4059)).
    - **Hard to check on a phone:** an [Adobe community thread](https://community.adobe.com/questions-9/add-signature-validation-support-for-digital-signatures-e-g-indian-aadhaar-pcc-in-adobe-acrobat-reader-for-android-and-linux-ubuntu-1645084) reports that Acrobat Reader on Android and Linux often shows Indian-signed PDFs as unverified.
  - **QR codes:** [Amazon India](https://www.aboutamazon.in/news/amazon-india-news/identifying-and-protecting-against-recruitment-fraud) verifies its letters by QR code.
  - **DigiLocker:** IndianOil issues appointment letters through it ([PSU Connect](https://www.psuconnect.in/psu-news/indianoil-first-psu-digilocker-appointment-letters-secure-job-offers-now-digital)). Becoming a DigiLocker issuer needs approval and an API integration, and the documents must be digitally signed ([Issuer Terms of Use, June 2025](https://img1.digitallocker.gov.in/circulars/termsofuse/DigiLocker-Terms-of-Use-Issuer-june-2025.pdf)). I found no fee information.
- **Paid QR-verification services:** [QR Mark](https://qrmark.com/blog/why-every-hr-team-needs-offer-letter-verification/), [VerifyDoc](https://verifydoc.ai/qr-code-document-verification), [QRCertificates](https://qrcertificates.com/blog/qr-code-document-verification) and [TrustByQR](https://www.trustbyqr.com/).
- **Files on a company's own domain:**
  - **No hiring entry yet:** the [IANA well-known URI registry](https://www.iana.org/assignments/well-known-uris/well-known-uris.xhtml) has 116 entries and no hiring, jobs or careers entry (CSV checked 8 Dec).
  - **The nearest, `ojobpub.json`** ([oJobPub](https://docs.letsemploy.org/ojobpub/specification/), letsemploy.org, Switzerland; registered as provisional in May 2026; spec still a draft): a job-listings feed with no contacts or keys. Its [FAQ](https://docs.letsemploy.org/faq/) leaves contact data out on purpose.
  - **The general idea is not new:** [DIF's `did-configuration.json`](https://identity.foundation/.well-known/resources/did-configuration) links a domain to signing identities, and DKIM and `security.txt` (RFC 9116) publish keys and contacts on a domain. OfferSeal applies the idea to hiring, with a file a small company can write in minutes.
- **Withdrawn offers in 2026:**
  - Oracle withdrew [IIT and NIT offers](https://www.businesstoday.in/technology/story/oracle-revokes-placement-offers-iit-kanpur-fresher-says-he-hit-rock-bottom-right-at-the-finish-line-531658-2026-05-15) and withdrew one developer's offer [twice](https://businesstoday.in/technology/news/story/oracle-revokes-software-developers-job-offer-again-just-5-days-before-joining-date-549817-2026-08-18);
  - over [1,000 freshers](https://www.freepressjournal.in/tech/over-1000-freshers-left-in-limbo-as-tech-mahindra-reportedly-stalls-onboarding) waited on Tech Mahindra.
- **Fake internship certificates:**
  - [IIT Roorkee warned students](https://news.careers360.com/iit-roorkee-fake-internship-scam-warning-third-party-training-fraud-students-launched-global-spark-ihub) in March 2026;
  - the [UGC chief](https://www.patrika.com/education-news/ugc-fake-internship-notice-m-jagdesh-says-trust-nats-and-government-portals-only-19416849) said to trust only government portals.
- **Agencies:** the government's eMigrate register covers overseas recruitment only ([Deccan Herald](https://www.deccanherald.com/amp/story/india%2Fkarnataka%2Fbengaluru%2Ftwo-unlicensed-consultancies-busted-for-fraudulent-overseas-recruitment-in-bengaluru-3743478)).
- **Datasets:** public sets cover [job posts](https://huggingface.co/datasets/Aioshi/smolified-fakejob) and [scam calls](https://www.ijcai.org/proceedings/2026/786); none of Indian offer letters was found.

**For the phase-two checks, read 9 Dec 2026**
- **Big employers' hiring domains** (`src/offerseal/data/brands.json`, each entry with its page):
  - **fraud notices:** HCLTech ("We only send emails from @hcltech.com"), Tech Mahindra (a 2017 PDF), Accenture, Deloitte, Amazon India ("always comes from an @amazon.com email address"), Google, IBM, Reliance Industries;
  - **careers sites only:** Wipro, Cognizant, Capgemini, Microsoft, Genpact.
  - **Left out:** TCS and Infosys (their pages refused automated reads, so check them by hand), and Flipkart, Airtel and LTIMindtree (their email domains weren't confirmed).
- **Lookups and IDs:**
  - RDAP: the [IANA bootstrap file](https://data.iana.org/rdap/dns.json) lists `.in` at `rdap.nixiregistry.in`.
  - GST state codes: the [GST e-invoice master codes](https://einvoice1.gst.gov.in/Others/MasterCodes).
  - The CIN layout: only [Wikipedia](https://en.wikipedia.org/wiki/Corporate_Identification_Number) was read. The official PIB release refused automated reads, so the check only decodes the CIN and never fails one for its state or type.
- **Where `government_claim` points:** [PIB Fact Check](https://factcheck.pib.gov.in) and the [AICTE internship portal](https://internship.aicte-india.org). The PM Internship Scheme portal's address could not be confirmed, so it isn't cited.

**Standards and platform**
- Well-known URIs [RFC 8615](https://www.rfc-editor.org/rfc/rfc8615); JWS [RFC 7515](https://www.rfc-editor.org/rfc/rfc7515); JWK [RFC 7517](https://www.rfc-editor.org/rfc/rfc7517); Ed25519 in JOSE [RFC 8037](https://www.rfc-editor.org/rfc/rfc8037) (Appendix A has the test vectors); `security.txt` [RFC 9116](https://www.rfc-editor.org/rfc/rfc9116).
- Ed25519 in the Web Crypto API: Safari 17 (2023), Firefox 129 (Aug 2024), Chrome 137 (May 2025) ([caniuse](https://caniuse.com/mdn-api_subtlecrypto_sign_ed25519), [IPFS blog](https://blog.ipfs.tech/2025-08-ed25519/)).
- Render free tier: 750 hours a month per workspace, sleeps after 15 minutes idle ([Render docs](https://render.com/docs/free)).

**From Draft 1 (5 Nov and 8 Dec)**
- 5 Nov evidence and competitor scan: `saas-market-research/docs/plan/flagship-offer-verifier.md` section 9 (O1 to O16).
- Tech Mahindra flags letters from free email domains ([Naukri alert](https://companies.naukri.com/tech-mahindra-jobs/alert)). Guides say genuine Indian offers carry CIN, PAN and GSTIN ([Patrika](https://www.patrika.com/en/education-news/alert-job-offer-letter-can-also-be-fake-identify-it-before-getting-trapped-in-a-bad-way-19088322)). A fee case was reported in 2026 ([Business Today](https://www.businesstoday.in/latest/trends/story/company-ko-pocket-money-chahiye-techie-shares-rs23000-internship-offer-letter-but-with-an-unexpected-demand-533454-2026-05-27)). PIB flagged a fake MSME-MCA internship ([CAclubindia](https://www.caclubindia.com/news/msme-mca-internship-claim-false-pib-advises-citizens-not-to-share-personal-information-26659.asp)).
- Company master data: "Registrars of Companies (RoC)-wise Company Master Data" on data.gov.in, monthly, CSV or API, CIN in the `CORPORATE_IDENTIFICATION_NUMBER` column ([data.gov.in](https://www.data.gov.in/resource/registrars-companies-roc-wise-company-master-data)). The listed modified date was 14 Nov 2025; check freshness before v0.2.
- python-stdnum 2.2, LGPL: modules `in_.aadhaar`, `in_.epic`, `in_.gstin`, `in_.pan`, `in_.vid`; GSTIN check digit tested on 8 Dec.
