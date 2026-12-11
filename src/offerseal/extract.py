"""Text and signed codes out of uploads, in memory only: PDFs (text or scanned), images, email files.

Nothing here writes to disk or logs content: OCR pipes the image to Tesseract and reads the text back.
Every reader has a limit: upload size (in the web app),
pages, pixels, images per file, and OCR time, so one file cannot stall or exhaust the server.
"""

from __future__ import annotations

import functools
import html
import io
import os
import re
import shutil
import subprocess
import time
import warnings
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import parseaddr
from html.parser import HTMLParser

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from offerseal.proof.jws import find_code
from offerseal.report import Contact, Document, EmailInfo, PdfInfo

MAX_PAGES = 30
MAX_CHARS = 100_000
MAX_PIXELS = 40_000_000  # a 40-megapixel photo; anything larger is refused before it is decoded
MAX_DECODED = 16_000_000  # pixels actually decoded: big JPEGs are decoded at a reduced size, others are refused
MAX_PAGE_STREAM = 1_000_000  # bytes of drawing instructions on one PDF page; more is a trap, not a letter
MAX_EMAIL_PARTS = 200  # MIME boundaries in one email, counted before it is parsed
OCR_SIDE = 3000
OCR_TARGET = 1800  # longer images are scaled down before OCR: enough for text, kinder to memory
MAX_IMAGES = 6  # page images or attachments read from one file
OCR_SECONDS = 15  # per image
BUDGET_SECONDS = 40  # for one whole file
MAX_PARTS = 20  # email parts looked at

IMAGE_MAGIC = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF87a", b"GIF89a", b"BM", b"II*\x00", b"MM\x00*")
_HEADER_LINE = re.compile(r"^([A-Za-z][A-Za-z0-9-]{1,40}):", re.MULTILINE)
_TRACE_HEADERS = ("received", "return-path", "authentication-results", "dkim-signature", "message-id", "arc-seal")


class ExtractError(ValueError):
    pass


class NothingFound(ExtractError):
    """The file was read, but it held no text and no signed code."""


OCR_MISSING = "OCR (Tesseract) is not installed on this server"


class OcrUnavailable(RuntimeError):
    pass


@dataclass
class Extracted:
    text: str = ""
    kind: str = "paste"  # pdf, scan, image, email
    codes: list[str] = field(default_factory=list)
    ocr: bool = False
    pdf: PdfInfo | None = None
    email: EmailInfo | None = None
    notes: list[str] = field(default_factory=list)
    file: bytes | None = None  # the PDF itself, to compare with a sealed letter; in memory only
    links: list[str] = field(default_factory=list)  # whole verify links read from QR codes

    @property
    def code(self) -> str | None:
        return self.codes[0] if self.codes else None


class _Deadline:
    def __init__(self, seconds: float):
        self.end = time.monotonic() + seconds

    def left(self) -> float:
        return self.end - time.monotonic()


# ---- what kind of file is it --------------------------------------------------------------------


def is_image(data: bytes) -> bool:
    return data.startswith(IMAGE_MAGIC) or (data[:4] == b"RIFF" and data[8:12] == b"WEBP")


def looks_like_email(text: str) -> bool:
    """Raw email source or pasted full headers: a block of `Name: value` lines with mail-server traces."""
    head = text.lstrip()[:20_000].split("\n\n", 1)[0].split("\r\n\r\n", 1)[0]
    if not _HEADER_LINE.match(head):
        return False
    names = {m.group(1).lower() for m in _HEADER_LINE.finditer(head)}
    return "from" in names and any(n in names for n in _TRACE_HEADERS)


def sniff(data: bytes, filename: str = "") -> str:
    name = filename.lower()
    if data.startswith(b"%PDF-"):
        return "pdf"
    if is_image(data):
        return "image"
    if name.endswith(".eml") or looks_like_email(data[:20_000].decode("utf-8", "replace")):
        return "email"
    if name.endswith(".docx"):  # a damaged one then says "could not be opened", not "not supported"
        return "docx"
    if name.endswith(".txt") and b"\x00" not in data[:4096]:
        return "text"
    return "unknown"


