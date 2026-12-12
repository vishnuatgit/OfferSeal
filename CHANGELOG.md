# Changelog

All notable changes. Dates are when the version was released.

## Unreleased

- The Python library and the command line load the security certificates only when something is fetched, so an offline check of a text takes milliseconds, not a third of a second.

## 0.1.0 (2026-12-12)

The first release: proof first, warning signs second.

**For people hiring**
- `hiring.json`: a small file at `/.well-known/hiring.json` with a company's signing keys and official hiring emails, numbers, agencies and portals (spec draft 0.1, JSON Schema).
- A form at `/companies` that builds the file, and refuses a private key pasted by mistake.
- Signed offer letters: an Ed25519 signature over the candidate's name, role, start date and pay, printed as a QR code with a verify link.
- Seal a letter in the browser at `/sign`: the key is made there and never leaves the computer, so no install is needed.
- Screen CVs against a job description at `/screen`: the requirements are read from the JD and can be edited, each CV is ranked with the lines that matched quoted, and there is a blind mode, a CSV download, an API (`/api/v1/screen`) and a library call (`offerseal.screen_cvs`). Up to 20 CVs as PDF, Word, text or photos.
- The `offerseal` command line: `keys new`, `sign`, `verify`, `check`.
- Roles on signing keys: hiring.json can say who holds each key and what it may sign, so a recruiter's or an agency's own key can be limited to interview invitations. A leaked agency key can't sign an offer. Interview invitations can be sealed too.
- The CV screener hides names by default (blind review); one tick shows them.
- Seal the PDF itself: when the QR code is stamped onto the letter, the signed details also hold the file's fingerprint, and a check says whether the uploaded PDF is byte for byte the one that was sealed. The stamp is added without changing the original bytes.
- The screener: mark each CV (shortlist, maybe, no) and add notes; they stay in the page and go into the downloaded spreadsheet. A screening stops reading new CVs after 60 seconds and lists the rest to screen again, instead of timing out.
- An optional end date for an offer (`--open-until`, the "Offer open until" field on `/sign`, or an `open_until` CSV column). After it, a check says the letter was signed by the company but the offer has ended.
- `offerseal keys rotate` makes a new key, retires the active one (letters it signed stay valid) and updates hiring.json.
- A revoked key is now a serious warning ("Key revoked by"), not "could not verify", and company files are cached for 3 minutes, not 10, so a revoked key or withdrawn letter shows sooner.
- An API guide: [docs/api.md](docs/api.md).
- Withdraw a letter: list its letter ID under `withdrawn_letters` in hiring.json, and checks of that letter say "Withdrawn by" the company. `/sign` shows each letter's ID, and batch sealing adds a `letter_id` column.
- The CV screener leaves out requirements about who a person is (gender, age, religion, caste, marital status, looks) and says so.
- Seal many letters at once from a spreadsheet (CSV) on `/sign`: a ZIP with a QR code for each candidate and a list of their links, all signed in the browser.
- Put the QR code straight onto the letter: choose its PDF and get it back with the code on the last page, made in memory.
- Internship certificates can be sealed: they show the completion date and no pay. Keys can be limited to certificates.
- Check a published hiring.json at `/companies/check`: what candidates' checks will see, and what could be better.
- The CV screener flags a CV sent twice, and shows each CV's email and phone when names are shown.
- QR codes are drawn in the browser on `/sign`, for one letter or a whole CSV, so sealing sends nothing to the server (`static/qr.js`, checked module for module against segno). Only stamping a PDF still uses the server.
- A notice when the key that signed a letter is new (added in the last two weeks), asking the student to confirm with the company: a hijacked website would serve a new key.
- The CV screener also marks a CV that is nearly the same as an earlier one (the same CV saved again, or lightly edited).
- `docs/companies.md`: sealing one letter, a batch from an HR system's CSV export, rotating keys, and how OfferSeal and DigiLocker fit together.
- A badge for the careers page and a ready-made line for the letter, given with your hiring.json and on `/companies/check`. The badge loads nothing from OfferSeal and only invites a check: it never claims a result.

