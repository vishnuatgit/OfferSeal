import json

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from hireproof.proof import jws, keys

# RFC 8037 appendix A: the Ed25519 key from RFC 8032 and the JWS of "Example of Ed25519 signing".
D = "nWGxne_9WmC6hEr0kuwsxERJxWl7MmkZcDusAxyuf2A"
X = "11qYAYKxCrfVS_7TyWQHOg7hcvPapiMlrwIaaPcHURo"
RFC_JWS = (
    "eyJhbGciOiJFZERTQSJ9.RXhhbXBsZSBvZiBFZDI1NTE5IHNpZ25pbmc."
    "hgyY0il_MGCjP0JzlnLWG1PPOt7-09PGcvMg3AIbQR6dWbhijcNR4ki4iylGjg5BhVsPt9g7sVvpAr_MuM0KAg"
)


def test_rfc8037_test_vector():
    key = Ed25519PrivateKey.from_private_bytes(jws.b64d(D))
    assert keys.public_x(key) == X
    assert jws.sign_raw({"alg": "EdDSA"}, b"Example of Ed25519 signing", key) == RFC_JWS
    assert jws.verify_raw(RFC_JWS, Ed25519PublicKey.from_public_bytes(jws.b64d(X)))
    assert not jws.verify_raw(RFC_JWS.replace("RXhh", "RXhi"), Ed25519PublicKey.from_public_bytes(jws.b64d(X)))


CLAIMS = {"iss": "example.com", "name": "A B", "role": "Intern", "start": "2027-01-01"}


def _raw(header, claims=CLAIMS):
    return jws.sign_raw(header, json.dumps(claims).encode(), keys.new_key())


def test_round_trip_and_link_extraction():
    key = keys.new_key()
    code = jws.sign(CLAIMS, key, "k1")
    parsed = jws.parse(f"https://verifier.example/v#{code}")
    assert parsed.iss == "example.com" and parsed.kid == "k1"
    assert jws.verify_raw(parsed.code, key.public_key())
    assert jws.find_code(f"Letter text\nVerify: https://x.example/v#{code}\n") == code


@pytest.mark.parametrize(
    "header",
    [
        {"alg": "none", "kid": "k"},
        {"alg": "HS256", "kid": "k"},
        {"alg": "RS256", "kid": "k"},
        {"alg": "EdDSA", "kid": "k", "jku": "https://e.test"},
        {"alg": "EdDSA", "kid": "k", "jwk": {}},
        {"alg": "EdDSA", "kid": "k", "x5u": "https://e.test"},
        {"alg": "EdDSA", "kid": "k", "x5c": []},
        {"alg": "EdDSA", "kid": "k", "typ": "JWT"},
    ],
)
def test_refused_headers(header):
    with pytest.raises(jws.CodeError) as err:
        jws.parse(_raw(header))
    assert err.value.refused


@pytest.mark.parametrize(
    "iss",
    [
        "203.0.113.7",
        "localhost",
        "https://example.com",
        "example.com/x",
        "a.localhost",
        "[::1]",
        "example",
        "x.internal",
        "",
    ],
)
def test_issuer_must_be_a_plain_domain(iss):
    with pytest.raises(jws.CodeError) as err:
        jws.parse(_raw({"alg": "EdDSA", "kid": "k"}, {**CLAIMS, "iss": iss}))
    assert not err.value.refused


@pytest.mark.parametrize("text", ["", "abc", "a.b", "eyJ.eyJ.!!", "x" * 5000, "e30.e30.AA"])
def test_malformed_and_oversized(text):
    with pytest.raises(jws.CodeError):
        jws.parse(text)


def test_missing_kid_and_bad_claim_types():
    with pytest.raises(jws.CodeError):
        jws.parse(_raw({"alg": "EdDSA"}))
    with pytest.raises(jws.CodeError):
        jws.parse(_raw({"alg": "EdDSA", "kid": "k"}, {**CLAIMS, "name": 5}))
