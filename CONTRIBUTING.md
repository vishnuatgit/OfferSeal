# Contributing

Thanks for helping. OfferSeal is small and run by one person, so short, focused pull requests are easiest to review.

## Ground rules

- **Never a verdict.** Checks report signs with quoted evidence; "could not verify" is a normal result. Nothing may call a company a fraud.
- **No real offer letters or personal data** in issues, pull requests, tests or samples. Synthetic samples use `.example` websites, `+91 90000 000xx` numbers and `fictional.` UPI IDs, and say they are synthetic.
- **Offers are never stored or logged.** Keep it that way in any change.
- **Free only:** open-source dependencies with permissive licences (no AGPL), no paid APIs.
- **Security problems** go to private reporting (see [SECURITY.md](SECURITY.md)), never a public issue.

## Set up

Follow "Run it locally" in the [README](README.md): the runtime packages are locked with hashes, so they install in a separate step from `pip install -e ".[dev]"`. CI installs the same packages from `requirements-dev.txt` and `requirements-tools.txt`, also locked with hashes; regenerate them (the steps are at the top of each) when a pin changes.

## Before you open a pull request

```bash
ruff format --check src tests eval && ruff check src tests eval scripts
mypy
pytest --cov=offerseal
python -m eval.run --gate
```

CI runs the same checks, plus a Docker build, a smoke test and a browser test; all must pass before a merge. Add a line to `CHANGELOG.md` for anything a user would notice.

## Adding a dependency

Pin it in `pyproject.toml`, then regenerate `requirements.txt` with hashes (the steps are at the top of that file) and check `pip-audit -r requirements.txt` is clean.
