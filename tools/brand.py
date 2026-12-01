"""The OpenBioNews mark, built from geometry.

The mark is a disc holding a lowercase "b". Every shape is placed on a grid whose
unit is one eighth of the disc's radius, so the whole mark follows from two numbers:
the radius ``R`` and the unit ``u = R / 8``. With the centre at (cx, cy) and y
pointing down:

  ring    the disc, radius R; its inner edge is the circle of radius 7u
  hole    the inner circle left of x = cx - 2.5u (the crescent at the left)
  stem    the band of disc between that crescent and the bowl, 1.5 units wide
  head    a half-disc of radius 3u, curved side left like a "C", centred on the
          line x = cx + 2u and raised until its circle touches the disc's outer edge
          (centre about cy - 4.58u), then tilted 6 degrees clockwise about that centre
  bowl    the one circle that touches three things: the disc's outer edge (from
          inside), the stem's left line (x = cx - 2.5u) and the head's circle (from
          outside). Solving gives a radius of about 4.48u, centred near
          (cx + 1.98u, cy + 2.90u). Drawn inside the ring, it is cut only by
          construction lines: the stem's right edge (x = cx - u), the line u/2 below
          the head (y = cy - u) and the ring

So both circles of the "b" touch the disc's outer edge, and they touch each other.
The head's curve reaches the stem exactly (cx + 2u - 3u = cx - u), and the tilt
leaves a gap of about 0.6u above the bowl. The ring trims the top of the head and
the bowl's lower right.
No shape in the mark is drawn by hand: every edge is a circle or a grid line.

``mark_svg()`` draws it in any size and colours; ``construction_svg()`` draws the
grid and the circles it is built from, for checking or for a brand sheet.

Usage:
  python tools/brand.py --out docs/brand          # writes the SVG files listed in FILES
  python tools/brand.py --out docs/brand --png    # also avatar PNGs (needs Playwright)
"""

from __future__ import annotations

import argparse
import math
import sys
from dataclasses import dataclass
from pathlib import Path

AUBERGINE, INK, VERMILION, LILAC = "#65466F", "#29242D", "#C45335", "#D7D0DC"
PAPER, IVORY = "#EEEBE6", "#F4F1E8"


@dataclass(frozen=True)
class Geometry:
    """The mark's construction for a disc of radius ``R`` centred at (cx, cy)."""
    R: float = 48.0
    cx: float = 50.0
    cy: float = 50.0

    @property
    def u(self) -> float:
        return self.R / 8

    @property
    def inner(self) -> float:                      # inner edge of the ring
        return 7 * self.u

    @property
    def stem(self) -> float:                       # stem width
        return 1.5 * self.u

    @property
    def hole_edge(self) -> float:                  # right edge of the crescent
        return self.bowl_left - self.stem

    @property
    def bowl_left(self) -> float:
        return self.cx - self.u

    @property
    def bowl_top(self) -> float:
        return self.cy - self.u

    @property
    def bowl(self) -> tuple[float, float, float]:
        """(x, y, r) of the circle tangent to the disc's outer edge (inside), the line
        x = hole_edge, and the head's circle (outside); found by bisection on r."""
        hx, hy, hr = self.head
        def centre(r):
            x = self.hole_edge + r                  # tangent to the stem's left line
            # tangent to the disc (|c| = R - r) and to the head (|c - h| = r + hr): subtracting
            # the two squared equations leaves a line in (x, y)
            dx, dy = x - self.cx, None
            hxr, hyr = hx - self.cx, hy - self.cy
            k = (r + hr) ** 2 - (self.R - r) ** 2 - hxr ** 2 - hyr ** 2 + 2 * dx * hxr
            dy = -k / (2 * hyr)
            return x, self.cy + dy
        def miss(r):
            x, y = centre(r)
            return math.hypot(x - self.cx, y - self.cy) + r - self.R
        lo, hi = 3 * self.u, 6 * self.u
        for _ in range(80):
            mid = (lo + hi) / 2
            lo, hi = (lo, mid) if miss(lo) * miss(mid) <= 0 else (mid, hi)
        r = (lo + hi) / 2
        return (*centre(r), r)

    @property
    def bowl_centre(self) -> tuple[float, float]:
        return self.bowl[:2]

    @property
    def bowl_r(self) -> float:
        return self.bowl[2]

    @property
    def head(self) -> tuple[float, float, float]:  # (centre x, centre y, radius) before the tilt
        r, x = 3 * self.u, 2 * self.u             # on its grid line, curve reaching the stem
        return self.cx + x, self.cy - math.sqrt((self.R - r) ** 2 - x ** 2), r   # touching the disc

    tilt: float = 6.0                              # head tilt in degrees, clockwise


