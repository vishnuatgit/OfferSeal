"""Ed25519 keys: make, save, load, and publish as a JWK entry."""

from __future__ import annotations

import os
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from offerseal.proof.jws import b64e


def new_key() -> Ed25519PrivateKey:
    return Ed25519PrivateKey.generate()


def to_pem(key: Ed25519PrivateKey) -> bytes:
    return key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )


def save_private(key: Ed25519PrivateKey, path: Path) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(to_pem(key))


def load_private(data: bytes) -> Ed25519PrivateKey:
    key = serialization.load_pem_private_key(data, password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("not an Ed25519 private key")
    return key


def public_x(key: Ed25519PrivateKey | Ed25519PublicKey) -> str:
    public = key.public_key() if isinstance(key, Ed25519PrivateKey) else key
    return b64e(public.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw))


def jwk_entry(key: Ed25519PrivateKey | Ed25519PublicKey, kid: str, status: str = "active", start: str | None = None):
    entry = {"kid": kid, "kty": "OKP", "crv": "Ed25519", "x": public_x(key), "status": status}
    if start:
        entry["from"] = start
    return entry
