"""Make the screenshot samples: existing synthetic seed samples drawn as phone-sized PNG images, so the
harness also measures the OCR path. Run: python -m eval.make_shots (only when the source samples change).
The images are synthetic, like their sources."""

from __future__ import annotations

import json
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SEED = Path(__file__).parent / "seed"
SOURCES = ["seed-scam-001", "seed-scam-002", "seed-scam-003", "seed-genuine-001", "seed-genuine-002"]


def draw(text: str) -> bytes:
    import io

    font = ImageFont.load_default(size=30)
    lines = [w for line in text.splitlines() for w in (textwrap.wrap(line, 46) or [""])]
    img = Image.new("L", (1080, 80 + 44 * len(lines)), 255)
    pen = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        pen.text((40, 40 + 44 * i), line, fill=20, font=font)
    out = io.BytesIO()
    img.save(out, "PNG", optimize=True)
    return out.getvalue()


def main() -> None:
    for n, source in enumerate(SOURCES, 1):
        meta = json.loads((SEED / source / "meta.json").read_text(encoding="utf-8"))
        text = (SEED / source / "sample.txt").read_text(encoding="utf-8")
        folder = SEED / f"seed-shot-{n:03d}"
        folder.mkdir(exist_ok=True)
        (folder / "sample.png").write_bytes(draw(text))
        meta.update({"id": folder.name, "form": "screenshot", "pattern": f"{meta['pattern']}, as a screenshot"})
        meta["source"] = f"drawn from {source} by eval/make_shots.py"
        (folder / "meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(folder.name)


if __name__ == "__main__":
    main()