def read_text(data: bytes) -> Extracted:
    text = data.decode("utf-8-sig", "replace")
    return Extracted(text=text, kind="text", codes=[c for c in [find_code(text)] if c])


MAX_DOCX_XML = 8_000_000  # bytes of word/document.xml read at most, whatever the zip claims
_DOCX_TOKEN = re.compile(r"<w:t(?:\s[^<>]{0,300})?>([^<]{0,100000})</w:t>|</w:p>|<w:tab/>|<w:br/>|<w:cr/>")


def read_docx(data: bytes) -> Extracted:
    """A Word file's words, read from word/document.xml with a pattern, not an XML parser."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if len(z.infolist()) > 1000:
                raise ExtractError("That Word file has too many parts to read.")
            with z.open("word/document.xml") as f:
                xml = f.read(MAX_DOCX_XML + 1)
    except (zipfile.BadZipFile, KeyError, OSError, RuntimeError, NotImplementedError) as exc:
        raise ExtractError("That Word file could not be opened. Save it as a PDF, or paste its text.") from exc
    if len(xml) > MAX_DOCX_XML:
        raise ExtractError("That Word file is too large to read. Paste its text instead.")
    parts = []
    for m in _DOCX_TOKEN.finditer(xml.decode("utf-8", "replace")):
        tag = m.group(0)
        if m.group(1) is not None:
            parts.append(html.unescape(m.group(1)))
        else:
            parts.append("\t" if tag == "<w:tab/>" else "\n")
    text = "".join(parts)
    return Extracted(text=text, kind="docx", codes=[c for c in [find_code(text)] if c])


def extract(data: bytes, filename: str = "") -> Extracted:
    """Read any supported upload. Raises ExtractError with a message meant for the person uploading."""
    kind = sniff(data, filename)
    deadline = _Deadline(BUDGET_SECONDS)
    if kind == "pdf":
        out = read_pdf(data, deadline)
    elif kind == "image":
        out = read_image(data, deadline)
    elif kind == "email":
        out = read_email(data, deadline)
    elif kind == "docx":
        out = read_docx(data)
    elif kind == "text":
        out = read_text(data)
    else:
        raise ExtractError(
            "That file type isn't supported. Upload a PDF, a screenshot or photo, a Word file (.docx), a text "
            "file or an email (.eml), or paste the offer's text."
        )
    out.text = out.text.strip()[:MAX_CHARS]
    if not out.text and not out.codes:
        raise NothingFound(_nothing_found(out))
    return out


def _nothing_found(out: Extracted) -> str:
    if any(OCR_MISSING in n for n in out.notes):
        return (
            "This copy of OfferSeal can't read text from images, because its OCR engine (Tesseract) isn't installed. "
            "Paste the offer's text instead."
        )
    if any("OCR" in n or "reading the image" in n for n in out.notes):
        return "Reading this image took too long. Try a smaller screenshot of just the offer, or paste the text."
    if out.kind in ("image", "scan"):
        return "No text or OfferSeal QR code could be read from this file. Try a clearer screenshot, or paste the text."
    return "No text could be found in this file. Paste the offer's text instead."


# ---- images -------------------------------------------------------------------------------------


def _open_image(data: bytes):
    from PIL import Image, UnidentifiedImageError

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            img = Image.open(io.BytesIO(data))
            if img.width * img.height > MAX_PIXELS:
                raise ExtractError("The image is too large. Take a screenshot of the offer instead.")
            if img.width * img.height > MAX_DECODED and img.format == "JPEG":
                img.draft("RGB", (4000, 4000))  # decode a big phone photo at half or quarter size: less memory
            if img.width * img.height > MAX_DECODED:
                raise ExtractError("The image is too large. Take a screenshot of the offer instead.")
            img.load()
    except ExtractError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError,
            Image.DecompressionBombWarning) as exc:  # fmt: skip
        raise ExtractError("The image could not be read.") from exc
    return img


def _qr_codes(img, out: Extracted | None = None) -> list[str]:
    """Signed codes in any QR code on the image (verify links or bare codes). Whole verify links go to
    `out.links`, so a sealed PDF's stamp can be checked."""
    import zxingcpp

    found = []
    try:
        # zxing-cpp's stubs ask for BarcodeFormats; one BarcodeFormat is accepted too.
        results = zxingcpp.read_barcodes(img, formats=zxingcpp.BarcodeFormat.QRCode)  # type: ignore[arg-type]
    except (ValueError, RuntimeError):
        return []
    for r in results:
        code = find_code(r.text or "")
        if code and code not in found:
            found.append(code)
        if code and out is not None and "/v#" in r.text and len(r.text) <= 4400 and r.text not in out.links:
            out.links.append(r.text)
    return found


