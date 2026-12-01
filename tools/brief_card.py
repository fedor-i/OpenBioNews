"""Share images for a weekly brief.

Renders two PNGs from docs/brief/data/<week-end>.json:

  docs/brief/cards/<week-end>.png       1200x630, the link-preview card (og:image)
  docs/brief/cards/<week-end>-post.png  1080x1350, a portrait image to attach to a
                                        LinkedIn post (it takes more of the feed)

Both carry the week's total, its six counts and a few named records, so a shared link
or post shows what happened instead of a generic logo. The numbers and names come
straight from the week's data file, the same one the brief page is built from; the
design lives in tools/brief_slides.py, shared with the video.

Needs Playwright (``pip install playwright && python -m playwright install chromium``);
without it the script says so and exits 0, and the brief pages fall back to the
site-wide preview image. Set OBN_CHROMIUM to use an existing Chromium binary.

Usage:
  python tools/brief_card.py                  # the newest week in docs/brief/data
  python tools/brief_card.py --end 2026-11-22
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import weekly_brief as wb  # noqa: E402

import brief_slides as bs  # noqa: E402

SIZES = bs.SIZES


def card_html(brief: dict, kind: str = "card") -> str:
    """The image as a self-contained page; ``kind`` is "card" or "post"."""
    return bs.card_html(brief, kind)


def render(brief: dict, out_dir: Path) -> list[Path]:
    """Write both PNGs; returns their paths, or [] when Playwright isn't installed."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("brief_card: Playwright isn't installed; skipping the share images.", file=sys.stderr)
        return []
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    with sync_playwright() as p:
        exe = os.environ.get("OBN_CHROMIUM")
        browser = p.chromium.launch(**({"executable_path": exe} if exe else {}))
        for kind, suffix in (("card", ""), ("post", "-post")):
            w, h = SIZES[kind]
            page = browser.new_page(viewport={"width": w, "height": h}, device_scale_factor=1)
            page.set_content(card_html(brief, kind), wait_until="networkidle")
            page.evaluate("document.fonts.ready")
            path = out_dir / f"{brief['end']}{suffix}.png"
            page.screenshot(path=str(path))
            page.close()
            paths.append(path)
        browser.close()
    return paths


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--end", help="the week's end date (YYYY-MM-DD); default: the newest week")
    ap.add_argument("--out", default=str(wb.OUT))
    args = ap.parse_args(argv)
    out = Path(args.out)
    files = sorted((out / "data").glob("*.json"))
    if args.end:
        files = [f for f in files if f.stem == args.end]
    if not files:
        print("brief_card: no brief data found", file=sys.stderr)
        return 1
    brief = json.loads(files[-1].read_text("utf-8"))
    for path in render(brief, out / "cards"):
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
