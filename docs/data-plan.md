# OfferSeal: sample data plan

How the test data is collected, labelled and kept, so the benchmark is honest and nobody's personal data leaks. It goes with [scope.md](scope.md) section 10 and [build-plan.md](build-plan.md) steps 0, 2 and 7.

## 1. Four kinds of samples

| Kind | What | Where it lives | Can it be public? |
|---|---|---|---|
| **Synthetic** | Messages and letters written by us to match publicly reported scam patterns and ordinary genuine offers | `eval/seed/` in this repository | Yes. Every file says `synthetic: true` |
| **Public-source** | Scam offers that were posted publicly: news articles quoting the message, PIB Fact Check posts, police and cybercrime advisories, company fraud-alert pages, Reddit posts with screenshots | Raw copies in `samples-private/` (ignored by git); in the repository, only a manifest with the source link, date and label | The link list yes; the raw screenshots or text no |
| **Consented** | Genuine and scam offers given by friends, seniors and the author, with permission | `samples-private/` only | No, never committed |
| **Signed-letter fixtures** | Company files, keys and signed codes we make to test the proof checks, valid and tampered | `eval/proof/` in this repository | Yes. They use only reserved example domains, and their keys are test keys, committed on purpose and marked `test-only` |

The seed set (synthetic) proves the harness and catches regressions. The signed-letter fixtures prove the proof checks, which are exact, so they must all pass. Only public-source and consented samples count toward accuracy claims.

## 2. Rules for collecting from the internet

- **Collect by hand, never scrape.** Scraping LinkedIn, WhatsApp, Instagram and X breaks their terms. Reading a public post and saving it for research is fine; automated collection is not.
- **Keep the source.** Record the URL, the date posted and the date collected for every sample.
- **Label carefully:**
  - **`scam_confirmed`:** a fee was demanded and the poster confirms it, the company publicly denied the offer, or PIB, police or the news reported it as fake.
  - **`scam_reported`:** someone says it is a scam, but there is no confirmation. Used for testing, not for headline numbers.
  - **`genuine`:** only from the owner (consented) or an official company template.
- **Remove personal details before saving:**
  - the victim's name, phone number and email;
  - addresses, Aadhaar, PAN and bank details of the victim;
  - signatures and photos of people.

  Keep the scammer's details that are part of the signal (the fee amount, the Gmail address, the UPI ID, the domain), because those are what the checks look for. Replace the victim's details with `[NAME]`, `[PHONE]` and so on.
- **Do not republish.** Raw screenshots and long quotes stay in `samples-private/`. The public repository gets our own rewritten synthetic versions that follow the same pattern, plus the link.
- **Nothing in a synthetic sample may point at a real person or account.** Websites use the reserved `.example` ending (RFC 2606); phone numbers use the `+91 90000 000xx` range; UPI IDs and emails start with `fictional.` or use an `.example` domain. A real company's name may appear only in a scam sample that shows how scammers misuse it, never as the sender of a genuine-looking letter, and the examples page says the company has nothing to do with it.

## 3. Where to look

**Scam examples (public):**
- PIB Fact Check posts on fake internships and government-scheme offers.
- Cyber police and cybercrime.gov.in advisories.
- News reports that quote the message: Business Today, Deccan Chronicle, Telangana Today, Dinamalar (see scope.md sources).
- Company fraud-alert pages: Amazon India, TCS, Infosys, Wipro, Tech Mahindra, Accenture. They describe the scam pattern and name the official domains, which also feeds the official-domain list.
- Reddit: r/developersIndia, r/Indian_Academia, r/IndiaCareers, and posts by students warning others, with screenshots.

**Genuine examples:**
- **The author's own offer letter** (`OneDrive\Documents\Career\Offer letters`, 1 file). Redact it and keep it in `samples-private/` only.
- Friends and seniors, with this consent message:

  > "I'm building a free tool that checks job and internship offers for scam signs. Can I use your offer letter or offer message as a test example? I'll remove your name, contact details, address and salary before using it, it stays private on my laptop, and it's never published. You can say no or ask me to delete it any time."

- Official company sample templates, where a company publishes one.

## 4. Labels and file format

One folder per sample: `eval/seed/<id>/` for synthetic, `samples-private/<id>/` for the rest.

