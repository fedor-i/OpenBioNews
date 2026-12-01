"""A short video and a swipeable PDF of the weekly brief, for LinkedIn.

LinkedIn autoplays a native video in the feed and shows an uploaded PDF as a swipeable
carousel. This draws the week's slides (tools/brief_slides.py: an opening slide with
the week's counts and highlights, then one slide per section with records) from the
brief's data file, the same one the newsletter is built from, and writes:

  <out>/reel.mp4    ~4.4 s per slide with short crossfades (H.264, silent)
  <out>/reel.pdf    one slide per page, for a LinkedIn "document" post
  <out>/frames/     the slides as PNGs

Needs Playwright with Chromium, and ffmpeg for the video (the PDF is made without it).
Set OBN_CHROMIUM to use an existing Chromium binary.

Usage:
  python tools/brief_reel.py --out reel/                    # the newest week
  python tools/brief_reel.py --end 2026-11-29 --out reel/
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import brief_slides as bs  # noqa: E402
import weekly_brief as wb  # noqa: E402

W, H = 1920, 1080


def load_brief(data_dir: Path, end: str | None = None) -> dict:
    files = sorted(data_dir.glob("*.json"))
    if end:
        files = [f for f in files if f.stem == end]
    if not files:
        raise SystemExit(f"brief_reel: no brief data in {data_dir}" + (f" for {end}" if end else ""))
    return json.loads(files[-1].read_text("utf-8"))


def render(brief: dict, out: Path) -> list[Path]:
    """Write the slides as PNGs and the PDF; returns the PNG paths in order."""
    from playwright.sync_api import sync_playwright
    frames_dir = out / "frames"
    if frames_dir.exists():
        shutil.rmtree(frames_dir)
    frames_dir.mkdir(parents=True)
    exe = os.environ.get("OBN_CHROMIUM")
    paths = []
    with sync_playwright() as p:
        browser = p.chromium.launch(**({"executable_path": exe} if exe else {}))
        page = browser.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
        for n, (_, doc) in enumerate(bs.slides(brief)):
            page.set_content(doc, wait_until="networkidle")
            page.evaluate("document.fonts.ready")
            path = frames_dir / f"f{n:02d}.png"
            page.screenshot(path=str(path))
            paths.append(path)
        pages = "".join(f'<div class="p"><img src="data:image/png;base64,'
                        f'{base64.b64encode(x.read_bytes()).decode()}"></div>' for x in paths)
        page.set_content(f"<style>@page{{size:{W}px {H}px;margin:0}}body{{margin:0}}"
                         f".p{{width:{W}px;height:{H}px;page-break-after:always}}"
                         f".p img{{width:100%;height:100%;display:block}}</style>{pages}")
        page.pdf(path=str(out / "reel.pdf"), width=f"{W}px", height=f"{H}px", print_background=True)
        browser.close()
    return paths


def encode(frames: list[Path], out: Path, hold: float = 4.375, fade: float = 0.5) -> Path | None:
    """Crossfade the frames into an H.264 MP4 that LinkedIn and phones play."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        print("brief_reel: ffmpeg not found; wrote the PDF and frames only.", file=sys.stderr)
        return None
    args = [ffmpeg, "-y", "-loglevel", "error"]
    for f in frames:
        args += ["-loop", "1", "-t", str(hold + fade), "-i", str(f)]
    chain, last = [], "[0:v]"
    for k in range(1, len(frames)):
        tag = f"[x{k}]"
        chain.append(f"{last}[{k}:v]xfade=transition=fade:duration={fade}:offset={k * hold:.2f}{tag}")
        last = tag
    graph = ";".join(chain) + (";" if chain else "") + f"{last}format=yuv420p,fps=30[v]"
    path = out / "reel.mp4"
    subprocess.run(args + ["-filter_complex", graph, "-map", "[v]", "-c:v", "libx264",
                           "-preset", "slow", "-crf", "20", "-movflags", "+faststart", str(path)],
                   check=True)
    return path


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--end", help="the week's end date (YYYY-MM-DD); default: the newest week")
    ap.add_argument("--data", default=str(wb.OUT / "data"), help="the brief data directory")
    ap.add_argument("--out", default="reel")
    args = ap.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    frames = render(load_brief(Path(args.data), args.end), out)
    video = encode(frames, out)
    print(f"{len(frames)} slides -> {out / 'reel.pdf'}" + (f", {video}" if video else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