@functools.lru_cache(maxsize=1)
def tesseract_cmd() -> str | None:
    """Tesseract from TESSERACT_CMD, the PATH, or its usual Windows folders (the installer doesn't add it to PATH)."""
    if os.environ.get("TESSERACT_CMD"):
        return os.environ["TESSERACT_CMD"]
    if found := shutil.which("tesseract"):
        return found
    if os.name == "nt":
        for base, sub in (
            ("ProgramFiles", "Tesseract-OCR"),
            ("LOCALAPPDATA", os.path.join("Programs", "Tesseract-OCR")),
        ):
            folder = os.environ.get(base)
            path = os.path.join(folder or "", sub, "tesseract.exe")
            if folder and os.path.isfile(path):
                return path
    return None


_WORD = re.compile(r"[A-Za-z]{3,}")
_TOKEN = re.compile(r"[^\W\d_]{2,}")
_VOWEL = re.compile(r"[aeiouy]", re.IGNORECASE)


def garbled(text: str) -> bool:
    """OCR output that is mostly noise ("OOOO OO! 0000 GQOOO"): too few word-like tokens to check anything.
    A Latin token counts when it mixes vowels and consonants; a token in another script always counts."""
    tokens = _TOKEN.findall(text or "")
    good = [
        t
        for t in tokens
        if not t.isascii() or (_VOWEL.search(t) and not _VOWEL.fullmatch(t[0] * len(t)) and len(set(t.lower())) > 1)
    ]
    return len(good) < 6 or len(good) < 0.5 * max(1, len(tokens))


_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # Windows: no console window flashes up


@functools.cache
def _languages() -> frozenset[str]:
    cmd = tesseract_cmd()
    if cmd is None:  # no Tesseract: English only, as for a broken one
        return frozenset({"eng"})
    try:
        # A fixed argument list and no shell; the program path comes from settings, not from a user.
        done = subprocess.run([cmd, "--list-langs"], capture_output=True, timeout=10, creationflags=_NO_WINDOW)  # noqa: S603
        names = done.stdout.decode("utf-8", "replace").splitlines()[1:]
        return frozenset(n.strip() for n in names if n.strip()) or frozenset({"eng"})
    except (OSError, subprocess.SubprocessError, TypeError):  # an old or broken Tesseract: English only
        return frozenset({"eng"})


def _tesseract(cmd: str, png: bytes, lang: str, psm: int, seconds: float) -> str:
    """One Tesseract run. The image goes in through a pipe and the text comes out through one, so the image is
    never written to disk (pytesseract, used before, wrote it to a temporary file)."""
    try:
        done = subprocess.run(  # noqa: S603 - fixed arguments, no shell, the image only on stdin
            [cmd, "stdin", "stdout", "-l", lang, "--oem", "1", "--psm", str(psm)],
            input=png,
            capture_output=True,
            timeout=max(1.0, seconds),
            creationflags=_NO_WINDOW,
        )
    except FileNotFoundError as exc:
        raise OcrUnavailable(OCR_MISSING) from exc
    except (OSError, subprocess.SubprocessError) as exc:
        raise OcrUnavailable("reading the image took too long or failed") from exc
    if done.returncode != 0:
        raise OcrUnavailable("reading the image took too long or failed")
    return done.stdout.decode("utf-8", "replace")