**For placement cells**
- `placements.json`: a college's list of campus recruiters and the domains each wrote from, at `/.well-known/placements.json` on the college's own website (spec draft 0.1). No student data.
- `/college` makes the file from spreadsheet rows; `/college/<college>` is the link to share with students, and `/college/<college>/poster` a printable notice-board poster with a QR code.
- A new check, "Your college's recruiter list": on the list, not matching (a listed name from another address, a caution), or not on the list (not a warning). The college is remembered on the student's device only. A demo college is built in.

**For people getting hired**
- The CV check reads a job post by its parts. Skills named only in the company's story, its own stack, its team names or its benefits are no longer asked of the student, and "Java, Python or Go" counts as one requirement, met by any of them.
- What stops an application comes first: another graduation year, a CGPA cut-off, or a job for Master's or PhD students.
- A 0 to 100 score for how well an ATS can read the CV, apart from how well it fits the job.
- Every suggestion gets a second look before it is shown: no duplicates, no tip that the CV already answers, at most two about one line, at most ten besides what to remove. Missing skills are one tip that names the closest skill the student has, and the headline example is made of the CV's own skills.
- The CV check reads phone numbers in any grouping, points wrapped over two lines, and the fonts of a LaTeX CV correctly.
- Fixed: "To learn more, follow us on YouTube" in a job post was taken for a paid-task scam, and a customer named in a post could be taken for the employer.
- When an unknown company's offer uses an address that carries neither its name nor its initials, the company card says so and suggests checking the company's own website (never a warning on its own).
- The CV check says when skills the job wants are listed but no project or internship line shows them in use, quoting the skills line.
- The meaning match is measured on 50 labelled job and CV line pairs (synthetic) in CI. "Related" now starts at 0.22, not 0.24, which finds more related work and still lets no unrelated line in.
- A "Spot a fake offer" page at `/learn`: six warning signs, how to check an offer yourself, what to do if you've paid, and recent warnings, each outside fact with its source and the date it was read.
- Job posts: a fee named with its amount ("Registration fee Rs 1,499, refundable after first salary") is flagged even when the sentence mentions salary, and simple work such as data entry offered at Rs 40,000 a month or more gets a caution. 5 synthetic job posts join the accuracy gate.
- The recruiter check says the company's file "doesn't list" a contact, shows when the file was last updated, and gives next steps for each case: listed, not listed, or no file.
- Check your CV against a job description at `/ats` (also `/api/v1/ats`): the match with the job's skills and degree, what a recruiter sees in the first few seconds, what an ATS needs, and what to add, remove or improve, quoting the CV's own lines. "Fix these first" puts the three changes that matter most on top, and an outlook says how the CV is likely to fare against a typical keyword screen, labelled as an estimate.
- The CV check also looks for the job's title, measurable results, spelling of common words and tool names ("Javascript" → "JavaScript"), mixed date formats, a file type an ATS reads, and soft skills the job asks for, with an example of how to show each. It counts how often the job and the CV mention each skill, says whether the job suits a fresher (level, years asked, batch), and keeps the CV's text on the result page to edit and check again.
- The CV check reads the file's layout: contact details only in a Word header or footer, tables and text boxes, two columns side by side in a PDF, and more than three fonts. It also explains how the match is worked out.
- AI suggestions never get the student's name, and are dropped if they add a name, a number word or a leading role ("led", "managed") the CV didn't have.
- AI rewrites: declarations, personal details and one-line clichés are no longer sent to the AI or rewritten (they're marked to remove instead), soft claims such as "rapid learning abilities" are thrown out, and requests name the app so Groq's network accepts them.
- It reads the job too: India or abroad (with advice for each, such as +91 on the phone number and the degree in full for jobs abroad), the years of experience and batch asked for, 10th and 12th marks, and scam signs in the job post itself.
- A small embedding model on the server (model2vec with potion-base-8M, MIT) matches the job's duties with the CV's lines by meaning. Optional AI rewrites of weak lines (Groq, off unless set up and ticked) send only those lines, redacted, and a rewrite that adds a number, skill or tool is thrown away.
- Stronger suggestions without any AI service: a "Now → Try" rewrite of each weak line that only changes how it starts ("Responsible for making a website" → "Created a website"), the job's exact words a related line is missing, the CV line where a missing skill most likely belongs, and which project to put first. Each "Try" line has a copy button.
- With a Groq key, the AI also writes a two-line summary for the job from the CV's own facts (checked the same way), uses the job's duties for its rewrites, falls back to a second free model when the first is rate-limited, and stops at a daily cap (`OFFERSEAL_AI_DAILY`, 300 by default) so the free plan lasts.
- The companies' CV screener can show each CV's closest line for every duty of the job, matched by meaning. It's shown only; the order stays on the stated requirements.
- Verify a signed letter by scanning its QR code with a phone camera, uploading a screenshot or pasting the code. A letter edited after signing is caught and the changed field named.
- Check any offer, signed or not: paste text, or upload a PDF, screenshot, photo, Word file, text file or email (.eml). Images are read with OCR, including dark-mode chat screenshots.
- 22 checks that quote the words that triggered them, including fees, UPI IDs and bank details, OTP and ID requests, task scams, free-mail senders, look-alike domains, brand impersonation, pressure and secrecy, chat-only hiring, risky links, government claims, company IDs, domain age and the company website. OfferSeal never calls a company a fraud: "could not verify" is a normal result.
- Check a recruiter's number, email, agency or link against the company's official list.
- The company an offer names is found, with its official website (DuckDuckGo's free instant answers; only the name is sent), and the offer's email and link addresses are compared with it. A website you type in is compared the same way.
- A photo too blurry to read says so, instead of showing no warning signs.
- Phone photos over the upload limit are made smaller in the browser before they are sent; a file that can't be made smaller is explained before uploading. Back and Forward never send a form again.
- English, Hinglish and basic Hindi (Devanagari) wording.
- Job posts are checked too (paid tasks, part-time "earn daily" posts).
- After a check: a note asking the named company to confirm the offer, sent to its official address, and, when there are warning signs, a complaint ready to paste into cybercrime.gov.in, with 1930 to call.
- Share from WhatsApp, Gmail or the gallery straight to OfferSeal once it is installed on an Android phone.
- A Hindi page at `/hi` with a Hindi summary of the result (beta, to be reviewed by a native speaker).
- A Telegram bot: forward an offer, a screenshot or a PDF to it and it replies with the warning signs. Its reply uses the same headline as the website, so a short or unreadable message is never answered with "No warning signs found", and a clean one always adds that this does not prove the offer is real.
- "Was this result right?" on every result: one tap, counted, nothing else sent.
- `/impact`: live counts of offers checked, warning signs found, letters sealed and CVs screened. Counts only, never content or addresses; saved to a free Postgres database if one is set.
- The home page shows everything else OfferSeal does: checking from the phone's Share menu, what to do if you've already paid, the CV check, the Hindi pages, posters for colleges and the forged-letter demo. Where the browser allows it, one tap adds OfferSeal to the phone.
- Share a result from a phone: the headline, the names of the signs and what to do, never the offer's own words.

**Everywhere**
- CI tests `/sign` in headless Chrome: a key, a refused past date, a seal whose signature verifies, and a stamped PDF that keeps the original bytes.
- A softer look: rounder corners, one bold gradient for the main action on each screen, lift and glow on hover. Steps are a progress line that fills in; a file dropped anywhere on the page goes to the upload box.
- Offer letters are processed in memory, never stored and never logged.
- A JSON API (`/api/v1/check`, `/api/v1/verify`, `/api/v1/screen`) and a Python library (`offerseal.check_text`, `check_file`, `verify`, `screen_cvs`).
- Every text pattern runs in linear time, checked by a timing test; uploads that unpack into huge files are refused.
- A 100 KB paste is checked in about 2 seconds even when it is made to be slow (thousands of emails, `@` signs or fee lines); a hostile-input test sends odd text, broken files and wrong JSON to every route and expects no crash.
- Sealing from a CSV makes every QR code in one request, so 200 letters no longer hit the rate limit; a QR code stamped onto a PDF lands in the visible corner of turned and cropped pages.
- "Was this right?" counts one answer per result; a shared page with nothing in it is not counted; counts wait for a sleeping database and are saved all or nothing.
- Pages pass an accessibility check in light and dark mode: one main heading, no skipped heading levels, labelled fields, named buttons, visible keyboard focus and readable contrast.
- The About page lists exactly what is kept (counts only, IP addresses in memory for a minute) and says OfferSeal is not linked to any company it names; `docs/legal.md` covers licences, company names, synthetic data and personal data.
- Fixes from the backend audit: a letter sealed today is kept in the tests, so a library update that would stop sealed letters verifying fails CI; the About page names every outside service (DuckDuckGo, Wikidata, domain registries, company websites, Groq, Telegram) and a test keeps it complete; "Was this right?" keeps working after a restart (`OFFERSEAL_SECRET`); AI use is counted only when a model answers, and a model that is down passes the request to the next; an unexpected error shows a plain page and logs only its type; a batch of QR codes counts one request per 20 links.
- Students and companies each get their own menu (students: check an offer, verify a letter, check a recruiter, check your CV; companies: overview, check your hiring.json, seal letters, screen CVs), with one switch between them, on phones too. The offer form shows the company website field instead of folding it away, and says beside the button that nothing is saved. Every result says how much was checked: how many checks applied, how many found warning signs, how many couldn't be verified.
- Renamed to OfferSeal on 10 Dec 2026, because other projects used the earlier working name.
- Live at https://offerseal.onrender.com (Render free plan). Every commit on `main` that passes CI is deployed through the Render deploy hook.
- One example per section instead of a gallery: check an offer, verify a letter (the demo letter), check a recruiter, check your CV, check a hiring.json, seal a letter and screen CVs each have one; `/examples` now goes to the home page and the demo has the genuine letter only.
- README rebuilt like the author's other projects (screenshots, features, how it works, tech stack, Docker, configuration, project structure, limitations); the deploy job now runs in a `production` environment that only `main` may use, so no other branch can read the deploy hook.
- Open source: CONTRIBUTING.md, README badges (CI, CodeQL, OpenSSF Scorecard, licence), security reports routed to private reporting from the issue page; the README install now has the hash-locked step on its own.
- Security: Trusted Types enforced on every page, Cross-Origin-Resource-Policy (same-origin everywhere but `/health`, which other sites may read so a portfolio can show the demo is awake) and more headers, dependencies locked with hashes, CodeQL and OpenSSF Scorecard workflows (they run once the repository is public), GitHub Actions limited to an allow-list and pinned to commit SHAs.
- Code health: the web routes are split into `web/routes/` (one module per area), the CV check's `scan()` into its named parts, and `mypy` type-checks `src/` in CI. Behaviour is unchanged: the same 47 routes, and `scan()` gives identical results on every sample.
- An opt-in list of past results on the home page, kept in the browser only (the headline and warning names, never the offer).
- The CV check counts pictures in Word files too, and the API takes the CV as a file (`/api/v1/ats/file`).
- The Telegram webhook takes its secret only in Telegram's header, never in the address, so it can't appear in proxy logs.
- Customers of shared hosts (`alice.github.io`, `bob.onrender.com`) count as different sites in the domain checks.
- 55 synthetic samples, 10 of them in Hinglish or Hindi and 5 screenshots, and an accuracy gate in CI with fixed floors (at least 90% of scams warned about, at most 5% of genuine offers flagged). Results are shown for each language and form.
- Photos and scans are passed to Tesseract through a pipe, so nothing is written to disk. OCR text gets its rupee sign back (Tesseract often reads ₹ as H) and wrapped sentences joined.
- Names and roles in a signed letter match only as whole words ("Ravi" no longer matches "Ravindra"), and a letter that signs too little to tie it to one person gets a caution.
