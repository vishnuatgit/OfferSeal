# placements.json, draft 0.1

A college's list of the companies that recruited through its placement cell, and the domains each one wrote from. It lives on the college's own website:

```
https://<college domain>/.well-known/placements.json
```

When a student checks an offer with their college's website (or opens the link the placement cell shares, `/college/<college domain>`), OfferSeal compares the offer with this list.

## Why a file on the college's website

- **Trust comes from the domain.** Only the college can put a file on its own website, so students don't have to trust OfferSeal or anyone else about who recruited there.
- **Nothing to sign up for.** The placement cell already keeps this list in a spreadsheet. The `/college` page turns the rows into the file.
- **No student data.** The file lists companies only. It must never hold students' names, results or packages, because it is public.

## Format

```json
{
  "version": "0.1",
  "updated": "2026-12-01",
  "college": "Example Institute of Technology",
  "contact": "placements@college.example",
  "recruiters": [
    {
      "name": "Quanta Analytics",
      "aliases": ["Quanta"],
      "domains": ["quanta.example"],
      "visited": "2026-09-03",
      "roles": ["Research Intern", "Data Analyst Intern"]
    }
  ]
}
```

| Field | Required | Meaning |
|---|---|---|
| `version` | no | `"0.1"` |
| `updated` | no | The date the list was last changed (YYYY-MM-DD). Shown to students. |
| `college` | yes | The college's name, up to 200 characters. |
| `contact` | no | The placement cell's shared email address or web page. Never a staff member's own. |
| `recruiters` | yes | Up to 1,000 companies. |
| `recruiters[].name` | yes | The company's name as it appears on offers. A note in brackets at the end, like "(campus drive)", is ignored when matching. |
| `recruiters[].aliases` | no | Up to 10 other names the company uses. |
| `recruiters[].domains` | yes | 1 to 20 domains the company's HR wrote from. Subdomains count too. Addresses and links are reduced to their domain. |
| `recruiters[].visited` | no | The date it recruited (YYYY-MM-DD). A wrong date is ignored. |
| `recruiters[].roles` | no | Up to 20 roles it hired for. |

Unknown fields are ignored. The file may be up to 256 KB. OfferSeal caches it for 10 minutes.

## What a student sees

The check is called "Your college's recruiter list":

- **On the list:** the offer writes from one of a listed company's domains. The result names the company, the date it visited and the roles.
- **Doesn't match** (a caution): the offer names a listed company as the employer but writes from another address. The addresses are quoted.
- **Not on the list:** said plainly and not treated as a warning, because students also find jobs off campus.
- **No list:** the college hasn't published one, or it couldn't be read. Also not a warning.

The list shows who recruited through the college. It can't prove that one particular offer is real, so every result also tells the student to ask the placement cell when unsure.

## Limits

- Names are searched for only where the offer names its employer (the letterhead, or a sentence about the job), and at most 100 listed companies are searched for in one offer, so a long or hostile list can't slow the service.
- OfferSeal fetches the file itself through the same guarded fetcher as `hiring.json` (public addresses only, size and time limits). The college never learns which student checked what.
