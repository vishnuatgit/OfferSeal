# hiring.json and signed hiring documents

Specification, draft 0.1, 9 Dec 2026. MIT licence. Anyone may implement it; OfferSeal is one verifier among any number.

The key words MUST, MUST NOT, SHOULD and MAY are used as in RFC 2119.

## 1. The company file

A company publishes one JSON file at:

```
https://<company domain>/.well-known/hiring.json
```

It MUST be served over HTTPS with a valid certificate, SHOULD be served as `application/json`, and MUST be no larger than 64 KB. It is public: it MUST NOT contain a staff member's personal phone number or email address.

Machine-readable schema: [hiring.schema.json](hiring.schema.json). Example: [examples/hiring.json](examples/hiring.json).

| Field | Type | Required | Meaning |
|---|---|---|---|
| `version` | string | yes | `"0.1"` |
| `updated` | date, `YYYY-MM-DD` | no | When the file last changed |
| `organisation.name` | string | yes | The organisation's name, as the company states it |
| `organisation.cin` | string | no | Corporate Identification Number (a claim; not checked in 0.1) |
| `organisation.careers_page` | URL | no | The official careers page |
| `email_domains` | array of domains | no | Domains hiring email comes from. Subdomains count as listed |
| `phone_numbers` | array | no | `{ "number": "+91 …", "channels": ["call", "whatsapp", "sms"] }`. Shared hiring lines only |
| `agencies` | array | no | `{ "name": "…", "domain": "…" }`: agencies the company works with |
| `job_portals` | array of URLs | no | The company's own pages on job portals |
| `never_charges_candidates` | boolean | no, default `false` | `true` promises the company never asks candidates for money |
| `keys` | array of JWK | yes, to sign | Public signing keys, below |
| `withdrawn_letters` | array of strings | no | The `jti` of each letter the company has taken back (at most 1,000, each at most 64 characters). Withdraws one letter without revoking its key |

Unknown fields MUST be ignored by verifiers, so later versions can add fields.

### Keys

Each key is an Ed25519 public key as a JWK (RFC 7517, RFC 8037) with two extra members:

```json
{ "kid": "2026-12", "kty": "OKP", "crv": "Ed25519", "x": "<32 bytes, base64url>", "status": "active", "from": "2026-12-01" }
```

| `status` | Meaning for verifiers |
|---|---|
| `active` | In use. Letters verify. |
| `retired` | No new letters are signed with it. Letters signed earlier still verify. Add `"until": "YYYY-MM-DD"`, its last signing day, and verifiers then refuse letters dated later. |
| `revoked` | The key leaked. Every letter signed with it MUST show a warning ("key revoked; confirm with the company"), whatever its date, because a leaked key can sign any date. |

`kid` is at most 64 characters and unique within the file. A file SHOULD list at most 20 keys.

**Roles (optional).** A key may also say who holds it and what it may sign, so a company can give a recruiter or an agency a key of its own with only the rights it needs:

| Member | Meaning |
|---|---|
| `holder` | Who holds the key, at most 100 characters, such as `"HR team"` or an agency's name. Verifiers show it with the result. |
| `docs` | The kinds of document the key may sign: any of `"offer"`, `"interview"`, `"certificate"`. Absent means any kind. |

```json
{ "kid": "agency-2026", "kty": "OKP", "crv": "Ed25519", "x": "…", "holder": "Example Staffing", "docs": ["interview"] }
```

If an agency's key leaks, it can still only sign interview invitations: an offer signed with it does not verify.

## 2. The signed document

A signed hiring document is a JWS in compact serialisation (RFC 7515): `base64url(header) . base64url(payload) . base64url(signature)`.

**Header** (exactly these members; others are refused):

```json
{ "alg": "EdDSA", "kid": "2026-12", "typ": "hiring-doc+jws" }
```

**Payload** (the signed details):

| Claim | Type | Required | Meaning |
|---|---|---|---|
| `iss` | string | yes | The company domain where `hiring.json` lives. A plain lower-case domain: no scheme, path, port, IP address or `localhost` |
| `jti` | string | no | The letter's own ID |
| `iat` | integer | no | Issue time, seconds since 1970 (UTC) |
| `doc` | string | no | `"offer"` (the default) or `"interview"`; `"certificate"` is reserved for 0.2 |
| `name` | string | yes | The candidate's name, exactly as printed on the letter |
| `role` | string | yes | The role, as printed |
| `start` | date, `YYYY-MM-DD` | yes | The start date |
| `pay` | string | no | The pay, as printed (for example `"INR 25,000 per month"`) |
| `pdf_sha256` | string | no, with `pdf_bytes` | SHA-256 of the letter's original PDF, base64url without padding (43 characters) |
| `pdf_bytes` | integer | no, with `pdf_sha256` | The original PDF's size in bytes |
| `exp` | integer | no | When the offer ends (Unix time, later than `iat`); after it, verifiers say the offer has ended |

A code SHOULD sign at least `name` and one of `role`, `start` or `pay`; a code that signs less could belong to any letter, and verifiers SHOULD say so.

