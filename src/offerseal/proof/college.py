"""A college's recruiter list, `/.well-known/placements.json` (draft 0.1, docs/placements-json.md).

A placement cell puts it on the college's own website: the companies that recruited through the college and the
domains each one wrote from. An offer a student receives is compared with it. It holds no student data.
"""

from __future__ import annotations

import csv
import json
import re
from datetime import date
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, field_validator

from offerseal.online import SafeFetcher
from offerseal.proof.company import CompanyFileError, OnlineCompanyFiles
from offerseal.proof.domains import plain_domain

MAX_BYTES = 256 * 1024  # about 2,000 recruiters
MAX_RECRUITERS = 1000
NOT_A_SITE = "that isn't a website name"
Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


def _day(value: str | None) -> str | None:
    """A YYYY-MM-DD date that exists, else None."""
    if not value or not DAY.fullmatch(value.strip()):
        return None
    try:
        return date.fromisoformat(value.strip()).isoformat()
    except ValueError:
        return None


def domain_of(value: str) -> str | None:
    """`example.com` from "example.com", "https://www.example.com/jobs" or "hr@example.com"."""
    host = value.strip().split("//")[-1].split("/")[0].rsplit("@", 1)[-1].removeprefix("www.")
    return plain_domain(host)


class Recruiter(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: Short
    aliases: list[Short] = Field(default_factory=list, max_length=10)
    domains: list[str] = Field(min_length=1, max_length=20)
    visited: str | None = None
    roles: list[Short] = Field(default_factory=list, max_length=20)

    @field_validator("domains")
    @classmethod
    def _domains(cls, values: list[str]) -> list[str]:
        out = list(dict.fromkeys(d for d in (domain_of(str(v)[:253]) for v in values) if d))
        if not out:
            raise ValueError("no usable domain")
        return out

    @field_validator("visited", mode="before")
    @classmethod
    def _visited(cls, value: object) -> str | None:
        return _day(value) if isinstance(value, str) else None  # a wrong date is dropped, not the whole list

    def names(self) -> list[str]:
        """The names to look for in an offer: the aliases, and the name without a bracketed note."""
        plain = re.sub(r"\s*\([^)]*\)\s*$", "", self.name).strip()
        return list(dict.fromkeys(n for n in (plain, *self.aliases) if len(n) >= 2))


class PlacementFile(BaseModel):
    model_config = ConfigDict(extra="ignore")

    version: str = "0.1"
    updated: str | None = None
    college: Short
    contact: str | None = Field(default=None, max_length=200)
    recruiters: list[Recruiter] = Field(default_factory=list, max_length=MAX_RECRUITERS)


def parse_placements(raw: bytes) -> PlacementFile:
    try:
        return PlacementFile.model_validate(json.loads(raw.decode("utf-8")))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CompanyFileError("the college's list is not valid JSON") from exc
    except ValidationError as exc:
        raise CompanyFileError("the college's list does not follow the placements.json format") from exc


def placements_url(domain: str) -> str:
    return f"https://{domain}/.well-known/placements.json"


def college_files(local: dict[str, PlacementFile] | None = None) -> OnlineCompanyFiles:
    """Fetches colleges' lists through the safe fetcher (public addresses only), cached for 10 minutes."""
    return OnlineCompanyFiles(
        SafeFetcher(max_bytes=MAX_BYTES), url_for=placements_url, parse=parse_placements, local=local
    )


# ---- the builder for /college --------------------------------------------------------------------------------


class BuildError(ValueError):
    """A plain message about one field, safe to show next to the form."""


def _rows(text: str) -> list[list[str]]:
    lines = [line for line in (text or "").splitlines() if line.strip()]
    if len(lines) > MAX_RECRUITERS + 1:
        raise BuildError(f"Too many companies: at most {MAX_RECRUITERS}.")
    rows = [[cell.strip() for cell in row] for row in csv.reader(lines)]
    if rows and rows[0] and rows[0][0].lower() in ("company", "name", "company name"):
        rows = rows[1:]  # a header row copied from a spreadsheet
    return rows


def build(form: dict[str, str], today: date | None = None) -> dict:
    """The placements.json for the form: the college's name, a contact, and one company per line as
    `Company, domain(s), date visited, role(s)`; domains are split by spaces, roles by semicolons."""
    college = (form.get("college") or "").strip()
    if not college or len(college) > 200:
        raise BuildError("Enter your college's name.")
    if not domain_of(form.get("website") or ""):
        raise BuildError("Enter your college's website, like college.edu.in. The list goes on that website.")
    contact = (form.get("contact") or "").strip()
    if contact and not (re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", contact) or contact.startswith("https://")):
        raise BuildError("The contact should be the placement cell's email address or a https:// web page.")
    recruiters = []
    for n, row in enumerate(_rows(form.get("recruiters") or ""), 1):
        name = row[0] if row else ""
        if not name:
            continue
        cells = row + [""] * 3
        domains = [d for d in (domain_of(part) for part in re.split(r"[\s;]+", cells[1]) if part) if d]
        if not domains:
            raise BuildError(
                f"Line {n} ({name[:60]}): add the website or email domain the company wrote from, like company.com."
            )
        entry: dict = {"name": name[:200], "domains": list(dict.fromkeys(domains))[:20]}
        if cells[2]:
            if not _day(cells[2]):
                raise BuildError(f"Line {n} ({name[:60]}): write the date as YYYY-MM-DD, like 2026-09-03.")
            entry["visited"] = _day(cells[2])
        roles = [r for r in (part.strip(" ,")[:200] for part in ",".join(cells[3:]).split(";")) if r]
        if roles:
            entry["roles"] = roles[:20]
        recruiters.append(entry)
    if not recruiters:
        raise BuildError("Add at least one company: its name and the website or email domain it wrote from.")
    data = {
        "version": "0.1",
        "updated": (today or date.today()).isoformat(),
        "college": college,
        **({"contact": contact} if contact else {}),
        "recruiters": recruiters,
    }
    try:
        PlacementFile.model_validate(data)
    except ValidationError as exc:
        raise BuildError("Something in the form doesn't fit the format. Check the names and dates.") from exc
    return data


def to_json(data: dict) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"
