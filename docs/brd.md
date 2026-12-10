# OfferSeal: business requirements (BRD)

Version 1.0, 9 Dec 2026. Covers v0.1, with phase one (the prototype) marked. The detailed design is in [scope.md](scope.md); the evidence behind every market claim is in its section 15, with dates.

## 1. Problem statement

**A student holding a job or internship offer in India cannot prove who sent it.**

- Letterheads, logos, email signatures and "authorised partner" claims are easy to copy.
- Big employers prove their own offers (digital signatures, QR codes, DigiLocker). Small companies and startups, who hire most freshers, have no free way to do the same, so their genuine offers look just like scams.
- The free tools that exist only guess from warning signs. None publishes its accuracy, and most want the student to upload a document full of personal data.

The cost falls on students: registration fees, "refundable" deposits and OTPs lost to fake offers, and genuine offers turned down out of doubt.

## 2. Solution

A free, open way for any company to make its offers checkable, plus a checker for offers that carry no proof.

| Part | What it is | Who uses it |
|---|---|---|
| **Company file** | `/.well-known/hiring.json` on the company's own domain: its public signing keys and its official hiring emails, numbers, agencies, and "we never charge a fee" | Companies publish; anyone reads |
| **Signed letters** | The letter's details (name, role, start date, pay) signed with Ed25519 (JWS) and printed as a QR code | Companies sign; students scan |
| **Verifier** | Scan or paste a code: see the signing domain, the signed details and whether the letter changed. Check a recruiter's number or email against the company file | Students, parents, placement cells |
| **Warning-sign checker** | For offers with no proof: fees, payment details, OTP requests, free-mail senders, pressure, chat-only hiring, risky links, each quoted from the text | Students |

**Principles:** proof before guesses; never a verdict about a company; nothing stored; free and open (MIT, open standards, no accounts, no vendor).

## 3. Objectives and measures

| Objective | Measure | Target | Phase one status (9 Dec 2026) |
|---|---|---|---|
| Proof is exact | Signed-letter fixtures with the expected result | 100% | 28 of 28 (synthetic) |
| Catch common scams | Recall on scam samples | 0.9 or higher on the real set (v0.2) | 10 of 10 on the synthetic seed set; not a real-world claim |
| Don't alarm genuine offers | False alarms on genuine samples | 0.1 or lower on the real set | 0 of 10 on the synthetic seed set |
| Free to run | Cost per check | ₹0 | ₹0 (Render free tier, no paid API) |
| Easy for companies | Time to publish the file and sign a first letter | Under 15 minutes | 3 CLI commands; to be timed with pilot companies |
| Adoption, first 30 days after launch | Checks run; companies publishing | 100 checks from 30 people; 3 real domains | After launch |

## 4. Stakeholders

| Stakeholder | Need |
|---|---|
| Students and freshers (primary) | Know, on a phone and in seconds, whether an offer or recruiter is real, without handing over personal data |
| Small companies and startups | Look as trustworthy as big employers, at no cost and without a vendor account |
| Placement cells and student clubs | Confirm offers and recruiter contacts; issue checkable letters |
| Parents | A plain answer they can understand |
| The author | A working, honest portfolio project; zero running cost |

## 5. Scope

| In v0.1 | Phase one (prototype) | Phase two | Out of scope |
|---|---|---|---|
| `hiring.json` spec, JSON Schema, example | Yes | | |
| Signing and verifying (CLI, web, API) | Yes | | Signing in the browser (v0.2) |
| QR codes as PNG and SVG; demo issuer | Yes | | |
| Inputs: pasted text, text PDFs | Yes | | |
| Inputs: screenshots (OCR), `.eml`, QR codes from photos | | Yes | |
| 10 checks: 3 proof + 7 warning signs | Yes | | |
| 9 more checks: brand, look-alike, company IDs, domain age, website, government claim, missing identity, PDF metadata, email authentication | | Yes | |
| 40 seed samples, a real set, a CI gate on the benchmark | 20 seed, harness, no gate | Yes | |
| Company page that builds `hiring.json` from a form | | Yes | |
| Accounts, a database, a company registry, "verified" badges | | | Never |

## 6. Business requirements

| ID | Requirement | Phase |
|---|---|---|
| BR-1 | A company can publish its hiring keys and channels on its own domain without any OfferSeal account. | 1 |
| BR-2 | A company can sign an offer letter's details and print the signature as a QR code, using free tools on its own computer. | 1 |
| BR-3 | A student can scan the QR code with a phone camera and see the signing domain, the signed details, and whether the letter matches them. | 1 |
| BR-4 | A student can check whether a phone number, WhatsApp number, email address or agency is one the company lists. | 1 |
| BR-5 | A student can paste an offer, or upload a text PDF, and see each warning sign with the exact words that triggered it. | 1 |
| BR-6 | The product never calls a company a fraud. It reports signs about the document, and "could not verify" is a normal result. | 1 |
| BR-7 | Nothing a user sends is stored or logged. | 1 |
| BR-8 | Anyone can verify a letter without OfferSeal, from the open spec. | 1 |
| BR-9 | Running cost stays at ₹0. | 1 |
| BR-10 | Accuracy is measured on labelled samples and published, with synthetic numbers labelled as synthetic. | 1 (harness), 2 (real set) |

## 7. Functional requirements (phase one)

