"""Impact counts: how many offers were checked and what was found, as numbers only.

A count is a name and a number, such as `signs.fee_request = 41`: never any text, names, addresses, IP addresses
or times. Counts live in memory. With OFFERSEAL_DATABASE_URL (a free Neon Postgres URL) they are also saved
once a minute, so they survive restarts and the /impact page shows totals since the first day."""

from __future__ import annotations

import logging
import re
import ssl
import threading
from collections import Counter
from datetime import date
from urllib.parse import unquote, urlsplit

from offerseal.report import Status

log = logging.getLogger("offerseal.stats")
NAME = re.compile(r"[a-z][a-z0-9_.]{0,59}")


def _connect(url: str):
    import pg8000.native

    u = urlsplit(url)
    return pg8000.native.Connection(
        user=unquote(u.username or ""),
        password=unquote(u.password or ""),
        host=u.hostname or "localhost",
        port=u.port or 5432,
        database=u.path.lstrip("/") or None,
        ssl_context=ssl.create_default_context(),  # verified TLS, never bypassed
        timeout=10,
    )


class Stats:
    def __init__(self, url: str | None = None, connect=_connect):
        self.url = url
        self.connect = connect
        self.counts: Counter[str] = Counter()
        self.pending: Counter[str] = Counter()
        self.since = date.today()
        self.lock = threading.Lock()
        self.loaded = False  # the saved totals have been read; until then nothing is written
        if url:
            self._load()

    @property
    def saved(self) -> bool:
        return bool(self.url)

    def add(self, name: str, n: int = 1) -> None:
        if n <= 0 or not NAME.fullmatch(name):
            return
        with self.lock:
            self.counts[name] += n
            self.pending[name] += n

    def get(self, name: str) -> int:
        return self.counts.get(name, 0)

    def starting(self, prefix: str) -> dict[str, int]:
        with self.lock:
            return {k[len(prefix) :]: v for k, v in self.counts.items() if k.startswith(prefix)}

    def _load(self) -> None:
        try:
            con = self.connect(self.url)
            try:
                con.run("CREATE TABLE IF NOT EXISTS offerseal_stats (name text PRIMARY KEY, n bigint NOT NULL)")
                con.run(
                    "INSERT INTO offerseal_stats (name, n) VALUES ('since', :n) ON CONFLICT (name) DO NOTHING",
                    n=self.since.toordinal(),
                )
                rows = con.run("SELECT name, n FROM offerseal_stats")
            finally:
                con.close()
        except Exception as exc:  # noqa: BLE001 - counting must never stop the service
            log.warning("stats load failed: %s", type(exc).__name__)
            return
        with self.lock:
            for name, n in rows:
                if name == "since":
                    self.since = date.fromordinal(int(n))
                else:
                    self.counts[name] += int(n)
            self.loaded = True

    def flush(self) -> None:
        if not self.url:
            return
        if not self.loaded:
            self._load()  # the database was asleep or unreachable at start: try again before writing
            if not self.loaded:
                return
        with self.lock:
            batch, self.pending = self.pending, Counter()
        if not batch:
            return
        try:
            con = self.connect(self.url)
            try:
                con.run("START TRANSACTION")  # all or nothing, so a retry never counts a name twice
                for name, n in batch.items():
                    con.run(
                        "INSERT INTO offerseal_stats (name, n) VALUES (:name, :n) "
                        "ON CONFLICT (name) DO UPDATE SET n = offerseal_stats.n + EXCLUDED.n",
                        name=name,
                        n=n,
                    )
                con.run("COMMIT")
            finally:
                con.close()
        except Exception as exc:  # noqa: BLE001 - keep the counts and try again next time
            log.warning("stats save failed: %s", type(exc).__name__)
            with self.lock:
                self.pending.update(batch)

    def start(self, every: float = 60) -> None:
        """Saves in the background once a minute, if there is a database."""
        if not self.url:
            return
        stop = threading.Event()

        def loop() -> None:
            while not stop.wait(every):
                self.flush()

        threading.Thread(target=loop, name="offerseal-stats", daemon=True).start()

    def record(self, report, channel: str) -> None:
        """One checked document: where it came from, the headline, and which warning signs fired."""
        self.add(f"checks.{channel}")
        self.add(f"result.{report.warnings.kind}")
        if report.proof.kind != "not_signed":
            self.add(f"proof.{report.proof.kind}")
        for check in report.checks:
            if check.status == Status.WARNING:
                self.add(f"signs.{check.id}")
            if check.id == "college_list" and check.status != Status.NOT_APPLICABLE:
                self.add(f"college.{check.status.value}")  # compared with a college's list: on it, not, or a mismatch
