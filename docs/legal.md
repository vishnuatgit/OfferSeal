# Legal and ethics

The rules OfferSeal follows so that it stays on safe legal and moral ground. This records the project's own choices, checked on 11 Dec 2026. It is not legal advice.

## 1. Code and licences

- OfferSeal is MIT licensed (`LICENSE`).
- Every runtime dependency uses a permissive licence: MIT, BSD, Apache-2.0, PSF, MIT-CMU (Pillow) or MIT-0. Checked from the installed packages' own metadata on 11 Dec 2026.
- Two are weak copyleft and are used unmodified, which their licences allow inside an MIT project:
  - `python-stdnum` (LGPL), imported as a normal library.
  - `certifi` (MPL-2.0), the certificate list, used as shipped.
- No GPL or AGPL code runs in the service. PyMuPDF (AGPL) is avoided; pypdf is used instead.
- Tesseract OCR (Apache-2.0) is installed in the Docker image from the operating system's packages, with its own licence files.
- No outside fonts, icon sets or images: the icons and pictures were drawn for this project.

## 2. Company names

- OfferSeal is independent. It is not linked to, paid by or approved by any company it names. The footer and the About page say so.
- A company's name appears only to identify it, for example: "this letter uses a well-known name with a website that isn't the company's own".
- Each official website in `src/offerseal/data/brands.json` comes from that company's own careers or fraud-alert page, with the page and the date it was read. A company is listed only when its own page names the domain.
- OfferSeal never calls a company, recruiter or person a fraud. It reports signals with quoted evidence, and "could not verify" is a normal result. This keeps it factual and fair to employers whose names scammers misuse.

## 3. Samples and test data

- All samples in the repository are synthetic and labelled as such. Real samples stay in `samples-private/` and are never committed.
- Nothing in a synthetic sample points at a real person or account:
  - websites use the reserved `.example` ending ([RFC 2606](https://www.rfc-editor.org/rfc/rfc2606), 1999);
  - phone numbers use `+91 90000 000xx`;
  - UPI IDs start with `fictional.`;
  - Telegram links use a hyphen, which a real Telegram username cannot contain.
- A real company name appears in a sample only to show how scammers misuse it.
- Real offer letters are used only with the owner's consent (see `docs/data-plan.md`). Nothing is scraped from LinkedIn, WhatsApp, Instagram, X or captcha-protected portals.

## 4. Personal data

India's Digital Personal Data Protection Act, 2023 governs digital personal data. Its rules were notified on 13 Nov 2025, with some parts starting later ([Bar & Bench, read 11 Dec 2026](https://www.barandbench.com/view-point/meity-notifies-final-digital-personal-data-protection-rules-2025)). OfferSeal keeps its part of that small by holding almost nothing:

- Offer letters, CVs, photos and messages are read in memory to give the result, then thrown away. They are never stored or logged.
- The only things saved are counts with no personal data: checks run, kinds of warning sign, yes or no answers to "Was this right?".
- Visitors' IP addresses are held in memory for about a minute, only for rate limiting, and are never written down. Access logs are off.
- The CV screener is for companies screening their own applicants. The company stays responsible for having those CVs lawfully; the page reminds them.
- A college's recruiter list (`placements.json`) holds company names and domains only. The `/college` page and the spec tell placement cells never to put students' names, results or packages in it, and to give a shared contact, not a staff member's own. The college's website, if a student gives it, is remembered in their browser only.
- The Telegram bot's messages pass through Telegram, under Telegram's terms. The About page says so.

## 5. To do by hand before launch

- Search the name "OfferSeal" on IP India's public trade mark search (free, behind a captcha, so not automated). A web search on 11 Dec 2026 found no product with that name.
- Read the terms of Render, Neon and Telegram's Bot API when setting each one up.
