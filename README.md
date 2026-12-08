# HireProof

Proof that a job or internship offer is real, not another guess.

- **For companies, free:** publish one small file, `/.well-known/hiring.json`, on your own website. It lists your signing keys and your official hiring channels: email domains, hiring numbers, approved agencies, and "we never charge a fee". Then sign each offer letter; the signature goes on the letter as a QR code.
- **For students:** scan the QR code on a letter and see who signed it, for whom, and whether it was changed. Or check whether the WhatsApp number or agency that contacted you is one the company lists.
- **No proof?** Paste the offer, or upload the PDF or email, and HireProof shows the usual warning signs (fees, payment details, free-mail senders, pressure to decide fast), each with the exact text that triggered it.

It never calls a company a fraud. A signature proves who sent a letter, not that the employer is honest, so the domain and its warning signs are always shown too. It runs on open standards (JWS and JWK with Ed25519), keeps no database and stores no documents.

**Status: planning (December 2026).** No code yet. This repository is private until v0.1 is ready.

- [Scope](docs/scope.md): the problem, the four-part solution, the checks, privacy, how it is measured, and the dated market check.
- [Build plan](docs/build-plan.md): the three-day sprint to 10 Dec, then the phases from zero to production, with what "done" means for each.
- [Data plan](docs/data-plan.md): how test samples and signed-letter fixtures are made, labelled and kept private.

Built for Indian students, freshers and small companies first. Big employers already sign or QR-code their letters; small companies have had no free way to do the same.
