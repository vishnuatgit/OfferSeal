"""End-to-end smoke test for a running OfferSeal.

    python scripts/smoke.py http://127.0.0.1:8000
    python scripts/smoke.py https://your-service.onrender.com

Standard library only, so it runs anywhere: on a laptop, inside the Docker image in CI, and against the live
site after every deploy. It reads pages, checks the security headers, runs example offers, verifies both demo
letters, uploads the demo QR code as an image and an email file, and calls the JSON API. It makes 10 POST
requests, well under the default rate limit (30 a minute). Exit code 0 when everything passes, 1 otherwise.
"""

from __future__ import annotations

import html
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

EML = (
    "Received: by mx.example.net\n"
    "Authentication-Results: mx.example.net; spf=fail smtp.mailfrom=gmail.com; dmarc=fail\n"
    "From: Hiring Desk <hiring.desk.offer@gmail.com>\n"
    "Subject: Offer letter\n"
    "Message-ID: <smoke@example>\n"
    "Content-Type: text/plain; charset=utf-8\n\n"
    "Congratulations, you are selected. Pay the registration fee of Rs. 1,500 to confirm your joining.\n"
)


class Smoke:
    def __init__(self, base: str, timeout: float = 60):
        if not base.startswith(("http://", "https://")):
            raise ValueError("the address must start with http:// or https://")
        self.base = base.rstrip("/")
        self.timeout = timeout
        self.failures: list[str] = []
        self.passed = 0

    def request(self, method: str, path: str, data: bytes | None = None, headers: dict | None = None):
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=headers or {})  # noqa: S310 (http/https only, checked in __init__)
        req.add_header("User-Agent", "OfferSeal-smoke")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:  # noqa: S310
                return r.status, dict(r.headers), r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read().decode("utf-8", "replace")

    def form(self, path: str, fields: dict[str, str]):
        body = urllib.parse.urlencode(fields).encode()
        return self.request("POST", path, body, {"Content-Type": "application/x-www-form-urlencoded"})

    def upload(self, path: str, filename: str, content: bytes, mime: str, fields: dict[str, str] | None = None):
        boundary = uuid.uuid4().hex
        parts = []
        for name, value in (fields or {}).items():
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n'
            f"Content-Type: {mime}\r\n\r\n".encode()
            + content
            + b"\r\n"
        )
        body = b"".join(parts) + f"--{boundary}--\r\n".encode()
        return self.request("POST", path, body, {"Content-Type": f"multipart/form-data; boundary={boundary}"})

    def expect(self, name: str, ok: bool, detail: str = "") -> bool:
        if ok:
            self.passed += 1
            print(f"  ok    {name}")
        else:
            self.failures.append(name)
            print(f"  FAIL  {name}{': ' + detail if detail else ''}")
        return ok

    def page(self, path: str, marker: str, status: int = 200):
        code, headers, body = self.request("GET", path)
        self.expect(
            f"GET {path}", code == status and marker in body, f"HTTP {code}, marker {marker!r} found: {marker in body}"
        )
        return headers, body

    def run(self) -> int:
        print(f"OfferSeal smoke test: {self.base}\n")
        started = time.monotonic()

        print("Pages")
        headers, _ = self.page("/", "Check a job offer")
        for path, marker in [
            ("/v", "Verify a signed letter"),
            ("/recruiter", "Is this recruiter official?"),
            ("/companies", "Make your offer letters checkable"),
            ("/examples", "Try it with example offers"),
            ("/about", "About OfferSeal"),
            ("/learn", "Spot a fake job offer"),
            ("/demo", "Try it with two demo letters"),
            ("/health", '"status":"ok"'),
            ("/.well-known/hiring.json", '"kty":"OKP"'),
            ("/static/manifest.json", '"OfferSeal"'),
            ("/screen", "Screen CVs against your job description"),
            ("/robots.txt", "User-agent"),
        ]:
            self.page(path, marker)
        self.page("/no-such-page", "OfferSeal", status=404)

        print("\nSecurity headers")
        low = {k.lower(): v for k, v in headers.items()}
        csp = low.get("content-security-policy", "")
        self.expect(
            "Content-Security-Policy blocks inline scripts",
            "script-src 'self'" in csp and "unsafe-inline" not in csp.split("script-src", 1)[-1].split(";")[0],
            csp[:80],
        )
        self.expect("X-Content-Type-Options: nosniff", low.get("x-content-type-options") == "nosniff")
        self.expect("Referrer-Policy set", bool(low.get("referrer-policy")))
        self.expect("No server version leaked", "uvicorn" not in low.get("server", "").lower())

        print("\nChecking offers")
        code, _, body = self.form("/check", {"sample": "fee-upi"})
        self.expect("a fee scam gets serious warnings", code == 200 and "Serious warning signs" in body, f"HTTP {code}")
        code, _, body = self.form("/check", {"sample": "genuine-internship"})
        self.expect(
            "a genuine offer gets no serious warning",
            code == 200 and "Serious warning signs" not in body,
            f"HTTP {code}",
        )

        print("\nThe proof")
        for variant, want in (("valid", "Signed by"), ("edited", "The code is real, but this letter")):
            _, letter = self.page(f"/demo/letter/{variant}", "OfferSeal Demo Labs")
            found = re.search(r'name="text" value="([^"]*)"', letter)
            if self.expect(f"the {variant} demo letter carries its text", bool(found)):
                code, _, body = self.form("/check", {"text": html.unescape(found.group(1))})
                self.expect(f"the {variant} letter shows {want!r}", code == 200 and want in body, f"HTTP {code}")
        code, _, png = self._bytes("/demo/qr.png")
        if self.expect("GET /demo/qr.png", code == 200 and png.startswith(b"\x89PNG"), f"HTTP {code}"):
            code, _, body = self.upload("/v", "qr.png", png, "image/png", {"code": ""})
            self.expect("a photo of the QR code verifies", code == 200 and "Signed by" in body, f"HTTP {code}")

        print("\nFor companies")
        _, _, demo_file = self.request("GET", "/.well-known/hiring.json")
        try:
            x = json.loads(demo_file)["keys"][0]["x"]
        except (ValueError, KeyError, IndexError, TypeError):
            x = ""
        fields = {"name": "Smoke Test Labs", "domain": "smoke.example", "key": x, "never_charges": "on"}
        code, _, body = self.form("/companies", {**fields, "action": "preview"})
        self.expect("the form makes a hiring.json", code == 200 and "Your hiring.json is ready" in body, f"HTTP {code}")
        code, _, body = self.form(
            "/companies", {**fields, "key": "-----BEGIN PRIVATE KEY-----\nMC4CAQ\n-----END PRIVATE KEY-----"}
        )
        self.expect("the form refuses a private key", code == 400 and "That is a private key" in body, f"HTTP {code}")

        print("\nFor colleges")
        self.page("/.well-known/placements.json", '"recruiters"')
        _, page = self.page("/college", "Let students check offers against your recruiter list")
        found = re.search(r'href="/college/([^"/]+)"', page)
        if self.expect("the college page links the demo college", bool(found)):
            site = found.group(1)
            self.page(f"/college/{site}", "against your college")
            code, _, body = self.form("/check", {"sample": "genuine-internship", "college": site})
            self.expect("a campus recruiter's own address is on the list", code == 200 and "On your college" in body)
            code, _, body = self.form("/check", {"sample": "campus-name-misused", "college": site})
            self.expect(
                "a campus name from another address doesn't match", code == 200 and "t match your college" in body
            )

        print("\nCheck your CV (ATS)")
        self.page("/ats", "Will your CV get past the first look?")
        code, _, body = self.form("/ats", {"sample": "1"})
        self.expect(
            "the sample CV gets a match and suggestions", code == 200 and "Fix these first" in body, f"HTTP {code}"
        )
        code, _, body = self.form("/ats", {"jd": "Requirements: Python, SQL", "cv_text": "Asha\nSkills: Python, Excel"})
        self.expect("a missing skill is suggested", code == 200 and "Add SQL" in body, f"HTTP {code}")
        payload = json.dumps({"cv_text": "Skills: Python", "job_description": "Requirements: Python, SQL"}).encode()
        code, _, body = self.request("POST", "/api/v1/ats", payload, {"Content-Type": "application/json"})
        try:
            match = json.loads(body)["match"]
        except (ValueError, KeyError, TypeError):
            match = None
        self.expect("the ATS API answers", code == 200 and match == 50, f"HTTP {code}, match {match}")

        print("\nOther inputs")
        code, _, body = self.upload("/check", "offer.eml", EML.encode(), "message/rfc822")
        self.expect(
            "an email file is read and its sender checked", code == 200 and "free email service" in body, f"HTTP {code}"
        )
        payload = json.dumps(
            {"text": "Pay the registration fee of Rs. 1,500 to UPI ID hr.desk@ybl to confirm."}
        ).encode()
        code, _, body = self.request("POST", "/api/v1/check", payload, {"Content-Type": "application/json"})
        try:
            kind = json.loads(body)["warnings"]["kind"]
        except (ValueError, KeyError, TypeError):
            kind = None
        self.expect("the JSON API answers", code == 200 and kind == "serious", f"HTTP {code}, kind {kind}")

        took = time.monotonic() - started
        print(f"\n{self.passed} passed, {len(self.failures)} failed, in {took:.1f} s")
        return 1 if self.failures else 0

    def _bytes(self, path: str):
        req = urllib.request.Request(self.base + path, headers={"User-Agent": "OfferSeal-smoke"})  # noqa: S310
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:  # noqa: S310
                return r.status, dict(r.headers), r.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), b""


if __name__ == "__main__":
    if len(sys.argv) != 2 or not sys.argv[1].startswith(("http://", "https://")):
        sys.exit("usage: python scripts/smoke.py http://127.0.0.1:8000")
    sys.exit(Smoke(sys.argv[1]).run())
