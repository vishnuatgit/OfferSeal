# OfferSeal API

A small JSON API for the same checks the website runs. It's free and needs no key. Nothing you send is stored or logged.

- **Base URL:** your own server (`http://localhost:8000` when you run `uvicorn offerseal.web.app:app`) or the hosted site.
- **Limit:** 30 POST requests a minute per IP address (`OFFERSEAL_RATE_LIMIT` changes it). Over the limit you get `429` with `Retry-After: 60`.
- **Errors** are JSON: `{"error": "a plain sentence"}`, and for a malformed body also `"detail"` (a list of `loc` and `msg`). `413` means the body is too big, `422` means it's not valid, `500` means something went wrong on our side (no details are given).
- **Never a verdict:** results report warning signs with the words quoted, or a signature check. "Could not verify" is a normal answer.

In Python you can skip HTTP: `import offerseal; offerseal.check_text(...)` (see `src/offerseal/api.py`).

## POST /api/v1/check: check an offer for warning signs

```json
{"text": "Pay Rs. 999 registration fee on UPI to confirm your seat.", "company_domain": "example.com"}
```

| Field | Type | Notes |
|---|---|---|
| `text` | string, up to 100,000 characters | The offer, job post or message |
| `company_domain` | string | Optional. The company's website, so emails and links can be compared with its `hiring.json` |
| `code` | string, up to 8,192 | Optional. An OfferSeal code or verify link from the letter |
| `contacts` | list, up to 10 | Optional. `{"kind": "email" \| "phone" \| "agency" \| "link", "value": "...", "channel": "call" \| "whatsapp" \| "sms" \| "email" \| "telegram"}` |
| `college_domain` | string | Optional. Your college's website, to compare with its `placements.json` |

At least one of `text`, `code`, `contacts` or `company_domain` is needed.

**Answer** (shortened):

```json
{
  "proof": {"kind": "not_signed", "text": "Not signed"},
  "warnings": {"kind": "serious", "text": "Serious warning signs"},
  "checks": [
    {"id": "fee_request", "title": "Money asked of the candidate", "status": "warning", "severity": "serious",
     "why": "Genuine employers do not charge candidates ...", "reason": null,
     "evidence": [{"quote": "Pay Rs. 999 registration fee on UPI to confirm your seat.", "match": "Pay Rs. 999", "start": 0, "end": 11, "note": null}],
     "notes": []}
  ],
  "next_steps": ["..."], "signed": null, "company": null, "notes": [], "confirm_note": "...", "complaint": "...", "disclaimer": "..."
}
```

- `proof.kind`: `signed`, `mismatch` (signature fails, details differ, letter withdrawn or key revoked), `caution` (signed, but the offer's end date has passed), `unverified` or `not_signed`.
- `warnings.kind`: `serious`, `caution` or `none` ("none" never proves an offer is real).
- Each check's `status`: `warning`, `passed`, `unverified` or `not_applicable`; `severity` is `serious` or `caution` for warnings. `evidence[].start` and `end` are character positions in your `text`.
- `signed`: the signed details (`iss`, `kid`, `name`, `role`, `start`, `pay`, `exp` and others) when there is a code.

## POST /api/v1/verify: verify a signed letter

```json
{"code": "<the code or the whole verify link>", "letter_text": "<optional: the letter's text, to compare>"}
```

The answer has the same shape as `/check`. The `signature` check says who signed; `claims_match` compares the signed name, role, start date and pay with `letter_text`.

## POST /api/v1/ats: check a CV against a job

```json
{"cv_text": "...", "job_description": "...", "region": "auto"}
```

`cv_text` up to 100,000 characters, `job_description` up to 20,000, `region` is `auto`, `india` or `abroad`.

To send the CV as a file instead (PDF, Word, text or an image, up to 2 MB), post a form to `/api/v1/ats/file`: `cv` (the file), `job_description` and optionally `region`. The answer is the same, and also checks the file's layout and pictures:

```sh
curl -s localhost:8000/api/v1/ats/file -F cv=@my-cv.pdf -F job_description='Must have: Python, SQL'
```
 The answer lists `match`, `requirements`, `top` (what to fix first), `skim`, `readable`, `suggestions`, `words`, `meaning`, `notes` and more.

## POST /api/v1/screen: screen CVs for a role (multipart form)

```sh
curl -s localhost:8000/api/v1/screen -F jd='Must have: SQL, Python' -F cvs=@cv1.pdf -F cvs=@cv2.pdf
```

`jd` is the job description, or send `must` and `nice` (one skill per line) and optionally `min_cgpa`. `cvs`: up to 20 files (PDF, DOCX or text), 2 MB each. CVs are ranked by how well they show each requirement, with the reason quoted. Requirements about gender, age, religion, caste, marital status or looks are left out and listed in `requirements.left_out`. The answer has `requirements`, `results` (one per CV) and `note`.

## For companies

- `POST /api/v1/qr` with `{"link": "<verify link>"}` returns a PNG QR code.
- `POST /api/v1/qr/batch` with `{"links": [...]}` (up to 200) returns `{"images": ["<base64 PNG>", ...]}`. It counts as one request per 20 links against the limit.
- `POST /api/v1/stamp` (multipart: `file` = the letter PDF, up to 5 MB, and `link`) returns the PDF with the QR code added as an incremental update: the original bytes are unchanged at the start of the file.
- Signing happens on your own computer (the `/sign` page in the browser, or `offerseal sign`); no API ever sees your private key. To change keys, run `offerseal keys rotate --out new-key.pem`.

## Other

- `GET /health`: `{"status": "ok", "version": "...", "commit": "..."}`.
- `GET /.well-known/hiring.json`: the fictional demo company's file. The format is in [hiring-json.md](hiring-json.md).
- `POST /api/v1/feedback`: `{"answer": "yes" | "no", "token": "..."}`, the "Was this right?" buttons. The token comes from a result page; only counts are kept.
