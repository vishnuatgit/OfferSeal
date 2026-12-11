# Security

## Reporting a problem

Please report a vulnerability privately: [open a private report](https://github.com/vishnuatgit/OfferSeal/security/advisories/new) (on this repository's **Security** tab, choose **Report a vulnerability**). Don't open a public issue for it, and don't include real offer letters or personal data. You'll get a reply within 7 days.

## Supported versions

Only the latest release and the live site get security fixes.

## What OfferSeal protects

| Asset | Protection |
|---|---|
| Offer letters and messages | Read in memory, never stored, never logged; uploads capped at 5 MB and kept off disk; API errors name the bad field, never echo its value |
| Signed codes | Sent in the URL fragment and request bodies, never the query string; never logged |
| The verifier's server | The company-file fetch is HTTPS-only, connects only to public IPs (checked on the address actually used), follows same-site redirects only, and stops at 64 KB or 5 seconds |
| Signature checks | EdDSA only; keys never taken from the code; codes over 4 KB refused; the issuer must be a plain domain |
| Pages | Strict CSP (no inline script or style) with Trusted Types enforced (no script can write HTML), HSTS, nosniff, `frame-ancestors 'none'`, Cross-Origin-Opener and -Resource policies, no referrer, all output escaped |
| Abuse | Per-client rate limit on every POST, keyed on a proxy-aware client address; only a few files are read (OCR) at once, others wait or get a "busy" message |
| Visitors | No access log, so no IP addresses or page paths are recorded; only check names and timing |
| Supply chain | Dependencies pinned with hashes (pip refuses a file that doesn't match), base image pinned by digest, `pip-audit` in CI, Dependabot alerts and security updates, GitHub Actions pinned to commit SHAs and limited to an allow-list, read-only workflow tokens, CodeQL and OpenSSF Scorecard on every change, PyPI releases by Trusted Publishing (no stored token) with signed build provenance |

## Test keys

`eval/proof/keys/test-only-*.pem` are private keys made only for the synthetic fixtures. They sign for reserved example domains (`example.com`, `.test`) and must never be used for anything else.

## What a signature does not prove

A valid signature proves who controls the signing domain, not that the employer is honest. OfferSeal always shows the domain and runs the warning-sign checks alongside it.
