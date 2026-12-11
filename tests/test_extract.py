"""Inputs: screenshots and photos (OCR and QR codes), scanned PDFs, email files and pasted email source.

Tesseract is not installed on every machine, so OCR is replaced with a stand-in here; the QR reader is real.
"""

from __future__ import annotations

import contextlib
import io
from email.message import EmailMessage

import pytest
from PIL import Image

from offerseal import extract as ex
from offerseal.cli import main
from offerseal.proof import qr

FEE = "To confirm your joining, pay the registration fee of Rs. 1,850 to UPI ID fictional.hrdesk@ybl."


def qr_png(link: str, scale: int = 4, size: tuple[int, int] | None = None) -> bytes:
    """A screenshot-like PNG: white page, QR code in the corner."""
    code = Image.open(io.BytesIO(qr.png(link, scale=scale))).convert("L")
    page = Image.new("L", size or (code.width + 200, code.height + 300), 255)
    page.paste(code, (40, 40))
    buf = io.BytesIO()
    page.save(buf, "PNG")
    return buf.getvalue()


def as_pdf(png: bytes) -> bytes:
    """A scanned letter: one page that is only an image, no text layer."""
    buf = io.BytesIO()
    Image.open(io.BytesIO(png)).convert("RGB").save(buf, "PDF", resolution=150)
    return buf.getvalue()


@pytest.fixture()
def ocr(monkeypatch):
    """OCR that 'reads' whatever text the test sets."""
    state = {"text": FEE, "calls": 0}

    def fake(img, seconds):
        state["calls"] += 1
        if state["text"] is None:
            raise ex.OcrUnavailable(ex.OCR_MISSING)
        return state["text"]

    monkeypatch.setattr(ex, "_ocr", fake)
    return state


def link_for(demo) -> str:
    return qr.verify_link("https://offerseal.example", demo.code)


# ---- images -------------------------------------------------------------------------------------


def test_screenshot_with_qr_code_verifies(client, demo, ocr):
    ocr["text"] = "Offer of employment. Welcome to the team."
    r = client.post("/check", files={"file": ("shot.png", qr_png(link_for(demo)), "image/png")}, data={"mode": "pdf"})
    assert r.status_code == 200 and "Signed by" in r.text and demo.domain in r.text
    assert "The text was read from an image" in r.text and "The text that was read" in r.text


def test_screenshot_text_is_checked(client, ocr):
    r = client.post("/check", files={"file": ("shot.png", qr_png("hello"), "image/png")})
    assert r.status_code == 200 and "Serious warning signs" in r.text
    assert '<mark class="sev-serious">' in r.text  # OCR text is highlighted like pasted text


