# OfferSeal for companies

How a company seals its offer letters, from one letter to a whole batch from its HR system. The format itself is in [hiring-json.md](hiring-json.md).

## 1. Publish your hiring file

Make a key on the `/sign` page (it stays in your browser; save the `.pem` file it downloads), then make `hiring.json` with the form on `/companies` and put it at `https://<your domain>/.well-known/hiring.json`. Check it with `/companies/check`.

## 2. Seal one letter

On `/sign`, open your key file, fill in the candidate's name, role, start date and pay (and, if you like, the date the offer is open until), and seal. Print the QR code on the letter, or choose the letter's PDF to have the code stamped on its last page. The key and the QR code stay in your browser; only stamping sends the PDF and its link to OfferSeal, which drops them at once.

## 3. Seal a batch from your HR system

Most HR systems (and any spreadsheet) can export the people you're hiring as a CSV file. OfferSeal needs these columns, in any order, with this first row:

| Column | What goes in it | Example |
|---|---|---|
| `name` | The candidate's name, as on the letter | Asha Rao |
| `role` | The role, as on the letter | Data Analyst Intern |
| `start` | Start date, YYYY-MM-DD | 2027-01-11 |
| `pay` | Pay, as on the letter | INR 25,000 per month |
| `open_until` | Optional: the last day the offer is open, YYYY-MM-DD | 2027-01-31 |

From your HR system's export:

1. Export the new hires (or offers sent) to Excel or Google Sheets.
2. Keep only these columns and rename their headings to the names above. Delete the rest: OfferSeal needs nothing else, and the less a file holds, the less it can leak.
3. Format the date columns as `YYYY-MM-DD` (in Excel: Format Cells, Custom, `yyyy-mm-dd`).
4. Save as **CSV UTF-8** (so names in any script survive), at most 200 rows a file.
5. On `/sign`, open your key file, then choose the CSV under "Seal many letters from a spreadsheet".

You get a ZIP with a QR code for each letter (`001-asha-rao.png`, ...) and `links.csv` with each letter's ID and verify link. Everything happens in your browser: the CSV is never sent anywhere.

From the command line, `offerseal sign` seals one letter at a time, so a script can loop over the same CSV.

## 4. Keys: rotating, revoking, new-key notices

- **Rotate** a key every year or two: `offerseal keys rotate --hiring hiring.json --out new-key.pem`. The old key is kept as retired, so letters it signed stay valid.
- **Revoke** a key that has leaked: set its `status` to `revoked`. Every letter it signed then shows a warning within 3 minutes.
- **New keys show a notice.** For two weeks after a key is added (by its `from` date, or from when OfferSeal first saw it in your file), students see "The key is new" and are asked to confirm the offer with you. Someone who took over your website could add their own key, and this is how students find out. Add new keys a little before you need them.

## 5. DigiLocker

DigiLocker lets registered organisations "issue" documents straight into a person's DigiLocker account. Read 11 Dec 2026:

- **Who can issue.** NeGD's Partner Organisation Onboarding SOP (5 June 2024) lists "All private Organizations" among the entities that can become partners. It also requires registration in India (MCA, MSME, Startup India and others), a working website, official-domain email addresses, CIN, GSTIN, PAN or Udyam checks, and "an authorization from the appropriate governmental regulatory bodies to issue and authenticate documents for citizens of India". Source: [Partners-SOP.pdf](https://cf-media.api-setu.in/resources/Partners-SOP.pdf), listed on [apisetu.gov.in/digilocker](https://apisetu.gov.in/digilocker).
- **What issued documents must be.** The Issuer Terms of Use (updated 2 June 2025) say documents must be "digitally signed and at par with physical documents ... and/or in a verifiable format as prescribed by DigiLocker standards", and that "Responsibility for the content and validity of issued documents rests solely with the Issuer". Source: [DigiLocker Terms of Use for Issuers](https://cf-media.api-setu.in/resources/DigiLocker-Terms-of-User-Issuer-june-2025.pdf).

**Can the two be used together?** Yes. They don't compete:

- An OfferSeal QR code is part of the letter itself. A sealed PDF can be shared any way, DigiLocker included, and the code still checks against the company's own `hiring.json`.
- DigiLocker issuing is a formal onboarding with an integration and, per the SOP, regulatory authorization to issue documents. Few small companies or startups hiring interns will have that. OfferSeal needs only a domain and costs nothing.
- Not confirmed: whether DigiLocker changes a PDF's bytes when it is issued. If it does, the sealed-file fingerprint (`pdf_sha256`) would no longer match, though the signature would still verify. Test this before relying on both.