def _ocr(img, seconds: float) -> str:
    """English OCR through Tesseract. A first pass reads the page as blocks of text; when that finds little
    (chat screenshots with scattered bubbles), a second pass reads it as sparse text and the better one wins.
    Raises OcrUnavailable if Tesseract is missing or too slow."""
    cmd = tesseract_cmd()
    if cmd is None:
        raise OcrUnavailable(OCR_MISSING)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    png = buf.getvalue()
    started = time.monotonic()
    text = _tesseract(cmd, png, "eng", 3, seconds)
    left = seconds - (time.monotonic() - started)
    if len(_WORD.findall(text)) < 12 and left > 3:
        sparse = _tesseract(cmd, png, "eng", 11, left)
        if len(_WORD.findall(sparse)) > len(_WORD.findall(text)):
            text = sparse
    left = seconds - (time.monotonic() - started)
    if garbled(text) and "hin" in _languages() and left > 3:
        # Mostly noise in English: perhaps Hindi. Only then is the slower Hindi model run.
        hindi = _tesseract(cmd, png, "hin+eng", 3, left)
        if not garbled(hindi):
            text = hindi
    return ocr_tidy(text)


# Tesseract's English model often reads the rupee sign as one of these. Only before an amount written the Indian
# way (2,400 or 1,49,999), where nothing else makes sense, is it put back.
_RUPEE_MISREAD = re.compile(r"(?<![\w₹])[H%=¥](?=\d{1,2}(?:,\d{2})*,\d{3}\b)")
_WRAPPED = re.compile(r"(?<=[^\s.!?:;])\n(?=[a-z])")


def ocr_tidy(text: str) -> str:
    """OCR text as it was written: the rupee sign restored before amounts, and lines that a wrap broke mid-sentence
    joined again, so a sentence reads as one."""
    return _WRAPPED.sub(" ", _RUPEE_MISREAD.sub("₹", text))