```
sample.txt or sample.pdf or sample.png or sample.eml
meta.json
```

```json
{
  "id": "seed-scam-007",
  "label": "scam_confirmed | scam_reported | genuine",
  "synthetic": true,
  "pattern": "registration fee via UPI after a WhatsApp-only selection",
  "expected_signals": ["fee_request", "payment_details", "chat_only_process"],
  "must_not_fire": [],
  "source": "https://... (for public-source samples)",
  "source_date": "2026-05-27",
  "collected": "2026-12-09",
  "consent": "n/a | yes, from <initials>, <date>"
}
```

`expected_signals` lets the harness score each check separately, not just the overall result. `must_not_fire` catches false alarms on genuine samples (for example, "no fee is charged at any stage").

**Signed-letter fixtures** live in `eval/proof/<id>/`:

```
hiring.json     the company file the fixture's fake server returns (absent when the case is "no file")
code.txt        the signed code, or the verify link that carries it
letter.txt      the letter text, when the case needs claims_match
meta.json       {"id": "proof-007", "case": "pay edited after signing", "synthetic": true,
                 "expected": {"signature": "passed", "claims_match": "warning"}}
```

The test keys sit in `eval/proof/keys/`, and each one is named `test-only-*.pem`.

## 5. Targets

| Set | Start | Grow to |
|---|---|---|
| Synthetic seed (`eval/seed/`) | 60 (32 scams, 28 genuine; 10 of them in Hinglish or Hindi, 5 job posts, and 5 screenshots drawn from text samples by `eval/make_shots.py`) | 80 |
| Public-source scams | 30 | 150 |
| Consented genuine | 10 | 100 |
| Signed-letter fixtures (`eval/proof/`) | about 30 (the cases in section 7) | every new attack we learn of |
| Held out (never tuned on) | 20% of public-source and consented | same share |

## 6. Synthetic seed set: the patterns to cover

**Scam patterns (each tied to a public report):**
- registration, training or "kit" fee;
- refundable security deposit;
- UPI ID or QR code in the letter;
- Gmail sender posing as a big company;
- look-alike domain;
- selection with no interview;
- Telegram-only onboarding;
- "accept within 24 hours";
- fake government or AICTE internship with a Google Form;
- asks for an OTP;
- APK download link;
- work-from-home task scam ("like videos, earn ₹").

**Genuine patterns:**
- a formal letter with CIN, GSTIN, address and an official domain;
- a startup offer by email from a company domain, with no fee and an interview mentioned;
- a campus placement offer;
- a stipend internship with "no fee at any stage";
- an onboarding email asking for documents after joining (must not be flagged as a scam);
- a government internship through the official AICTE portal.

**Hard cases:**
- a genuine letter that mentions "fee" in "no fee is charged";
- a genuine startup using a Gmail address;
- a genuine company with a young domain;
- a scam that uses a real company's CIN.

These exist to show the limits honestly.

## 7. Signed-letter fixtures: the cases to cover

Every fixture signs only for reserved example domains (`example.com`, `*.example`, `*.test`), never for a real company. The look-alike cases imitate `example.com`, not a real employer.

**Must pass:**
- a valid letter, with a code that matches the letter text;
- a valid letter signed with a `retired` key;
- a recruiter number, email domain and agency that the company file lists.

**Must be flagged as "signature does not match":**
- the signed details edited (the pay changed by one digit);
- a code signed with a key the company file does not list;
- a code whose `kid` exists but whose signature was made by another key.

**Must give a `claims_match` warning:**
- a valid code on a letter whose pay or start date was edited;
- a real code copied onto a letter with another person's name.

**Must give "could not verify":**
- a key marked `revoked`;
- no company file (404);
- a company file that times out, is too large or is not valid JSON;
- a redirect to another domain or to a private IP address.

**Must be refused before any fetch:**
- `alg` set to `none`, HS256 or RS256;
- a `jku`, `jwk`, `x5u` or `x5c` header;
- an `iss` that is a URL, an IP address or `localhost`, not a plain domain;
- a code over 4 KB.

**Must give an `official_channels` warning:**
- a WhatsApp number or agency that the company file does not list;
- an offer asking for a fee when the file says `never_charges_candidates`.

**Must show a domain warning alongside a valid signature:**
- a valid code signed from a look-alike domain (`examp1e.test`).
