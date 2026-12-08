# HireProof: sample data plan

How the test data is collected, labelled and kept, so the benchmark is honest and nobody's personal data leaks. It goes with [scope.md](scope.md) section 8 and [build-plan.md](build-plan.md) Phase 6.

## 1. Three kinds of samples

| Kind | What | Where it lives | Can it be public? |
|---|---|---|---|
| **Synthetic** | Messages and letters written by us to match publicly reported scam patterns and ordinary genuine offers | `eval/seed/` in this repository | Yes. Every file says `synthetic: true` |
| **Public-source** | Scam offers that were posted publicly: news articles quoting the message, PIB Fact Check posts, police and cybercrime advisories, company fraud-alert pages, Reddit posts with screenshots | Raw copies in `samples-private/` (ignored by git); in the repository, only a manifest with the source link, date and label | The link list yes; the raw screenshots or text no |
| **Consented** | Genuine and scam offers given by friends, seniors and the author, with permission | `samples-private/` only | No, never committed |

The seed set (synthetic) proves the harness and catches regressions. Only public-source and consented samples count toward accuracy claims.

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

## 5. Targets

| Set | Start | Grow to |
|---|---|---|
| Synthetic seed (`eval/seed/`) | 40 (20 scam patterns, 20 genuine patterns) | 80 |
| Public-source scams | 30 | 150 |
| Consented genuine | 10 | 100 |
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