**Sealing the file itself.** When the QR code is stamped onto the letter's PDF, the stamp is added as a PDF incremental update, so the original bytes stay unchanged at the start of the file. `pdf_sha256` and `pdf_bytes` then describe that original. A verifier holding the PDF checks that its first `pdf_bytes` bytes have this SHA-256, and that the whole file is exactly that original with this same stamp applied again (the stamp is repeatable). If so, every page and word is what the company sealed. If not, it says so without calling the letter edited: saving or printing a PDF again changes its bytes too.

String claims SHOULD be at most 300 characters. The signed details MUST be ones already printed on the letter, so the QR code reveals nothing new.

**The QR code** holds a verify link with the code after `#`:

```
https://<any verifier>/v#<compact JWS>
```

The code sits in the URL fragment so browsers never send it to the verifier's server in the request line, and it never reaches access logs. A verifier's page reads it in the browser and sends it in a request body. The whole code MUST be at most 4 KB; a typical one is about 500 characters.

## 3. Verifying

A verifier MUST do these steps in order and stop at the first failure:

1. **Read the code** from the link fragment, a paste, or the letter. Refuse anything over 4 KB.
2. **Check the header.** `alg` MUST be `EdDSA`. Refuse any `jku`, `jwk`, `x5u`, `x5c` or `crit` member: keys are never taken from the code. `typ`, if present, MUST be `hiring-doc+jws`. `kid` MUST be present.
3. **Check `iss`.** It MUST be a plain domain name. No network request is made before this step passes.
4. **Fetch the company file** from `https://<iss>/.well-known/hiring.json`: HTTPS only; connect only to public IP addresses (checked on the address actually connected to); follow at most 3 redirects, each within the same registrable domain; stop at 64 KB or 5 seconds. Verifiers MAY cache the file for up to 3 minutes, so a revoked key or withdrawn letter shows quickly.
5. **Find the key** by `kid`. Not listed: the signature does not match. `revoked`: key revoked (a warning). If the key lists `docs` and the code's `doc` (default `"offer"`) is not one of them, the signature does not match: the key isn't allowed to sign that kind of document.
6. **Verify the Ed25519 signature** over `base64url(header) . base64url(payload)`.
7. **Check the letter is not withdrawn:** if the code's `jti` is in `withdrawn_letters`, the letter is withdrawn. Then, if `exp` has passed, the offer has ended: the letter is genuine but no longer open.
8. **Compare the signed details with the letter**, when the letter's text is available: name and role as whole words (after Unicode NFKC and case folding), start date (in any common date format) and pay (by its digits). If the code carries `pdf_sha256` and the PDF itself is given, check the file as above.
9. **Show the result** with the signing domain prominent, and the statement that a signature proves who signed, not that the employer is honest.

**Results:**

| Result | When |
|---|---|
| Signed by `<iss>` | Steps 1 to 6 pass |
| Withdrawn by `<iss>` | The signature is valid, but the company lists the letter's `jti` in `withdrawn_letters` |
| Key revoked by `<iss>` | The key is marked `revoked` |
| Signed by `<iss>`, but the offer ended | The signature is valid, but `exp` has passed (a caution, not a mismatch) |
| Signature does not match | A refused header, a key not in the file, a key not allowed to sign this kind of document, a date outside the key's dates, or a signature that fails |
| Could not verify | The code is malformed or too large, `iss` is not a domain, or the file cannot be fetched or parsed |
| Not signed | There is no code |

## 4. Security notes

- **Only one algorithm.** Accepting only EdDSA rules out algorithm-confusion attacks (`alg: none`, HMAC with a public key).
- **The trust anchor is the domain.** A valid signature from `examp1e-careers.in` is still valid. Verifiers SHOULD show the domain in large type and run look-alike and domain-age checks on it.
- **Copied codes.** A genuine code can be pasted onto another letter. Verifiers SHOULD show the signed name and ask "Is this your name?", and compare with the letter's text when they can.
- **Private keys** stay on the company's own computer. Revoke a leaked key in the file and make a new one.
- **The file itself is not signed.** Someone who takes over the company's web host or DNS can add their own key. Verifiers SHOULD say when the signing key is new (its `from` date, or when the verifier first saw it in a file it already knew, is within the last 14 days) and ask the reader to confirm with the company. Companies SHOULD add a new key a little before they need it.

## 5. Test vectors

- The Ed25519 JWS example in RFC 8037 appendix A.4 MUST verify.
- `eval/proof/` in this repository holds 28 signed-letter fixtures (synthetic, for `example.com` and `.test` domains only) covering every case above, each with the expected result in `meta.json`.

## 6. Changes

- **0.1** (9 Dec 2026): first draft.
- **0.1** (11 Dec 2026): keys may carry `until`, `holder` and `docs`; `doc` may be `"interview"`.
- **0.1** (11 Dec 2026, last): the optional `exp` claim; a revoked key is a warning; cache up to 3 minutes.
- **0.1** (11 Dec 2026, later): `withdrawn_letters`; the optional `pdf_sha256` and `pdf_bytes` claims that seal the PDF file; names compared as whole words.
