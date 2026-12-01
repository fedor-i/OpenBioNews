"""The mark's geometry holds together at any size, and its SVG is well formed."""
import math
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import brand  # noqa: E402

SIZES = [brand.Geometry(), brand.Geometry(R=480, cx=500, cy=500), brand.Geometry(R=8, cx=8, cy=8)]


def _inside(g, x, y):
    return math.hypot(x - g.cx, y - g.cy) <= g.inner + 1e-9


@pytest.mark.parametrize("g", SIZES)
def test_head_sits_inside_the_ring_and_clear_of_the_bowl(g):
    x, y, r = g.head
    assert _inside(g, x, y - r) and _inside(g, x, y + r) and _inside(g, x - r, y)
    gap = g.bowl_top - (y + r)
    assert gap == pytest.approx(g.u / 2)


@pytest.mark.parametrize("g", SIZES)
def test_head_and_bowl_share_one_vertical_line(g):
    assert g.head[0] == g.bowl_centre[0]


@pytest.mark.parametrize("g", SIZES)
def test_bowl_reaches_the_inner_circle_at_its_lowest_point(g):
    assert g.bowl_centre[1] + g.bowl_r == pytest.approx(g.cy + g.inner)


@pytest.mark.parametrize("g", SIZES)
def test_stem_is_one_unit_wide(g):
    assert g.bowl_left - g.hole_edge == pytest.approx(g.u)


def test_svg_is_well_formed_and_scales_with_one_number():
    for svg in (brand.mark_svg(), brand.mark_svg(64, uid="x"), brand.construction_svg()):
        ET.fromstring(svg)
    small = brand.mark_svg(32, uid="s")
    assert 'width="32"' in small and 'clip-path="url(#s-in)"' in small


def test_writes_every_file(tmp_path):
    assert brand.main(["--out", str(tmp_path)]) == 0
    names = {p.name for p in tmp_path.iterdir()}
    assert names == set(brand.FILES) | {"construction.svg"}
