"""Medium-priority roadmap items from the backend audit (11 Dec 2026)."""

import time

import pytest

from offerseal import engine
from offerseal.proof import jws
from offerseal.proof.company import HiringFile, StaticCompanyFiles
from offerseal.report import Document, Severity, Status
from offerseal.web.demo import CLAIMS, KID


def run(demo, file=None, **claims):
    code = jws.sign({"iss": demo.domain, **CLAIMS, **claims}, demo.key, KID)
    report = engine.run(
        Document(text="", code=code, source="code"), StaticCompanyFiles({demo.domain: file or demo.file})
    )
    return report, {c.id: c for c in report.checks}


# ---- CO-3: an optional signed end date ---------------------------------------------------------------------------


def test_an_offer_past_its_end_date_says_so(demo):
    now = int(time.time())
    report, checks = run(demo, iat=now - 3600, exp=now - 60)  # ended a minute ago
    sig = checks["signature"]
    assert sig.status == Status.WARNING and sig.severity == Severity.CAUTION
    assert report.proof.kind == "caution" and report.proof.text.startswith(
        f"Signed by {demo.domain}, but the offer ended"
    )
    assert "really signed by the company" in sig.reason
    assert any("end date has passed" in s for s in report.next_steps)


def test_an_offer_before_its_end_date_is_signed(demo):
    report, checks = run(demo, exp=int(time.time()) + 86_400 * 30)
    assert checks["signature"].status == Status.PASSED and report.proof.kind == "signed"
    assert report.signed.exp and report.signed.exp > time.time()


@pytest.mark.parametrize("exp", ["2027-01-01", -5, True, 1.5])
def test_a_malformed_end_date_is_refused(demo, exp):
    code = jws.sign({"iss": demo.domain, **CLAIMS, "exp": exp}, demo.key, KID)
    with pytest.raises(jws.CodeError):
        jws.parse(code)


def test_an_end_date_before_signing_is_refused(demo):
    code = jws.sign({"iss": demo.domain, **CLAIMS, "iat": 2_000_000_000, "exp": 1_900_000_000}, demo.key, KID)
    with pytest.raises(jws.CodeError, match="before the letter was signed"):
        jws.parse(code)


# ---- CR-4: a revoked key is a warning; the company file is cached 3 minutes ---------------------------------------


def test_a_revoked_key_is_a_serious_warning(demo):
    data = demo.file.model_dump(by_alias=True)
    for key in data["keys"]:
        key["status"] = "revoked"
    report, checks = run(demo, file=HiringFile.model_validate(data))
    sig = checks["signature"]
    assert sig.status == Status.WARNING and sig.severity == Severity.SERIOUS
    assert report.proof.kind == "mismatch" and report.proof.text == f"Key revoked by {demo.domain}"
    assert "revoked the key" in sig.why and any("revoked the key behind this code" in s for s in report.next_steps)


def test_company_files_are_cached_for_three_minutes():
    import inspect

    from offerseal.proof.company import OnlineCompanyFiles

    assert inspect.signature(OnlineCompanyFiles.__init__).parameters["ttl"].default == 180


# ---- CO-2: rotating a key; CO-3 from the command line -------------------------------------------------------------


def test_keys_rotate_retires_the_old_key_and_adds_a_new_one(tmp_path, capsys):
    import json

    from offerseal.cli import main

    old = tmp_path / "old.pem"
    assert main(["keys", "new", "--out", str(old), "--kid", "2026-01"]) == 0
    hiring = tmp_path / "hiring.json"
    assert (
        main(
            [
                "init",
                "--domain",
                "example.com",
                "--name",
                "Example Pvt Ltd",
                "--key",
                str(old),
                "--kid",
                "2026-01",
                "--out",
                str(hiring),
            ]
        )
        == 0
    )
    new = tmp_path / "new.pem"
    assert main(["keys", "rotate", "--hiring", str(hiring), "--out", str(new), "--kid", "2026-12"]) == 0
    data = json.loads(hiring.read_text())
    assert [(k["kid"], k["status"]) for k in data["keys"]] == [("2026-01", "retired"), ("2026-12", "active")]
    assert data["keys"][0]["until"] and new.exists()
    assert main(["keys", "rotate", "--hiring", str(hiring), "--out", str(new), "--kid", "2027-01"]) == 2  # no overwrite
    assert main(["keys", "rotate", "--hiring", str(hiring), "--out", str(tmp_path / "x.pem"), "--kid", "2026-12"]) == 2


def test_sign_open_until_sets_an_end_date(tmp_path):
    from offerseal.cli import end_of_day, main

    key = tmp_path / "k.pem"
    assert main(["keys", "new", "--out", str(key)]) == 0
    base = [
        "sign",
        "--key",
        str(key),
        "--kid",
        "k",
        "--iss",
        "example.com",
        "--name",
        "A B",
        "--role",
        "Intern",
        "--start",
        "2027-01-11",
        "--out-dir",
        str(tmp_path / "s"),
    ]
    assert main([*base, "--open-until", "2099-12-31"]) == 0
    claims = jws.parse((tmp_path / "s" / "code.txt").read_text().strip()).claims
    assert claims["exp"] == end_of_day("2099-12-31")
    assert main([*base, "--open-until", "2020-01-01"]) == 2  # already passed
    assert main([*base, "--open-until", "soon"]) == 2


def test_the_result_page_shows_an_ended_offer(client, demo):
    now = int(time.time())
    code = jws.sign({"iss": demo.domain, **CLAIMS, "iat": now - 3600, "exp": now - 60}, demo.key, KID)
    html = client.post("/v", data={"code": code}).text
    assert "but the offer ended on" in html and "tone-caution" in html and "no longer an open offer" in html
