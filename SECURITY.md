# Security

## Reporting a problem

This repository is private until v0.1. To report a vulnerability, contact the owner, [@vishnuatgit](https://github.com/vishnuatgit), through GitHub. Please don't include real offer letters or personal data in a report.

## What HireProof protects

| Asset | Protection |
|---|---|
| Offer letters and messages | Read in memory, never stored, never logged; uploads capped at 5 MB and kept off disk |
| Signed codes | Sent in the URL fragment and request bodies, never the query string; never logged |
| The verifier's server | The company-file fetch is HTTPS-only, connects only to public IPs (checked on the address actually used), follows same-site redirects only, and stops at 64 KB or 5 seconds |
| Signature checks | EdDSA only; keys never taken from the code; codes over 4 KB refused; the issuer must be a plain domain |
| Pages | Strict CSP (no inline script or style), HSTS, nosniff, `frame-ancestors 'none'`, no referrer, all output escaped |
| Abuse | Per-client rate limit on every POST, keyed on a proxy-aware client address |
| Supply chain | Pinned dependencies and base image digest, `pip-audit` in CI, Dependabot |

## Test keys

`eval/proof/keys/test-only-*.pem` are private keys made only for the synthetic fixtures. They sign for reserved example domains (`example.com`, `.test`) and must never be used for anything else.

## What a signature does not prove

A valid signature proves who controls the signing domain, not that the employer is honest. HireProof always shows the domain and runs the warning-sign checks alongside it.