| ID | Requirement | Meets | Where |
|---|---|---|---|
| FR-1 | `offerseal keys new` makes an Ed25519 key and refuses to overwrite one | BR-2 | `src/offerseal/cli.py` |
| FR-2 | `offerseal init` writes a valid `hiring.json` | BR-1 | `cli.py`, [hiring-json.md](hiring-json.md) |
| FR-3 | `offerseal sign` outputs the code, the verify link, and QR codes as PNG and SVG | BR-2 | `cli.py`, `proof/qr.py` |
| FR-4 | `offerseal verify` checks a code or link, online or offline with `--key-file` | BR-3, BR-8 | `cli.py`, `proof/verify.py` |
| FR-5 | Only EdDSA is accepted; keys are never taken from the code (`jku`, `jwk`, `x5u`, `x5c`); codes over 4 KB are refused; the issuer must be a plain domain | BR-3 | `proof/jws.py` |
| FR-6 | The company file is fetched over HTTPS only, from public addresses only, with redirects only within the same site (max 3), 64 KB, 5 s, cached 10 minutes | BR-3 | `online.py`, `proof/company.py` |
| FR-7 | Key status `active`, `retired` (still verifies) and `revoked` (could not verify) | BR-3 | `proof/verify.py` |
| FR-8 | `claims_match` compares the signed name, role, start date and pay with the letter's text | BR-3 | `checks/proof.py` |
| FR-9 | `official_channels` compares emails, numbers, agencies and links with the company file, and flags a fee when the file says the company never charges one | BR-4 | `checks/proof.py` |
| FR-10 | Seven warning checks, each quoting its evidence and tested on a hit, a near miss, empty input and Hinglish | BR-5, BR-6 | `checks/signs.py` |
| FR-11 | Web pages: check an offer, verify a letter (`/v`, code read from the URL fragment), check a recruiter, for companies, about, demo | BR-3 to BR-5 | `web/` |
| FR-12 | API: `POST /api/v1/check`, `POST /api/v1/verify`, `GET /health` | BR-8 | `web/app.py` |
| FR-13 | A demo issuer: the app serves its own `hiring.json` for "OfferSeal Demo Labs (fictional)", a genuine letter and one edited after signing | BR-3 | `web/demo.py` |
| FR-14 | A harness prints fixture results, recall and false alarms, all labelled synthetic | BR-10 | `eval/run.py` |

## 8. Non-functional requirements

| Area | Requirement |
|---|---|
| Privacy | Documents in memory only (uploads never spool to disk); logs hold check IDs and timings only, proven by a log-capture test; the signed code travels in the URL fragment and request bodies, never the query string; no cookies, analytics or third-party assets |
| Security | Strict CSP with no inline script or style, HSTS, nosniff, `frame-ancestors 'none'`, no referrer; per-client rate limit (proxy-aware); 5 MB body cap; output escaped; non-root container; pinned dependencies and base image; `pip-audit` in CI |
| Usability | Works at phone width; plain language; every form works without JavaScript; one result in two lines (proof, warnings) with next steps |
| Accessibility | Semantic HTML, labelled fields, visible focus, colour never the only signal, reduced-motion respected, dark mode |
| Performance | A check with no network fetch answers in well under a second; a fetch is capped at 5 s |
| Cost and licence | Free tiers only; MIT; no AGPL dependencies (pypdf, not PyMuPDF) |
| Portability | Python 3.11 and 3.12; Docker; any verifier can implement the spec |

## 9. Assumptions and constraints

- Companies control their domain's website well enough to place a file under `/.well-known/`.
- Students have a phone with a camera that opens links from QR codes.
- The project is built and run by one person, at no cost; the repository is private until v0.1, then public.
- Scam samples come from public reporting and genuine ones only with consent ([data-plan.md](data-plan.md)); phase one uses synthetic samples only.

## 10. Risks

| Risk | Mitigation |
|---|---|
| A scammer signs from a look-alike domain | The domain is shown in large type; look-alike and domain-age checks arrive in phase two; a signature never hides a warning |
| A fake "verifier" page behind a QR code | Students are told to open OfferSeal themselves; pasting a code works too |
| A real code copied onto another letter | The verify page asks "Is this your name?"; `claims_match` catches it when the letter is given |
| A company's key leaks | It marks the key `revoked`; letters then show "could not verify" |
| Rules tuned on synthetic data look better than they are | Every number is labelled synthetic; the real set and a held-out split come in phase two |
| Few companies publish a file at first | The warning-sign checker gives value on its own; "Not signed" is never shown as a warning |

## 11. Phase one acceptance

| Criterion | Status |
|---|---|
| Empty package installs; CI runs lint, tests on 3.11 and 3.12, `pip-audit` | Done |
| 20 synthetic seed samples load | Done |
| Every signed-letter fixture gives its expected result; RFC 8037 vector passes | Done (28 fixtures) |
| A letter signed by the CLI verifies against a local test server | Done (test) |
| No request goes to a private or loopback address | Done (test) |
| Each warning check has 4+ tests; none fires on the genuine seeds; every warning quotes its evidence | Done |
| Pages and API tests pass; pages work at phone width | Done |
| Harness prints synthetic numbers; README shows them | Done |
| A push to `main` deploys; a phone scan of the demo QR shows the signed result on the live link | Waiting on the author: Render setup (see README) |

## 12. Glossary

- **JWS:** JSON Web Signature (RFC 7515), the signed-code format. **JWK:** JSON Web Key (RFC 7517), how public keys are published. **EdDSA / Ed25519:** the only signature algorithm accepted (RFC 8037).
- **Well-known URI:** a fixed path on a domain, `/.well-known/…` (RFC 8615).
- **`iss`:** the issuer, the company domain inside a signed code. **`kid`:** the key ID.
- **Proof line / warning line:** the two lines every result starts with.