def _n(v: float) -> str:
    """A coordinate as short SVG text."""
    return f"{v:.3f}".rstrip("0").rstrip(".")


def crescent_path(g: Geometry) -> str:
    """The inner circle left of the hole edge: a circular segment, closed by a chord."""
    dx = g.hole_edge - g.cx
    h = math.sqrt(g.inner ** 2 - dx ** 2)
    x, y1, y2 = g.hole_edge, g.cy - h, g.cy + h
    return f"M{_n(x)} {_n(y1)} A{_n(g.inner)} {_n(g.inner)} 0 0 0 {_n(x)} {_n(y2)} Z"


def bowl_svg(g: Geometry, fill: str, uid: str) -> str:
    """The bowl: its circle, cut to the right of the stem's edge and below the head's
    line (the ring's cut comes from the group it is drawn in)."""
    bx, by = g.bowl_centre
    return (f'<clipPath id="{uid}-bowl"><rect x="{_n(g.bowl_left)}" y="{_n(g.bowl_top)}" '
            f'width="{_n(g.cx + g.R - g.bowl_left)}" height="{_n(g.cy + g.R - g.bowl_top)}"/></clipPath>'
            f'<circle cx="{_n(bx)}" cy="{_n(by)}" r="{_n(g.bowl_r)}" fill="{fill}" clip-path="url(#{uid}-bowl)"/>')


def head_ends(g: Geometry) -> tuple[tuple[float, float], tuple[float, float]]:
    """The ends of the head's flat edge after the tilt (top, bottom); y points down,
    so a positive angle turns the head clockwise on screen."""
    x, y, r = g.head
    a = math.radians(g.tilt)
    return (x + r * math.sin(a), y - r * math.cos(a)), (x - r * math.sin(a), y + r * math.cos(a))


def head_path(g: Geometry) -> str:
    """A half-disc with its curve on the left, like a C, tilted by ``g.tilt``."""
    (x1, y1), (x2, y2) = head_ends(g)
    r = g.head[2]
    return f"M{_n(x1)} {_n(y1)} A{_n(r)} {_n(r)} 0 0 0 {_n(x2)} {_n(y2)} Z"


def mark_svg(size: int | None = None, body: str = AUBERGINE, hole: str = PAPER,
             bowl: str = VERMILION, uid: str = "obn", g: Geometry = Geometry()) -> str:
    """The mark as an SVG element. ``hole`` is the colour of the cut-outs (the page
    behind the mark); ``uid`` keeps clip-path ids unique when several marks share a page."""
    dims = f' width="{size}" height="{size}"' if size else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"{dims} role="img" '
            f'aria-label="OpenBioNews"><defs><clipPath id="{uid}-in">'
            f'<circle cx="{_n(g.cx)}" cy="{_n(g.cy)}" r="{_n(g.inner)}"/></clipPath></defs>'
            f'<circle cx="{_n(g.cx)}" cy="{_n(g.cy)}" r="{_n(g.R)}" fill="{body}"/>'
            f'<g clip-path="url(#{uid}-in)"><path d="{crescent_path(g)}" fill="{hole}"/>'
            f'<path d="{head_path(g)}" fill="{hole}"/>'
            f'{bowl_svg(g, bowl, uid)}</g></svg>')


