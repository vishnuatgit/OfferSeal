"""Roles on signing keys: who holds a key and which kinds of document it may sign."""

import json
import time

import pytest
from fastapi.testclient import TestClient

from offerseal import cli
from offerseal.checks import Status
from offerseal.proof import builder, jws, keys
from offerseal.proof.company import HiringFile, StaticCompanyFiles
from offerseal.proof.verify import verify_code
from offerseal.web.app import create_app

HR, AGENCY = keys.new_key(), keys.new_key()


def company_file() -> HiringFile:
    return HiringFile.model_validate(
        {
            "version": "0.1",
            "updated": "2026-12-01",
            "organisation": {"name": "Cobalt Labs (synthetic)"},
            "email_domains": ["cobalt.example"],
            "keys": [
                {**keys.jwk_entry(HR, "hr"), "holder": "HR team"},
                {**keys.jwk_entry(AGENCY, "agency"), "holder": "Example Staffing", "docs": ["interview"]},
            ],
        }
    )


FILES = StaticCompanyFiles({"cobalt.example": company_file()})


def code(key, kid: str, doc: str | None) -> str:
    claims = {"iss": "cobalt.example", "jti": "r1", "iat": int(time.time()), "name": "Ananya Rao", "role": "Intern"}
    return jws.sign({**claims, "doc": doc}, key, kid)


def test_an_agency_key_signs_interview_invitations():
    out = verify_code(code(AGENCY, "agency", "interview"), FILES)
    assert (
        out.status == Status.PASSED
        and "held by Example Staffing" in out.reason
        and out.key_holder == "Example Staffing"
    )


@pytest.mark.parametrize("doc", ["offer", None])
def test_an_agency_key_cannot_sign_an_offer(doc):
    out = verify_code(code(AGENCY, "agency", doc), FILES)
    assert out.status == Status.WARNING
    assert "may sign only interview invitations, not offer letters" in out.reason.replace(
        "to sign only", "may sign only"
    )


def test_a_key_with_no_roles_signs_anything():
    for doc in ("offer", "interview"):
        assert verify_code(code(HR, "hr", doc), FILES).status == Status.PASSED


def test_the_report_names_the_holder_and_the_kind_of_document():
    client = TestClient(create_app(files=FILES))
    page = client.post("/v", data={"code": code(AGENCY, "agency", "interview")}).text
    assert "held by Example Staffing" in page and "Interview invitation" in page and "Interview date" not in page
    refused = client.post("/v", data={"code": code(AGENCY, "agency", "offer")}).text
    assert "Signature does not match" in refused and "not offer letters" in refused


FORM = {"name": "Cobalt Labs", "domain": "cobalt.example", "key": keys.public_x(AGENCY), "kid": "agency", "roles": "1"}


def test_the_form_sets_roles_only_when_a_box_is_left_out():
    every = builder.build({**FORM, "may_offer": "on", "may_interview": "on", "may_certificate": "on"})["keys"][0]
    assert "docs" not in every
    two = builder.build({**FORM, "may_offer": "on", "may_certificate": "on"})["keys"][0]
    assert two["docs"] == ["offer", "certificate"]
    one = builder.build({**FORM, "may_interview": "on", "holder": "Example Staffing"})["keys"][0]
    assert one["docs"] == ["interview"] and one["holder"] == "Example Staffing"
    with pytest.raises(builder.BuildError, match="at least one"):
        builder.build(FORM)
    with pytest.raises(builder.BuildError, match="100 characters"):
        builder.build({**FORM, "may_offer": "on", "holder": "x" * 101})
    assert "docs" not in builder.build({k: v for k, v in FORM.items() if k != "roles"})["keys"][0]  # older clients


def test_the_companies_form_starts_with_both_boxes_ticked(client):
    page = client.get("/companies").text
    assert 'name="may_offer" value="on" checked' in page and 'name="may_interview" value="on" checked' in page


def test_the_command_line_sets_roles_and_signs_interview_invitations(tmp_path, capsys):
    key = tmp_path / "agency.pem"
    assert cli.main(["keys", "new", "--out", str(key), "--kid", "agency"]) == 0
    hiring = tmp_path / "hiring.json"
    args = ["init", "--domain", "cobalt.example", "--name", "Cobalt Labs", "--key", str(key), "--kid", "agency"]
    assert cli.main([*args, "--holder", "Example Staffing", "--may-sign", "interview", "--out", str(hiring)]) == 0
    entry = json.loads(hiring.read_text())["keys"][0]
    assert entry["holder"] == "Example Staffing" and entry["docs"] == ["interview"]
    for doc, expected in (("interview", 0), ("offer", 1)):
        out = tmp_path / doc
        sign = ["sign", "--key", str(key), "--kid", "agency", "--iss", "cobalt.example", "--doc", doc]
        assert cli.main([*sign, "--name", "A", "--role", "B", "--start", "2027-01-11", "--out-dir", str(out)]) == 0
        assert cli.main(["verify", f"@{out / 'link.txt'}", "--key-file", str(hiring)]) == expected
    capsys.readouterr()
