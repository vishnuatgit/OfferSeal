# OfferSeal

Proof that a job or internship offer is real. Companies publish `/.well-known/hiring.json` (signing keys and official hiring channels) and sign offer letters as a QR code; students verify. Offers with no proof get a warning-sign check that shows its evidence. It never calls a company a fraud. Built first for Indian students, freshers and small companies.

## Status (11 Dec 2026)

Phase one (the prototype) is built: steps 0–3, 6, 7 and 8 of the build plan, apart from the Render setup the author does. Phase two is nearly done: new inputs (screenshots, scans, email files, QR codes from photos), the nine new checks, test and deploy readiness (scripts/smoke.py), the companies hiring.json form, the Python library, 55 samples (Hinglish, Hindi and screenshots among them), the CI accuracy gate with fixed floors, the security review, release setup (PyPI workflow, docs/releasing.md), the company lookup (official website of the company an offer names), the CV screener (`/screen`) and browser signing (`/sign`) are done. On 11 Dec 2026 thirteen more were added: for students, share from the phone, job-post checks, a confirm-with-the-company note, a cybercrime complaint draft, Hindi pages (beta) and a Telegram bot; for companies, batch sealing from CSV, the QR stamped onto the letter PDF, certificates, a hiring.json check and screener extras; for impact, privacy-safe counts at `/impact` (optional free Neon Postgres) and "Was this right?". The audit's launch fixes followed (docs/audit-2026-12-11.md, section 16, kept local): the sealed PDF fingerprint, withdrawn letters, whole-word claim matching, OCR through a pipe, AI privacy and faithfulness, CV layout checks and fair screening. Named HireProof until 10 Dec 2026; the GitHub repository was renamed to vishnuatgit/OfferSeal on 11 Dec 2026 (old links redirect). A personal project for now (a placement-cell pilot may come later). Scope Draft 2 put proof first after a market check found free warning-sign checkers already exist.
- `docs/scope.md`: the problem, the four-part solution, the 22 checks, how the proof works, privacy, measurement, dated sources.
- `docs/phase-1-plan.md`: phase one, the prototype (about 38 h by hand), step by step.
- `docs/build-plan.md`: steps 0–10 with "done when" for each, grouped into phase one (the prototype) and phase two (the rest of v0.1).
- `docs/data-plan.md`: how samples and signed-letter fixtures are made, labelled and kept.
- `docs/brd.md`: business requirements and phase one acceptance; `docs/hiring-json.md`: the spec; `docs/placements-json.md`: a college's recruiter list; `docs/architecture.md`: the code layout; `docs/legal.md`: licences, names, data.

**Next step:** the author sets up Render (README, Deploy; optionally Neon for `/impact` and a Telegram bot), tests on a phone and finds beta users; then the repository goes public and v0.1.0 is published (docs/releasing.md). Build only when the author says so; the author decides pace.

## Owner and context

- **Owner:** the author is a third-year B.Tech CSE (AI & ML) student in India, GitHub `vishnuatgit`, applying for internships from 15 Dec 2026.
- **Sibling projects to reuse patterns from** (all in `C:\Users\jayan\Code`): ArchLens (FastAPI, proxy-aware rate limiter `app/dependencies.py`, log escaping `app/log_safety.py`, CSP and security headers, Render deploy, PyPI Trusted Publishing release workflow), DeepBell (optional LLM providers Groq, Gemini and Ollama with a template fallback; a deterministic faithfulness checker), SupplyTrace (safe XML/upload parsing, Unicode normalisation against invisible-character evasion, eval sets gated in CI).
- **CI deploy pattern used in all three:** a `deploy` job that POSTs to the Render deploy hook in the `RENDER_DEPLOY_HOOK_URL` repository secret after every check on `main` passes, and skips when the secret is unset.

## Rules

- **Free only:** open-source libraries, free tiers (Render free, Neon free, free LLM tiers), no paid APIs or trials. MIT licence. Avoid AGPL dependencies (for example PyMuPDF; use pypdf).
- **The repository is private** until v0.1 launches; then public. On the free plan, CodeQL and branch rulesets only work on public repositories.
- **Privacy:**
  - Offer letters are processed in memory, never stored, and never written to logs.
  - Real samples live only in `samples-private/` (git-ignored) and must never be committed or pushed.
  - Never open or copy the author's personal documents beyond what a task needs.
- **Never a verdict:** report signals with quoted evidence; "could not verify" is a normal result.
- **Sources:** collect by hand, never scrape LinkedIn, WhatsApp, Instagram or X, and do not scrape captcha-protected portals (MCA). Cite sources with dates for facts, pricing and regulations; never invent them; label synthetic data as synthetic.
- **Secrets:** never print, echo or commit keys, tokens, deploy hooks or connection strings, and don't ask the author to paste them into chat.
- **NDA:** never name the tech stack of the author's ICT internship anywhere (résumé, portfolio, posts).
- **Network:** never bypass TLS verification. On one Wi-Fi network a Fortinet firewall intercepts HTTPS; switch networks instead.
- **Working with the author:** keep instructions short and simple, and do as much of the work as possible so the author only does what needs them (logins, consent, clicks in dashboards).

## Git

- **Branches:** work on a branch and merge through a pull request into `main`.
- **Pushing:** push with `GIT_TERMINAL_PROMPT=0 git -c credential.helper= -c 'credential.helper=!gh auth git-credential' push`.
- **Commit messages and pull requests** carry no Claude co-author trailer or "Generated with Claude Code" line (the author's choice, 9 Dec 2026). Keep history to few, clean commits.

## Environment

- Windows 11, Git Bash and PowerShell, Python 3.11.9.
- Tesseract is installed locally (`C:\Program Files\Tesseract-OCR`, found automatically) but not in CI's test job, so OCR tests must mock it or skip cleanly; the Docker image installs it.
- Create the project's virtual environment as `.venv`.