def construction_svg(size: int = 800, g: Geometry = Geometry()) -> str:
    """The mark over its construction: the u-grid, the circles, the shared centre line,
    the stem's edges, the line under the head and the head's tilted axis."""
    u, line = g.u, 'stroke="#C45335" stroke-width=".25" fill="none"'
    grid = "".join(f'<line x1="{_n(g.cx + i * u)}" y1="0" x2="{_n(g.cx + i * u)}" y2="100"/>'
                   f'<line x1="0" y1="{_n(g.cy + i * u)}" x2="100" y2="{_n(g.cy + i * u)}"/>'
                   for i in range(-8, 9))
    bx, by = g.bowl_centre
    hx, hy, hr = g.head
    circles = (f'<circle cx="{_n(g.cx)}" cy="{_n(g.cy)}" r="{_n(g.inner)}" {line}/>'
               f'<circle cx="{_n(bx)}" cy="{_n(by)}" r="{_n(g.bowl_r)}" {line}/>'
               f'<circle cx="{_n(hx)}" cy="{_n(hy)}" r="{_n(hr)}" {line}/>'
               f'<line x1="{_n(bx)}" y1="0" x2="{_n(bx)}" y2="100" {line} stroke-dasharray="1 1"/>'
               f'<line x1="{_n(g.hole_edge)}" y1="0" x2="{_n(g.hole_edge)}" y2="100" {line} stroke-dasharray="1 1"/>'
               f'<line x1="{_n(g.bowl_left)}" y1="0" x2="{_n(g.bowl_left)}" y2="100" {line} stroke-dasharray="1 1"/>'
               f'<line x1="0" y1="{_n(g.bowl_top)}" x2="100" y2="{_n(g.bowl_top)}" {line} stroke-dasharray="1 1"/>'
               + '<line x1="{}" y1="{}" x2="{}" y2="{}" {} />'.format(*map(_n, (head_ends(g)[0] + head_ends(g)[1])), line)
               + "".join(f'<circle cx="{_n(x)}" cy="{_n(y)}" r=".7" fill="#C45335"/>'
                         for x, y in ((g.cx, g.cy), (bx, by), (hx, hy))))
    inner = mark_svg(g=g, uid="cons").split(">", 1)[1].rsplit("</svg>", 1)[0]
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" width="{size}" height="{size}">'
            f'<rect width="100" height="100" fill="{PAPER}"/>'
            f'<g stroke="{LILAC}" stroke-width=".2">{grid}</g><g opacity=".9">{inner}</g>{circles}</svg>')


