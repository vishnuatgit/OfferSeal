"""The Python library: hireproof.check_text, check_file and verify."""

from __future__ import annotations

import pytest

import hireproof
from hireproof.extract import ExtractError
from hireproof.proof.company import StaticCompanyFiles

SCAM = "Congratulations! Pay the registration fee of Rs. 1,500 to UPI ID hr.desk@ybl to confirm your seat."


@pytest.fixture
def files(demo):
    return StaticCompanyFiles({demo.domain: demo.file})


def test_check_text():
    report = hireproof.check_text(SCAM)
    assert report.warnings.kind == "serious" and report.proof.kind == "not_signed"
    assert report.by_id("fee_request").evidence[0].quote


def test_check_text_with_a_code(demo, files):
    report = hireproof.check_text(demo.letter(), code=demo.code, files=files)
    assert report.proof.kind == "signed" and report.signed.iss == demo.domain


def test_check_text_reads_pasted_email_source():
    source = "Received: by mx.example.net\nFrom: HR <hr.offer.desk@gmail.com>\nSubject: Offer\n\n" + SCAM
    report = hireproof.check_text(source)
    assert report.by_id("free_mail_sender").status.value == "warning"


def test_check_file_from_a_path_and_from_bytes(tmp_path):
    path = tmp_path / "offer.txt"
    path.write_text(SCAM, encoding="utf-8")
    assert hireproof.check_file(path).warnings.kind == "serious"
    assert hireproof.check_file(SCAM.encode(), filename="offer.txt").warnings.kind == "serious"
    with pytest.raises(ExtractError):
        hireproof.check_file(b"%PDF-1.7 broken", filename="offer.pdf")


def test_verify(demo, files):
    assert hireproof.verify(demo.code, files=files).proof.kind == "signed"
    edited = hireproof.verify(f"https://x.example/v#{demo.code}", letter_text=demo.letter(edited=True), files=files)
    assert edited.proof.kind == "mismatch"


def test_package_exports():
    assert set(hireproof.__all__) >= {"check_text", "check_file", "verify"}
    with pytest.raises(AttributeError):
        hireproof.no_such_thing  # noqa: B018
