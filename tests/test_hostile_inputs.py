"""Hostile and unusual input on every route: no crash (500), no hang, and a plain answer."""

import io
import json
import time
import zipfile

import pytest
from PIL import Image
from pypdf import PdfWriter

LINK = "https://offerseal.example/v#eyJhbGciOiJFZERTQSJ9.eyJpc3MiOiJ4In0.sig"
ODD_TEXT = [
    "",
    " \n\t ",
    "​" * 500,  # only invisible characters
    "‮pay fee‬ " * 50,  # right-to-left override
    "a" * 100_001,  # over the limit
    "x" * 99_000,  # one huge word
    "\x00\x01\x02 fee \x7f",
    "😀" * 2000,
    "रुपये " * 3000 + "pay fee",
    "<script>alert(1)</script> Pay Rs 999 fee",
    "Pay Rs " + "9" * 5000,
    "https://" + "a." * 200 + "com/" + "b" * 500,
    "@" * 3000 + "x@y.co " * 500,
    "9" * 20_000,
]


def pdf(pages=1, rotate=0, encrypted=False, box=None):
    w = PdfWriter()
    for _ in range(pages):
        page = w.add_blank_page(595, 842)
        if rotate:
            page.rotate(rotate)
        if box:
            page.cropbox.lower_left, page.cropbox.upper_right = box
    if encrypted:
        w.encrypt("secret")
    b = io.BytesIO()
    w.write(b)
    return b.getvalue()


def png(w, h):
    b = io.BytesIO()
    Image.new("RGB", (w, h), "white").save(b, "PNG")
    return b.getvalue()


def huge_png_header():
    """A tiny file that claims to be 40,000 x 40,000 pixels (a decompression bomb)."""
    data = bytearray(png(1, 1))
    data[16:20] = (40_000).to_bytes(4, "big")
    data[20:24] = (40_000).to_bytes(4, "big")
    return bytes(data)


def zip_bomb_docx():
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", "<w:document>" + "A" * 60_000_000 + "</w:document>")
    return b.getvalue()


FILES = {
    "empty.pdf": b"",
    "truncated.pdf": pdf()[:200],
    "fake.pdf": b"%PDF-1.7\n" + b"\x00" * 5000,
    "encrypted.pdf": pdf(encrypted=True),
    "zip-as.pdf": zip_bomb_docx()[:4000],
    "bomb.png": huge_png_header(),
    "tiny.png": png(1, 1),
    "wide.png": png(12_000, 10),
    "bad.jpg": b"\xff\xd8\xff\xe0" + b"\x00" * 300,
    "bomb.docx": zip_bomb_docx(),
    "notzip.docx": b"PK\x03\x04garbage",
    "weird.eml": b"Subject: =?utf-8?B?////?=\r\nFrom: <<>>\r\nContent-Type: multipart/mixed; boundary=\r\n\r\n--\r\n",
    "../../etc/passwd.txt": b"Pay Rs 999 fee",
    "x.exe": b"MZ\x90\x00",
    "nul\x00name.pdf": pdf(),
}


def ok(response, limit=None):
    assert response.status_code < 500, (response.status_code, response.text[:300])
    return response


@pytest.mark.parametrize("text", ODD_TEXT, ids=range(len(ODD_TEXT)))
def test_odd_text_on_every_text_route(client, text):
    started = time.monotonic()
    ok(client.post("/check", data={"text": text, "mode": "text"}))
    ok(client.post("/check", data={"text": text, "mode": "text", "lang": "hi", "company": text[:300]}))
    ok(client.post("/v", data={"code": text[:9000]}))
    ok(client.post("/recruiter", data={"company": "example.com", "contact": text[:500]}))
    ok(client.post("/share", data={"title": text[:200], "text": text, "url": text[:300]}))
    ok(client.post("/api/v1/check", json={"text": text[:100_000]}))
    ok(client.post("/api/v1/verify", json={"code": text[:8192]}))
    ok(client.post("/companies/check", data={"domain": text[:300]}))
    ok(client.post("/screen", data={"step": "jd", "jd": text}))
    assert time.monotonic() - started < 30


