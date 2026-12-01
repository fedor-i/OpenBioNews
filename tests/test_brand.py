"""The mark's geometry holds together at any size, and its SVG is well formed."""
import math
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import brand  # noqa: E402

SIZES = [brand.Geometry(), brand.Geometry(R=480, cx=500, cy=500), brand.Geometry(R=8, cx=8, cy=8)]


@pytest.mark.parametrize("g", SIZES)
def test_head_reaches_the_stem_and_clears_the_bowl(g):
    x, y, r = g.head
    assert x - r == pytest.approx(g.bowl_left)          # the curve's leftmost point meets the stem
    (_, _), (_, bottom) = brand.head_ends(g)            # tilted clockwise: the lower end is the lowest point
    gap = g.bowl_top - bottom
    assert g.u / 2 <= gap < 0.65 * g.u


@pytest.mark.parametrize("g", SIZES)
def test_head_is_on_its_grid_line_touches_the_disc_and_is_tilted_clockwise(g):
    hx, hy, hr = g.head
    assert hx == pytest.approx(g.cx + 2 * g.u)
    assert math.hypot(hx - g.cx, hy - g.cy) + hr == pytest.approx(g.R)    # touches the disc's outer edge
    assert abs(g.bowl_centre[0] - g.head[0]) < 0.05 * g.u   # the bowl, rolled into place, stays under the head
    (x1, y1), (x2, y2) = brand.head_ends(g)
    assert x1 > g.head[0] > x2 and y1 < y2               # top end leans right: clockwise
    assert math.degrees(math.atan2(x1 - x2, y2 - y1)) == pytest.approx(g.tilt)


@pytest.mark.parametrize("g", SIZES)
def test_bowl_touches_the_disc_the_stem_line_and_the_head(g):
    bx, by = g.bowl_centre
    r = g.bowl_r
    hx, hy, hr = g.head
    assert math.hypot(bx - g.cx, by - g.cy) + r == pytest.approx(g.R)      # the disc's outer edge
    assert bx - r == pytest.approx(g.hole_edge)                            # the stem's left line
    assert math.hypot(bx - hx, by - hy) == pytest.approx(r + hr)           # the head's circle
    assert 4.4 * g.u < r < 4.5 * g.u
    assert bx - r < g.bowl_left and by - r < g.bowl_top      # still cut by the stem's edge and the head's line


@pytest.mark.parametrize("g", SIZES)
def test_stem_is_one_and_a_half_units_wide(g):
    assert g.bowl_left - g.hole_edge == pytest.approx(1.5 * g.u)


def test_svg_is_well_formed_and_scales_with_one_number():
    for svg in (brand.mark_svg(), brand.mark_svg(64, uid="x"), brand.construction_svg()):
        ET.fromstring(svg)
    small = brand.mark_svg(32, uid="s")
    assert 'width="32"' in small and 'clip-path="url(#s-in)"' in small


def test_writes_every_file(tmp_path):
    assert brand.main(["--out", str(tmp_path)]) == 0
    names = {p.name for p in tmp_path.iterdir()}
    assert names == set(brand.FILES) | {"construction.svg", "index.html"}