def sheet_html() -> str:
    """docs/brand/index.html: the brand on one page — mark, construction, colours and
    their jobs, type, and the rules the weekly visuals follow."""
    sw = [("Aubergine", AUBERGINE, "Brand ground: panels, the mark, links", IVORY),
          ("Ink", INK, "Text and rules", IVORY),
          ("Vermilion", VERMILION, "Graphics only: the margin rule, bars, tags, the bowl", IVORY),
          ("Vermilion text", "#A83F29", "Highlighted numbers on paper (5.2:1)", IVORY),
          ("Paper", PAPER, "Page ground, with a faint squared grid", INK),
          ("Ivory", IVORY, "Text on aubergine", INK),
          ("Lilac", "#ECE7EF", "Secondary text on aubergine (6.5:1)", INK),
          ("Muted", "#463E4B", "Secondary text on paper (8.6:1)", IVORY)]
    chips = "".join(f'<div class="sw"><i style="background:{c};color:{t}">{c}</i><b>{n}</b><span>{d}</span></div>'
                    for n, c, d, t in sw)
    g = Geometry()
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>OpenBioNews brand</title>
<link rel="icon" href="favicon.svg" type="image/svg+xml">
<link href="https://fonts.googleapis.com/css2?family=Jost:wght@500;600;700&family=IBM+Plex+Sans:wght@400;500;600&family=IBM+Plex+Mono:wght@500&display=swap" rel="stylesheet">
<style>
:root{{color-scheme:light}}*{{box-sizing:border-box}}
body{{margin:0;background:{PAPER};color:{INK};font:16px/1.55 "IBM Plex Sans",sans-serif;
background-image:linear-gradient(rgba(101,70,111,.05) 1px,transparent 1px),linear-gradient(90deg,rgba(101,70,111,.05) 1px,transparent 1px);background-size:24px 24px}}
main{{max-width:960px;margin:0 auto;padding:32px 16px 64px}}
h1,h2{{font-family:Jost,sans-serif;letter-spacing:-.015em}} h1{{font-size:2.4rem;margin:.4rem 0 .2rem}}
h2{{font-size:1.4rem;margin:2.4rem 0 .6rem;padding-top:.6rem;border-top:2px solid {INK}}}
.sub{{color:#463E4B}} code,.m{{font-family:"IBM Plex Mono",monospace;font-size:.88em}}
.hero{{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:16px;margin-top:16px}}
.hero div{{display:grid;place-items:center;padding:28px;aspect-ratio:1}}
.hero svg{{width:100%;max-width:280px;height:auto}}
.sws{{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:14px}}
.sw i{{display:block;height:72px;padding:8px 10px;font:500 13px "IBM Plex Mono",monospace;font-style:normal}}
.sw b{{display:block;margin-top:6px;font-family:Jost}} .sw span{{font-size:.88rem;color:#463E4B}}
ul{{padding-left:1.2rem}} li{{margin:.3rem 0}}
.type p{{margin:.3rem 0}} .j{{font:600 2rem Jost}} .p{{font-size:1.1rem}} .mo{{font:500 1rem "IBM Plex Mono",monospace}}
a{{color:{AUBERGINE}}}
</style></head><body><main>
<a href="../">← OpenBioNews</a>
<h1>Brand</h1><p class="sub">One mark, two grounds, one accent. Everything on this page is generated by
<code>tools/brand.py</code>; change a number there and the mark, this page and the weekly visuals follow.</p>
<div class="hero"><div style="background:{AUBERGINE}">{mark_svg(None, IVORY, AUBERGINE, VERMILION, uid="h1")}</div>
<div style="background:{PAPER};outline:1px solid #D3CBD8">{mark_svg(None, AUBERGINE, PAPER, VERMILION, uid="h2")}</div>
<div style="padding:0">{construction_svg(400).replace('width="400" height="400"', 'width="100%" height="100%"')}</div></div>

<h2>The mark</h2>
<p>A disc holding a lowercase <i>b</i>, built on a grid whose unit is <span class="m">u = R/8</span>:</p>
<ul><li>The stem is 1.5u wide; the crescent to its left is the ring's inner circle.</li>
<li>The head is a 3u half-circle on the line <span class="m">x = 2u</span>, touching the disc's outer edge, tilted {g.tilt:g}° clockwise.</li>
<li>The bowl is the one circle that touches the disc's outer edge, the stem's left line and the head (radius about {g.bowl_r / g.u:.2f}u).</li>
<li>Every edge is a circle or a grid line; nothing is drawn by eye. Tests check each contact at any size.</li></ul>
<p>Files: <a href="mark.svg">mark.svg</a> · <a href="mark-dark.svg">mark-dark.svg</a> · <a href="favicon.svg">favicon.svg</a> ·
<a href="avatar.png">avatar.png</a> · <a href="avatar-dark.png">avatar-dark.png</a> · <a href="linkedin-logo.png">linkedin-logo.png</a> ·
<a href="linkedin-logo-light.png">linkedin-logo-light.png</a> · <a href="construction.svg">construction.svg</a></p>
<p>Leave clear space of at least 1u around it. Don't recolour the bowl, outline the mark, add shadows, or stretch it.
Below about 20px, use the mark without the wordmark.</p>

<h2>Colour</h2><div class="sws">{chips}</div>
<p>Vermilion is the only accent. As a graphic it marks one thing per view: the margin rule, the current step,
significant records. As text it is always the darker <span class="m">#A83F29</span>. Dark mode uses the same roles
with lightened values; every text pair is 5.7:1 or better.</p>

<h2>Type</h2><div class="type">
<p class="j">Jost — headings, numerals, the wordmark</p>
<p class="p">IBM Plex Sans — body text, labels and record details.</p>
<p class="mo">IBM Plex Mono — dates, sizes, IDs, n = 10,000</p></div>

<h2>Rules for the weekly visuals</h2>
<ul><li>Big numerals are the signature: the week's total on the opening slide, each section's count on its own.</li>
<li>Thin rules and a squared grid, not cards: square corners, no shadows, no gradients, no emoji, no icons.</li>
<li>Say what a list is: "All 4" or "Top 5 of 25", then how it is sorted.</li>
<li>Vermilion marks significant records only, with a legend saying why
(5,000+ participants, stopped for efficacy or safety, $1B+ public float).</li>
<li>Never show a missing source as zero: write "unavailable" or "not tracked yet".</li>
<li>Every figure comes from the week's data file, so the visuals always match the newsletter.</li></ul>
</main></body></html>
"""


# Files written by ``--out``: name -> (body, hole, bowl). "hole" is the background colour.
FILES = {"mark.svg": (AUBERGINE, PAPER, VERMILION),           # on light pages
         "mark-dark.svg": (IVORY, AUBERGINE, VERMILION),      # on aubergine
         "favicon.svg": (AUBERGINE, PAPER, VERMILION)}


# Square PNGs for profile pictures and the newsletter logo.
# name -> (size, background, mark colours, mark size as a share of the square)
AVATARS = {"avatar.png": (800, PAPER, (AUBERGINE, PAPER, VERMILION), .78),
           "avatar-dark.png": (800, AUBERGINE, (IVORY, AUBERGINE, VERMILION), .78),
           # LinkedIn (newsletter and page logos): square images that LinkedIn also crops
           # to a circle in the feed, so the mark fills most of that circle.
           "linkedin-logo.png": (400, AUBERGINE, (IVORY, AUBERGINE, VERMILION), .9),
           "linkedin-logo-light.png": (400, PAPER, (AUBERGINE, PAPER, VERMILION), .9)}


def write_pngs(out: Path) -> list[Path]:
    """The avatars, drawn by Chromium (Playwright; set OBN_CHROMIUM to use a given binary)."""
    import os
    from playwright.sync_api import sync_playwright
    paths = []
    with sync_playwright() as p:
        exe = os.environ.get("OBN_CHROMIUM")
        browser = p.chromium.launch(**({"executable_path": exe} if exe else {}))
        for name, (size, bg, (body, hole, bowl), share) in AVATARS.items():
            page = browser.new_page(viewport={"width": size, "height": size})
            page.set_content(f'<body style="margin:0;background:{bg};display:grid;place-items:center;'
                             f'height:{size}px">{mark_svg(int(size * share), body, hole, bowl, uid="a")}</body>')
            page.screenshot(path=str(out / name))
            page.close()
            paths.append(out / name)
        browser.close()
    return paths


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", default="docs/brand")
    ap.add_argument("--png", action="store_true", help="also write the avatar PNGs")
    args = ap.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for name, (body, hole, bowl) in FILES.items():
        (out / name).write_text(mark_svg(body=body, hole=hole, bowl=bowl, uid=name.split(".")[0]) + "\n",
                                encoding="utf-8")
    (out / "construction.svg").write_text(construction_svg() + "\n", encoding="utf-8")
    (out / "index.html").write_text(sheet_html(), encoding="utf-8")
    n = len(FILES) + 2 + (len(write_pngs(out)) if args.png else 0)
    print(f"wrote {n} files to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