@pytest.mark.parametrize("name", list(FILES), ids=lambda n: n.replace("\x00", "0"))
def test_odd_files_on_every_upload_route(client, name):
    data = FILES[name]
    started = time.monotonic()
    ok(client.post("/check", data={"mode": "pdf"}, files={"file": (name, data, "application/octet-stream")}))
    ok(client.post("/v", files={"file": (name, data, "application/octet-stream")}))
    ok(client.post("/share", files={"file": (name, data, "application/octet-stream")}))
    ok(client.post("/api/v1/stamp", files={"file": (name, data, "application/pdf")}, data={"link": LINK}))
    cvs = [("cvs", (name, data, "application/octet-stream"))]
    ok(client.post("/screen", data={"step": "cvs", "must": "Python"}, files=cvs))
    ok(client.post("/api/v1/screen", data={"jd": "Python required"}, files=cvs))
    assert time.monotonic() - started < 60


def test_wrong_json_and_types(client):
    for path in ("/api/v1/check", "/api/v1/verify", "/api/v1/qr", "/api/v1/feedback"):
        for body in (b"", b"null", b"[]", b"{", b'{"text": 5}', b'{"code": ["x"]}', b"\xff\xfe", b'{"link": null}'):
            r = ok(client.post(path, content=body, headers={"Content-Type": "application/json"}))
            assert r.status_code in (200, 400, 413, 422), (path, body, r.status_code)
    contacts = [{"kind": "email", "value": "a@b.co", "channel": "x" * 10_000}] * 20
    ok(client.post("/api/v1/check", json={"text": "hi", "contacts": contacts}))


def test_odd_form_values(client):
    for mode in ("", "pdf", "text", "x" * 1000):
        ok(client.post("/check", data={"text": "Pay Rs 99 fee", "mode": mode, "sample": "../../x", "lang": "\x00"}))
    for kind in ("", "email", "phone", "nope"):
        for company in ("localhost", "127.0.0.1", "http://[::1]/", "a" * 300, "例え.jp", "xn--r8jz45g.jp"):
            ok(client.post("/recruiter", data={"company": company, "contact": "a@b.co", "kind": kind}))
    for domain in ("localhost", "127.0.0.1", "[::1]", "a" * 300, "例え.jp", "exa mple.com", "https://x.com:8443/a"):
        ok(client.post("/companies/check", data={"domain": domain}))
    form = {"org": "X" * 6000, "domain": "example.com", "key": "-----BEGIN PRIVATE KEY-----\nabc", "kid": "\n" * 70}
    ok(client.post("/companies", data=form))
    ok(client.post("/screen", data={"step": "cvs", "must": "\n".join(["Python"] * 2000), "min_cgpa": "nan"}))
    ok(client.post("/screen", data={"step": "cvs", "must": "Python", "min_cgpa": "1e309"}))


def test_stamp_edge_cases(client):
    for data in (pdf(rotate=90), pdf(box=((100, 100), (300, 300)))):
        r = ok(client.post("/api/v1/stamp", files={"file": ("l.pdf", data, "application/pdf")}, data={"link": LINK}))
        assert r.status_code == 200
    for link in ("", "javascript:alert(1)", "https://x/v#eyJ a", LINK + "\n" + LINK, "https://x/v#eyJ" + "a" * 10_000):
        ok(client.post("/api/v1/stamp", files={"file": ("l.pdf", pdf(), "application/pdf")}, data={"link": link}))


def test_many_cvs_and_big_batches(client):
    cv = ("cvs", ("a.txt", b"Python SQL", "text/plain"))
    ok(client.post("/api/v1/screen", data={"jd": "Python"}, files=[cv] * 25))
    ok(client.post("/screen", data={"step": "cvs", "must": "Python"}, files=[cv] * 25))


def test_json_api_answers_are_json(client):
    r = ok(client.post("/api/v1/check", json={"text": "Pay Rs 999 fee"}))
    assert r.headers["content-type"].startswith("application/json")
    json.loads(r.text)
