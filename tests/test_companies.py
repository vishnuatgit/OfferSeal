"""The companies form: hiring.json built from plain fields, with only a public key."""

from __future__ import annotations

import json
from datetime import date

import pytest
from fastapi.testclient import TestClient

from hireproof.proof import builder, keys
from hireproof.proof.company import StaticCompanyFiles, parse_file
from hireproof.web.app import create_app

KEY = keys.new_key()
ENTRY = json.dumps(keys.jwk_entry(KEY, "2026-12", start="2026-12-01"), indent=2)
PEM = keys.to_pem(KEY).decode()
FORM = {
    "name": "Acme Labs Private Limited",
    "domain": "https://acme.example/",
    "key": ENTRY,
    "emails": "acme.example, @hr.acme.example",
    "phones": "+91 90000 00000 (call, WhatsApp)\n080 4000 0000",
    "agencies": "Example Staffing, examplestaffing.example\nCampus Connect",
    "careers": "https://acme.example/careers",
    "cin": "u72900ka2020ptc123456",
    "never_charges": "on",
}


@pytest.fixture
def client():
    return TestClient(create_app(files=StaticCompanyFiles({})))


def test_build_makes_a_valid_file():
    data = builder.build(FORM, today=date(2026, 12, 10))
    parsed = parse_file(builder.to_json(data).encode())
    assert parsed.organisation.cin == "U72900KA2020PTC123456"
    assert parsed.email_domains == ["acme.example", "hr.acme.example"]
    assert [p.channels for p in parsed.phone_numbers] == [["call", "whatsapp"], ["call"]]
    assert parsed.agencies[0].domain == "examplestaffing.example" and parsed.agencies[1].domain is None
    assert parsed.never_charges_candidates and parsed.keys[0].kid == "2026-12"
    assert parsed.keys[0].x == keys.public_x(KEY) and data["updated"] == "2026-12-10"


def test_key_formats_and_defaults():
    pem = (
        KEY.public_key()
        .public_bytes(
            __import__("cryptography.hazmat.primitives.serialization", fromlist=["x"]).Encoding.PEM,
            __import__(
                "cryptography.hazmat.primitives.serialization", fromlist=["x"]
            ).PublicFormat.SubjectPublicKeyInfo,
        )
        .decode()
    )
    for text in (pem, keys.public_x(KEY)):
        entry = builder.public_key(text, "", "2026-12-10")
        assert entry["x"] == keys.public_x(KEY) and entry["kid"] == "2026-12"
    data = builder.build({"name": "A", "domain": "a.example", "key": keys.public_x(KEY)})
    assert data["email_domains"] == ["a.example"] and data["never_charges_candidates"] is False


@pytest.mark.parametrize(
    "secret",
    [PEM, json.dumps({**json.loads(ENTRY), "d": "x" * 43}), PEM.replace("\n", " ")],
)
def test_private_keys_are_refused(secret):
    with pytest.raises(builder.BuildError, match="private key"):
        builder.build({**FORM, "key": secret})
    with pytest.raises(builder.BuildError, match="private key"):
        builder.build({**FORM, "agencies": secret})  # in any field


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("name", "", "company's name"),
        ("domain", "not a domain", "not a domain name"),
        ("domain", "localhost", "not a domain name"),
        ("key", "", "Paste your public key"),
        ("key", "hello", "doesn't look like a public key"),
        ("key", '{"kid": "a"}', "no 'x' value"),
        ("key", '{"x": "' + "A" * 43 + '", "crv": "X25519"}', "Only Ed25519"),
        ("kid", "has spaces", "kid"),
        ("phones", "call me", "not a phone number"),
        ("agencies", ", x.example", "agency name"),
        ("careers", "http://acme.example/careers", "not a web address"),
        ("cin", "123", "21 letters"),
        ("emails", "acme dot example", "not a domain name"),
    ],
)
def test_plain_messages_for_bad_fields(field, value, message):
    with pytest.raises(builder.BuildError, match=message):
        builder.build({**FORM, field: value})


def test_too_many_lines():
    with pytest.raises(builder.BuildError, match="at most 50"):
        builder.build({**FORM, "phones": "\n".join(["+91 90000 00000"] * 51)})


def test_form_page_preview_and_download(client):
    r = client.get("/companies")
    assert r.status_code == 200 and 'name="key"' in r.text and "data-key-guard" in r.text
    r = client.post("/companies", data={**FORM, "action": "preview"})
    assert r.status_code == 200 and "Your hiring.json is ready" in r.text
    assert "https://acme.example/.well-known/hiring.json" in r.text and "Example Staffing" in r.text
    r = client.post("/companies", data={**FORM, "action": "download"})
    assert r.headers["content-type"].startswith("application/json")
    assert 'filename="hiring.json"' in r.headers["content-disposition"]
    assert parse_file(r.content).organisation.name == "Acme Labs Private Limited"


def test_a_pasted_private_key_is_refused_and_never_shown_back(client):
    r = client.post("/companies", data={**FORM, "key": PEM, "action": "preview"})
    assert r.status_code == 400 and "That is a private key" in r.text
    assert "PRIVATE KEY" not in r.text.split("<main", 1)[-1].replace("That is a private key", "")
    assert PEM.splitlines()[1] not in r.text


def test_form_errors_keep_what_was_typed(client):
    r = client.post("/companies", data={**FORM, "phones": "call me", "action": "preview"})
    assert r.status_code == 400 and "not a phone number" in r.text and "Acme Labs Private Limited" in r.text
