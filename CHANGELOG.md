# Changelog

All notable changes. Dates are when the version was released.

## 0.1.0 (unreleased)

The first release: proof first, warning signs second.

**For people hiring**
- `hiring.json`: a small file at `/.well-known/hiring.json` with a company's signing keys and official hiring emails, numbers, agencies and portals (spec draft 0.1, JSON Schema).
- A form at `/companies` that builds the file, and refuses a private key pasted by mistake.
- Signed offer letters: an Ed25519 signature over the candidate's name, role, start date and pay, printed as a QR code with a verify link.
- The `offerseal` command line: `keys new`, `sign`, `verify`, `check`.

**For people getting hired**
- Verify a signed letter by scanning its QR code with a phone camera, uploading a screenshot or pasting the code. A letter edited after signing is caught and the changed field named.
- Check any offer, signed or not: paste text, or upload a PDF, screenshot, photo, Word file, text file or email (.eml). Images are read with OCR, including dark-mode chat screenshots.
- 22 checks that quote the words that triggered them, including fees, UPI IDs and bank details, OTP and ID requests, task scams, free-mail senders, look-alike domains, brand impersonation, pressure and secrecy, chat-only hiring, risky links, government claims, company IDs, domain age and the company website. OfferSeal never calls a company a fraud: "could not verify" is a normal result.
- Check a recruiter's number, email, agency or link against the company's official list.
- English, Hinglish and basic Hindi (Devanagari) wording.

**Everywhere**
- Offer letters are processed in memory, never stored and never logged.
- A JSON API (`/api/v1/check`, `/api/v1/verify`) and a Python library (`offerseal.check_text`, `check_file`, `verify`).
- 40 synthetic samples and an accuracy gate in CI.