def _flatten(img):
    """Divides the image by a blurred copy of itself: shadows, uneven light and coloured chat bubbles become a
    flat white page while the strokes of the letters stay dark."""
    from PIL import ImageFilter, ImageMath

    background = img.filter(ImageFilter.GaussianBlur(max(img.size) // 40 + 5))
    return ImageMath.lambda_eval(lambda a: a["page"] * 255 / (a["light"] + 1), page=img, light=background).convert("L")


def _prepare(img):
    """For OCR: greyscale; dark-mode screenshots turned into dark text on light; enlarged to about 1800 px (forwarded
    screenshots are small and blurry) or reduced to 3000 px; uneven light flattened; contrast stretched.
    On synthetic forwarded dark-mode chats and shadowed photos: 0-60% of words read before, 100% after."""
    from PIL import Image, ImageOps, ImageStat

    img = ImageOps.exif_transpose(img).convert("L")
    if ImageStat.Stat(img).median[0] < 110:
        img = ImageOps.invert(img)
    side = max(img.size)
    if side < OCR_TARGET:
        factor = min(4.0, OCR_TARGET / side)
        img = img.resize((round(img.width * factor), round(img.height * factor)), Image.Resampling.LANCZOS)
    elif side > OCR_SIDE:
        img.thumbnail((OCR_SIDE, OCR_SIDE), Image.Resampling.LANCZOS)
    return ImageOps.autocontrast(_flatten(img), cutoff=1)


def _read_img(img, out: Extracted, deadline: _Deadline) -> str:
    for code in _qr_codes(img):
        if code not in out.codes:
            out.codes.append(code)
    if deadline.left() <= 1:
        _note(out, "Stopped reading early: the file took too long.")
        return ""
    try:
        text = _ocr(_prepare(img), min(OCR_SECONDS, deadline.left()))
    except OcrUnavailable as exc:
        _note(out, f"Could not read text from the image: {exc}.")
        return ""
    out.ocr = True
    return text


def _note(out: Extracted, note: str) -> None:
    if note not in out.notes:
        out.notes.append(note)


def read_image(data: bytes, deadline: _Deadline) -> Extracted:
    out = Extracted(kind="image")
    out.text = _read_img(_open_image(data), out, deadline)
    return out


# ---- PDFs ---------------------------------------------------------------------------------------


def _pdf_info(reader: PdfReader) -> PdfInfo | None:
    try:
        meta = reader.metadata
    except (PdfReadError, ValueError, KeyError, TypeError):
        return None
    if not meta:
        return None

    def when(attr: str) -> datetime | None:
        try:
            return getattr(meta, attr)
        except (ValueError, TypeError, KeyError):
            return None

    def plain(value) -> str | None:
        return str(value).strip()[:200] or None if value else None

    return PdfInfo(
        producer=plain(meta.producer),
        creator=plain(meta.creator),
        created=when("creation_date"),
        modified=when("modification_date"),
    )


def read_pdf(data: bytes, deadline: _Deadline) -> Extracted:
    out = Extracted(kind="pdf")
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise ExtractError("The PDF is password-protected.")
        pages = reader.pages[:MAX_PAGES]
        texts = []
        for page in pages:
            if deadline.left() <= 1:
                _note(out, "Reading stopped early: the PDF took too long.")
                break
            texts.append(page_text(page))
        out.pdf = _pdf_info(reader)
        out.file = data
        if len(reader.pages) > MAX_PAGES:
            _note(out, f"Only the first {MAX_PAGES} pages were read.")
        scanned = not "".join(texts).strip()
        images = 0
        scanned_texts = []
        for page in pages:
            if images >= MAX_IMAGES or deadline.left() <= 1:
                break
            for image in page.images:
                if images >= MAX_IMAGES:
                    break
                images += 1
                try:
                    img = _open_image(image.data)
                except ExtractError:
                    continue
                if scanned:
                    scanned_texts.append(_read_img(img, out, deadline))
                else:
                    out.codes.extend(c for c in _qr_codes(img, out) if c not in out.codes)
    except ExtractError:
        raise
    except (PdfReadError, ValueError, KeyError, TypeError, AttributeError, RecursionError, OSError) as exc:
        raise ExtractError("The PDF could not be read.") from exc
    if scanned:
        out.kind = "scan"
        out.text = "\n".join(t for t in scanned_texts if t.strip())
    else:
        out.text = "\n".join(texts)
    for code in [find_code(out.text)]:
        if code and code not in out.codes:
            out.codes.append(code)
    return out


def pdf_text(data: bytes) -> str:
    """Text from a PDF (kept for callers that only want the text)."""
    return extract(data, "upload.pdf").text


# ---- email --------------------------------------------------------------------------------------


class _HtmlText(HTMLParser):
    BLOCK = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "table", "section"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "head"):
            self.skip += 1
        elif tag in self.BLOCK:
            self.parts.append("\n")
        if tag == "a":
            href = dict(attrs).get("href") or ""
            if href.startswith(("http://", "https://")):
                self.parts.append(f" {href} ")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head") and self.skip:
            self.skip -= 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def page_text(page) -> str:
    """One PDF page's text, unless the page is a trap: megabytes of drawing instructions take minutes to read."""
    contents = page.get_contents()
    if contents is not None and len(contents.get_data()) > MAX_PAGE_STREAM:
        return ""
    return page.extract_text() or ""


def _without_comments(markup: str) -> str:
    """HTML with its <!-- comments --> cut out, in one pass (Python's parser is slow on many unclosed ones)."""
    out, pos = [], 0
    while True:
        start = markup.find("<!--", pos)
        if start == -1:
            out.append(markup[pos:])
            break
        out.append(markup[pos:start])
        end = markup.find("-->", start + 4)
        if end == -1:
            break
        pos = end + 3
    return "".join(out)


def html_text(markup: str) -> str:
    parser = _HtmlText()
    parser.feed(_without_comments(markup[: MAX_CHARS * 3]))
    parser.close()
    return re.sub(r"\n\s*\n+", "\n\n", "".join(parser.parts))


def _address(value) -> str | None:
    address = parseaddr(str(value or ""))[1].strip().lower()
    return address if "@" in address and len(address) <= 200 else None


def read_email(data: bytes, deadline: _Deadline) -> Extracted:
    out = Extracted(kind="email")
    if data.count(b"\n--") > MAX_EMAIL_PARTS:
        raise ExtractError("This email has too many parts to read. Paste the offer's text instead.")
    try:
        msg: EmailMessage = BytesParser(policy=policy.default).parsebytes(data)
        auth = msg.get_all("Authentication-Results") or []
        out.email = EmailInfo(
            sender=_address(msg.get("From")),
            reply_to=_address(msg.get("Reply-To")),
            return_path=_address(msg.get("Return-Path")),
            subject=str(msg.get("Subject") or "")[:300] or None,
            # The topmost header is the one the receiving server added; lower ones can be forged by a sender.
            auth_results=str(auth[0]).strip()[:2000] if auth else None,
        )
        body = msg.get_body(preferencelist=("plain", "html"))
        texts = []
        if body is not None:
            content = body.get_content()
            texts.append(html_text(content) if body.get_content_subtype() == "html" else content)
        parts = 0
        for part in msg.iter_attachments():
            parts += 1
            if parts > MAX_PARTS or deadline.left() <= 1:
                break
            payload = part.get_payload(decode=True)
            if not isinstance(payload, bytes) or not payload or part.get_content_maintype() == "multipart":
                continue
            kind = "pdf" if payload.startswith(b"%PDF-") else "image" if is_image(payload) else None
            if kind is None:
                continue
            try:
                inner = read_pdf(payload, deadline) if kind == "pdf" else read_image(payload, deadline)
            except ExtractError:
                _note(out, "An attachment could not be read.")
                continue
            texts.append(inner.text)
            out.codes.extend(c for c in inner.codes if c not in out.codes)
            out.ocr = out.ocr or inner.ocr
            out.pdf = out.pdf or inner.pdf
            out.file = out.file or inner.file
            out.links.extend(x for x in inner.links if x not in out.links)
            for note in inner.notes:
                _note(out, note)
    except (ValueError, TypeError, LookupError, AttributeError, IndexError, RecursionError) as exc:
        raise ExtractError("The email file could not be read.") from exc
    out.text = "\n\n".join(t.strip() for t in texts if t and t.strip())
    code = find_code(out.text)
    if code and code not in out.codes:
        out.codes.append(code)
    return out


def to_document(out: Extracted, company_domain: str | None = None) -> Document:
    """A Document for the engine. An email's sender and reply-to address count as the contacts that wrote."""
    contacts: list[Contact] = []
    if out.email:
        for address in (out.email.sender, out.email.reply_to):
            if address and all(c.value != address for c in contacts):
                contacts.append(Contact(kind="email", value=address, channel="email"))
    return Document(
        text=out.text,
        code=out.code,
        company_domain=company_domain,
        contacts=contacts,
        source=out.kind,
        ocr=out.ocr,
        pdf=out.pdf,
        email=out.email,
        notes=out.notes,
        file=out.file,
        links=out.links,
    )


def email_from_paste(text: str) -> Extracted | None:
    """Pasted raw email source (headers and all) is read like an .eml file."""
    if not looks_like_email(text):
        return None
    try:
        return read_email(text.encode("utf-8", "replace"), _Deadline(BUDGET_SECONDS))
    except ExtractError:
        return None