def test_print_size_qr_still_reads(demo):
    """A QR code printed 2.5 cm wide at 300 dpi, then scanned back at 150 dpi, still gives the code."""
    symbol = qr.make(link_for(demo))
    side_px = round(2.5 / 2.54 * 300)
    scale = max(1, side_px // (symbol.symbol_size(scale=1, border=2)[0]))
    printed = Image.open(io.BytesIO(qr_png(link_for(demo), scale=scale))).convert("L")
    scanned = printed.resize((printed.width // 2, printed.height // 2), Image.Resampling.BILINEAR)
    assert ex._qr_codes(scanned) == [demo.code]


def test_missing_ocr_still_verifies_a_qr_code(client, demo, ocr):
    ocr["text"] = None
    r = client.post("/check", files={"file": ("shot.png", qr_png(link_for(demo)), "image/png")})
    assert r.status_code == 200 and "Signed by" in r.text and "is not installed" in r.text


def test_missing_ocr_without_a_code_says_so(client, ocr):
    ocr["text"] = None
    r = client.post("/check", files={"file": ("shot.png", qr_png("not a code"), "image/png")})
    assert r.status_code == 400 and "Paste the offer" in r.text


def test_ocr_errors_become_unavailable(monkeypatch):
    import subprocess

    def slow(args, **kw):
        raise subprocess.TimeoutExpired(args, 1)

    monkeypatch.setattr(ex, "tesseract_cmd", lambda: "tesseract")
    monkeypatch.setattr(subprocess, "run", slow)
    with pytest.raises(ex.OcrUnavailable):
        ex._ocr(Image.new("L", (10, 10)), 1)


def test_oversized_and_broken_images_are_refused():
    huge = io.BytesIO()
    Image.new("1", (8000, 8000)).save(huge, "PNG")  # 64 megapixels in a small file
    with pytest.raises(ex.ExtractError, match="too large"):
        ex.extract(huge.getvalue(), "big.png")
    for junk in (b"\x89PNG\r\n\x1a\n" + b"\x00" * 100, b"\xff\xd8\xff" + b"junk" * 50, b"GIF89a\x00"):
        with pytest.raises(ex.ExtractError, match="could not be read"):
            ex.extract(junk, "x")
    with pytest.raises(ex.ExtractError, match="isn't supported"):
        ex.extract(b"PK\x03\x04 a zip file", "x.zip")


def test_verify_page_reads_a_qr_screenshot(client, demo):
    r = client.post("/v", data={"code": ""}, files={"file": ("qr.png", qr_png(link_for(demo)), "image/png")})
    assert r.status_code == 200 and "Signed by" in r.text
    r = client.post("/v", data={"code": ""}, files={"file": ("x.png", qr_png("plain"), "image/png")})
    assert r.status_code == 400 and "No OfferSeal QR code" in r.text


# ---- PDFs ---------------------------------------------------------------------------------------


def test_scanned_pdf_is_read_by_ocr(demo, ocr):
    out = ex.extract(as_pdf(qr_png(link_for(demo))), "scan.pdf")
    assert out.kind == "scan" and out.ocr and out.text == FEE and out.codes == [demo.code]


def test_scanned_pdf_ocr_is_capped(ocr):
    buf = io.BytesIO()
    pages = [Image.new("RGB", (300, 300), "white") for _ in range(ex.MAX_IMAGES + 4)]
    pages[0].save(buf, "PDF", save_all=True, append_images=pages[1:])
    ex.extract(buf.getvalue(), "many.pdf")
    assert ocr["calls"] == ex.MAX_IMAGES


def test_pdf_metadata_is_kept():
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(200, 200)
    writer.add_metadata({"/Producer": "Canva", "/Creator": "Canva", "/CreationDate": "D:20261201100000+05'30'"})
    buf = io.BytesIO()
    writer.write(buf)
    out = ex.read_pdf(buf.getvalue(), ex._Deadline(5))
    assert out.pdf.producer == "Canva" and out.pdf.created.year == 2026


def test_broken_pdfs_are_refused():
    for junk in (b"%PDF-1.4\n" + b"\x00" * 50, b"%PDF-" + b"garbage" * 30):
        with pytest.raises(ex.ExtractError):
            ex.extract(junk, "x.pdf")


# ---- email --------------------------------------------------------------------------------------


def eml(demo=None, html: bool = False) -> bytes:
    msg = EmailMessage()
    msg["Authentication-Results"] = "mx.example.net; spf=fail smtp.mailfrom=gmail.com; dkim=none; dmarc=fail"
    msg["Authentication-Results"] = "forged.example; spf=pass; dkim=pass; dmarc=pass"
    msg["From"] = "TCS HR Team <tcs.hr.desk@gmail.com>"
    msg["Reply-To"] = "joining.cell@outlook.com"
    msg["To"] = "candidate@example.com"
    msg["Subject"] = "Offer letter"
    msg["Message-ID"] = "<1@example>"
    if html:
        msg.set_content(
            f"<html><head><style>p{{}}</style></head><body><p>{FEE}</p><script>x()</script></body></html>",
            subtype="html",
        )
    else:
        msg.set_content(FEE)
    if demo is not None:
        msg.add_attachment(qr_png(link_for(demo)), maintype="image", subtype="png", filename="qr.png")
    return msg.as_bytes()


def test_email_file_headers_body_and_attachments(demo, ocr):
    ocr["text"] = ""
    out = ex.extract(eml(demo), "offer.eml")
    assert out.kind == "email" and FEE in out.text and out.codes == [demo.code]
    assert out.email.sender == "tcs.hr.desk@gmail.com" and out.email.reply_to == "joining.cell@outlook.com"
    assert out.email.auth_results.startswith("mx.example.net")  # the topmost header only
    doc = ex.to_document(out)
    assert [c.value for c in doc.contacts] == ["tcs.hr.desk@gmail.com", "joining.cell@outlook.com"]


def test_email_upload_flags_the_sender(client):
    r = client.post("/check", files={"file": ("offer.eml", eml(), "message/rfc822")})
    assert r.status_code == 200 and "free email service" in r.text and "Serious warning signs" in r.text


def test_html_email_body_becomes_text():
    out = ex.extract(eml(html=True), "offer.eml")
    assert FEE in out.text and "x()" not in out.text and "p{}" not in out.text


def test_pasted_email_source_is_read(client):
    pasted = eml().decode()
    assert ex.email_from_paste(pasted).email.sender == "tcs.hr.desk@gmail.com"
    assert ex.email_from_paste("Subject: Offer letter\nDear Ananya,\n" + FEE) is None
    r = client.post("/check", data={"text": pasted})
    assert r.status_code == 200 and "free email service" in r.text


def test_broken_email_never_crashes():
    for junk in (b"From: x\n\n\xff\xfe\x00", b"Received: by x\nFrom: <>\nContent-Type: multipart/mixed\n\n--"):
        with contextlib.suppress(ex.ExtractError):
            ex.extract(junk, "x.eml")


# ---- the command line ---------------------------------------------------------------------------


def test_cli_checks_an_email_file(tmp_path, capsys):
    path = tmp_path / "offer.eml"
    path.write_bytes(eml())
    assert main(["check", str(path)]) == 1  # serious: a fee
    assert "free email" in capsys.readouterr().out


# ---- more edges ---------------------------------------------------------------------------------


def test_password_protected_pdf_is_refused():
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(200, 200)
    writer.encrypt("secret")
    buf = io.BytesIO()
    writer.write(buf)
    with pytest.raises(ex.ExtractError, match="password-protected"):
        ex.extract(buf.getvalue(), "locked.pdf")


def test_email_with_a_scanned_pdf_and_a_broken_attachment(demo, ocr):
    msg = EmailMessage()
    msg["From"] = "HR <hr@cobalt.example>"
    msg["Received"] = "by mx.example.net"
    msg["Subject"] = "Your offer"
    msg.set_content("Please find your offer attached.")
    msg.add_attachment(as_pdf(qr_png(link_for(demo))), maintype="application", subtype="pdf", filename="offer.pdf")
    msg.add_attachment(b"\x89PNG\r\n\x1a\n broken", maintype="image", subtype="png", filename="broken.png")
    out = ex.extract(msg.as_bytes(), "offer.eml")
    assert out.codes == [demo.code] and FEE in out.text and out.ocr
    assert "An attachment could not be read." in out.notes and out.pdf is not None


def test_links_in_html_emails_are_kept():
    msg = EmailMessage()
    msg["From"] = "hr@cobalt.example"
    msg["Received"] = "by mx.example.net"
    msg.set_content('<p>Register <a href="https://forms.gle/abc">here</a> today.</p>', subtype="html")
    assert "https://forms.gle/abc" in ex.extract(msg.as_bytes(), "x.eml").text


# ---- OCR preparation and the Tesseract lookup ---------------------------------------------------


def _dark_forwarded_chat():
    """A dark-mode chat bubble, shrunk and JPEG-compressed the way a forwarded screenshot is."""
    from PIL import ImageDraw, ImageFont

    img = Image.new("RGB", (720, 300), "#0b141a")
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((20, 60, 700, 160), 18, fill="#005c4b")
    d.text((40, 85), "Pay the registration fee of Rs 1500", font=ImageFont.load_default(size=36), fill="#e9edef")
    buf = io.BytesIO()
    img.resize((360, 150)).save(buf, "JPEG", quality=35)
    return buf.getvalue()


def test_prepare_turns_dark_mode_into_dark_text_on_white_and_enlarges():
    from PIL import ImageStat

    prepared = ex._prepare(Image.open(io.BytesIO(_dark_forwarded_chat())))
    assert max(prepared.size) >= 1400  # small forwarded screenshots are enlarged
    assert ImageStat.Stat(prepared).median[0] > 200  # mostly white page, dark strokes


def test_prepare_flattens_a_shadow():
    from PIL import ImageStat

    page = Image.linear_gradient("L").resize((1800, 1200)).point(lambda v: 90 + v // 2)  # light falling off
    flat = ex._prepare(page)
    left, right = flat.crop((0, 0, 300, 1200)), flat.crop((1500, 0, 1800, 1200))
    assert abs(ImageStat.Stat(left).mean[0] - ImageStat.Stat(right).mean[0]) < 25


def test_tesseract_is_found_from_the_environment_or_its_windows_folder(monkeypatch, tmp_path):
    ex.tesseract_cmd.cache_clear()
    monkeypatch.setenv("TESSERACT_CMD", "/opt/tesseract")
    assert ex.tesseract_cmd() == "/opt/tesseract"
    ex.tesseract_cmd.cache_clear()
    monkeypatch.delenv("TESSERACT_CMD")
    monkeypatch.setattr(ex.shutil, "which", lambda name: None)
    monkeypatch.setattr(ex.os, "name", "nt")
    exe = tmp_path / "Tesseract-OCR" / "tesseract.exe"
    exe.parent.mkdir()
    exe.write_bytes(b"")
    monkeypatch.setenv("ProgramFiles", str(tmp_path))
    assert ex.tesseract_cmd() == str(exe)
    ex.tesseract_cmd.cache_clear()


def test_a_missing_ocr_engine_is_named_plainly(monkeypatch):
    def missing(img, seconds):
        raise ex.OcrUnavailable(ex.OCR_MISSING)

    monkeypatch.setattr(ex, "_ocr", missing)
    with pytest.raises(ex.NothingFound, match="OCR engine \\(Tesseract\\) isn't installed"):
        ex.extract(_dark_forwarded_chat(), "chat.jpg")


@pytest.mark.skipif(ex.tesseract_cmd() is None, reason="Tesseract is not installed here (CI checks it in Docker)")
def test_real_ocr_reads_a_forwarded_dark_mode_chat():
    out = ex.extract(_dark_forwarded_chat(), "forwarded.jpg")
    assert out.ocr and "registration fee" in out.text.lower()
