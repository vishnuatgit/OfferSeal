import json

from offerseal import cli, engine
from offerseal.online import HttpcoreOpener, SafeFetcher
from offerseal.proof.company import OnlineCompanyFiles
from offerseal.report import Document


def _setup(tmp_path):
    key = tmp_path / "k.pem"
    assert cli.main(["keys", "new", "--out", str(key), "--kid", "2026-12"]) == 0
    assert cli.main(["keys", "new", "--out", str(key)]) == 2  # never overwrites a key
    out = tmp_path / "hiring.json"
    assert (
        cli.main(
            [
                "init",
                "--domain",
                "example.com",
                "--name",
                "Example Labs",
                "--key",
                str(key),
                "--kid",
                "2026-12",
                "--phone",
                "+91 90000 11111:call,whatsapp",
                "--agency",
                "Example Staffing=staffing.example",
                "--out",
                str(out),
            ]
        )
        == 0
    )
    assert (
        cli.main(
            [
                "sign",
                "--key",
                str(key),
                "--kid",
                "2026-12",
                "--iss",
                "example.com",
                "--name",
                "Rahul Verma",
                "--role",
                "Intern",
                "--start",
                "2027-02-01",
                "--pay",
                "INR 30,000 per month",
                "--verifier",
                "https://verifier.example",
                "--out-dir",
                str(tmp_path / "s"),
            ]
        )
        == 0
    )
    return out, tmp_path / "s"


def test_keys_init_sign_and_offline_verify(tmp_path, capsys):
    hiring, signed = _setup(tmp_path)
    data = json.loads(hiring.read_text())
    assert data["never_charges_candidates"] is True
    assert data["phone_numbers"][0]["channels"] == ["call", "whatsapp"]
    for name in ("code.txt", "link.txt", "qr.png", "qr.svg"):
        assert (signed / name).exists()
    assert (signed / "qr.png").read_bytes().startswith(b"\x89PNG")
    link = (signed / "link.txt").read_text().strip()
    assert link.startswith("https://verifier.example/v#") and len(link) < 1000
    capsys.readouterr()
    assert cli.main(["verify", f"@{signed / 'link.txt'}", "--key-file", str(hiring)]) == 0
    assert "Signed by example.com" in capsys.readouterr().out
    letter = tmp_path / "letter.txt"
    letter.write_text("Dear Rahul Verma, you join as Intern on 1 February 2027 at INR 31,000 per month.")
    assert cli.main(["verify", f"@{signed / 'code.txt'}", "--key-file", str(hiring), "--letter", str(letter)]) == 1


def test_cli_signed_letter_verifies_against_a_local_test_server(tmp_path, local_server):
    hiring, signed = _setup(tmp_path)
    base = local_server({"/.well-known/hiring.json": hiring.read_bytes()})
    files = OnlineCompanyFiles(
        SafeFetcher(HttpcoreOpener(public_only=False), strict=False),
        url_for=lambda domain: f"{base}/.well-known/hiring.json",
    )
    report = engine.run(Document(code=(signed / "link.txt").read_text()), files)
    assert report.proof.text == "Signed by example.com"
    assert files.fetches == 1


def test_check_command(tmp_path, capsys):
    offer = tmp_path / "offer.txt"
    offer.write_text("Pay the registration fee of Rs. 999 to hr@ybl now.")
    assert cli.main(["check", str(offer), "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["warnings"]["kind"] == "serious"


def test_bad_input_is_reported_not_raised(tmp_path):
    assert (
        cli.main(
            [
                "sign",
                "--key",
                str(tmp_path / "missing.pem"),
                "--kid",
                "k",
                "--iss",
                "example.com",
                "--name",
                "A",
                "--role",
                "B",
                "--start",
                "2027-01-01",
            ]
        )
        == 2
    )
    assert cli.main(["init", "--domain", "http://x", "--name", "A", "--key", "k.pem"]) == 2
