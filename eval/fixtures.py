"""Loads the signed-letter fixtures and runs each one against a fake company-file server."""

from __future__ import annotations

import json
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from offerseal import engine
from offerseal.online import FetchError, SafeFetcher
from offerseal.proof.company import OnlineCompanyFiles
from offerseal.report import Document, Report

PROOF = Path(__file__).parent / "proof"
SEED = Path(__file__).parent / "seed"


class FixtureOpener:
    """Answers like the company's web server would, as the fixture's meta.json describes."""

    def __init__(self, folder: Path, server: dict):
        self.folder = folder
        self.server = server
        self.opened: list[str] = []

    @contextmanager
    def open(self, url: str, timeout: float):
        self.opened.append(url)
        s = self.server
        if s.get("timeout"):
            raise FetchError("the request timed out")
        if s.get("redirect") and len(self.opened) == 1:
            yield 302, {"location": s["redirect"]}, iter(())
            return
        if s.get("status", 200) != 200:
            yield s["status"], {}, iter(())
            return
        if "body_size" in s:
            body = b"{" + b" " * s["body_size"] + b"}"
        elif "body" in s:
            body = s["body"].encode()
        else:
            body = (self.folder / "hiring.json").read_bytes()
        yield 200, {}, iter([body[i : i + 8192] for i in range(0, len(body), 8192)])


@dataclass
class FixtureResult:
    id: str
    case: str
    expected: dict
    got: dict
    fetches: int
    max_fetches: int | None
    report: Report = field(repr=False)

    @property
    def ok(self) -> bool:
        statuses_ok = all(self.got.get(k) == v for k, v in self.expected.items())
        return statuses_ok and (self.max_fetches is None or self.fetches <= self.max_fetches)


def run_fixture(folder: Path) -> FixtureResult:
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    opener = FixtureOpener(folder, meta.get("server", {}))
    files = OnlineCompanyFiles(SafeFetcher(opener))
    letter = folder / "letter.txt"
    doc = Document(
        text=letter.read_text(encoding="utf-8") if letter.exists() else "",
        code=(folder / "code.txt").read_text(encoding="utf-8").strip(),
        source="code",
    )
    report = engine.run(doc, files)
    got = {c.id: c.status.value for c in report.checks}
    return FixtureResult(
        meta["id"], meta["case"], meta["expected"], got, len(opener.opened), meta.get("fetches"), report
    )


def fixture_dirs() -> list[Path]:
    return sorted(p for p in PROOF.glob("proof-*") if p.is_dir())


def seed_dirs() -> list[Path]:
    return sorted(p for p in SEED.glob("seed-*") if p.is_dir())


def _sample(folder: Path) -> Path:
    return next(p for p in (folder / "sample.txt", folder / "sample.eml", folder / "sample.png") if p.exists())


def load_seed(folder: Path) -> tuple[dict, str]:
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    path = _sample(folder)
    return meta, "" if path.suffix == ".png" else path.read_text(encoding="utf-8")


def seed_report(folder: Path) -> Report:
    """Runs a seed sample offline, read the way an upload is (an .eml sample is read as an email file)."""
    from offerseal.api import read_document

    path = _sample(folder)
    return engine.run(read_document(path.read_bytes(), path.name))
