#!/usr/bin/env python3
"""A short video and a swipeable PDF of the year in review, for LinkedIn.

Eight 1920x1080 slides drawn from docs/brief/year/<year>.json (tools/year_review.py),
in the holiday edition's look (the brand's aubergine and paper, snowflakes, an icy
blue accent): the year at a glance, where the new Phase 3 trials went, obesity, the
busiest sponsors, FDA's novel approvals by month, the biggest deals, the trials that
were stopped, and a thank-you. Every number comes from the data file.

    python tools/year_reel.py --year 2026 --out reel-2026/

Writes <out>/reel.mp4 (needs ffmpeg), <out>/reel.pdf and <out>/frames/. Needs
Playwright with Chromium; set OBN_CHROMIUM to use an existing Chromium binary.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shutil
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import brief_reel  # noqa: E402
import brief_slides as bs  # noqa: E402
import weekly_brief as wb  # noqa: E402
import year_review as yr  # noqa: E402

W, H = 1920, 1080
esc = bs.esc
OLD = "#B4A9BC"          # last year's bars, a muted lilac grey on paper
PARTS = ["The year", "Obesity", "Deals", "Fewer answers", "AI/SI & NAMs", "Also", "Thank you"]

# Snowflakes on the slides' aubergine panel (left, top, size, opacity), kept off the text.
PANEL_SNOW = [(300, -170, 560, .14), (540, 470, 44, .5), (585, 300, 26, .45), (20, 210, 22, .4),
              (470, 660, 30, .35)]
FULL_SNOW = [(1260, -220, 900, .12), (-200, 640, 620, .08), (1150, 820, 60, .5), (980, 120, 34, .45),
             (600, 40, 26, .45), (1780, 560, 44, .45), (720, 960, 30, .4)]

CSS = f"""{bs.SLIDE_CSS}
{yr.SNOW_CSS}
.nav .bar i.on{{background:{yr.BLUE}}}
body{{display:grid;grid-template-columns:640px 1fr}}
.L{{position:relative;overflow:hidden;background-color:{bs.AUB};{bs.grid_aubergine(36)}color:{bs.IVORY};
  padding:56px 56px 48px;display:flex;flex-direction:column}}
.L > *:not(.snow){{position:relative;z-index:1}}
.num{{font:600 250px/.8 Jost;letter-spacing:-.05em;margin-top:auto}}
.lab{{font:600 62px/1.04 Jost;margin:24px 0 0}}
.was{{font:500 30px/1.35 'IBM Plex Mono';color:{yr.ICE};margin:22px 0 auto}}
.R{{{yr.paper_rule(36)}padding:56px 72px 44px 76px;display:flex;flex-direction:column;min-width:0}}
h2{{font:600 46px/1.1 Jost;white-space:nowrap;display:flex;align-items:baseline;gap:22px;padding-bottom:18px;
  border-bottom:3px solid {bs.INK}}}
h2 small{{font:400 32px 'IBM Plex Sans';color:{bs.MUTED}}}
.lg{{margin-left:auto;display:flex;gap:26px;font:500 26px 'IBM Plex Sans';color:{bs.INK}}}
.lg span{{display:flex;align-items:center;gap:10px}} .lg i{{width:22px;height:22px;background:{yr.BLUE}}}
.lg i.old{{background:{OLD}}}
.chart{{flex:1;display:flex;flex-direction:column;justify-content:space-evenly;margin:8px 0 18px}}
.pr{{display:grid;grid-template-columns:360px minmax(0,1fr) 270px;align-items:center;column-gap:24px}}
.pr .k{{font:600 36px/1.1 Jost}} .pr .k small{{display:block;font:400 24px 'IBM Plex Sans';color:{bs.MUTED}}}
.pr .t{{display:flex;flex-direction:column;gap:7px}}
.pr .t b{{display:block;height:30px;background:{yr.BLUE}}} .pr .t i{{display:block;height:14px;background:{OLD}}}
.pr .v{{font:500 38px 'IBM Plex Mono';text-align:right;white-space:nowrap}}
.pr .v small{{display:block;font:500 24px 'IBM Plex Mono';color:{bs.MUTED}}}
.pr .v .up{{color:{yr.BLUE_TEXT}}}
.box{{border-top:1.5px solid {bs.HAIR};padding:16px 0 18px;font-size:30px;line-height:1.35}}
.box b{{font-family:Jost;font-weight:600}} .box em{{font-style:normal;color:{bs.MUTED}}}
.tag{{font:500 22px 'IBM Plex Mono';color:{bs.IVORY};background:{yr.BLUE};padding:4px 10px;text-transform:uppercase;
  letter-spacing:.02em;margin-right:14px;vertical-align:.15em}}
"""


def _page(body: str, extra: str = "") -> str:
    return (f'<!doctype html><html><head><meta charset="utf-8">{bs.FONTS}<style>{CSS}{extra}</style></head>'
            f"<body>{body}</body></html>")


def _nav(i: int) -> str:
    bars = "".join(f'<i class="{"on" if k == i else "done" if k < i else ""}"></i>' for k in range(len(PARTS)))
    nxt = f"Next · <b>{esc(PARTS[i + 1])}</b>" if i + 1 < len(PARTS) else f"Full review · <b>{bs.SITE_LABEL}</b>"
    return (f'<div class="nav"><span class="pos">{i + 1:02d} / {len(PARTS):02d}</span>'
            f'<div class="bar">{bars}</div><span class="next">{nxt}</span></div>')


def _left(data: dict, num: str, label: str, was: str, uid: str) -> str:
    size = min(250, int(530 / (0.62 * len(num))))
    return (f'<div class="L">{yr.snowfall(PANEL_SNOW)}{bs.wordmark(42, uid)}'
            f'<div class="when">{esc(yr._span(data))}</div>'
            f'<div class="num" style="font-size:{size}px">{esc(num)}</div><div class="lab">{esc(label)}</div>'
            f'<div class="was">{esc(was)}</div><div class="url">{bs.SITE_LABEL}</div></div>')


def paired_rows(rows: list[tuple[str, int, int]], prev_year: int, sub: dict | None = None) -> str:
    """One row per (label, this year, last year): two bars on a shared scale."""
    top = max([max(c, p) for _, c, p in rows] + [1])
    out = []
    for name, c, p in rows:
        ch = yr.pct(c, p)
        small = f"<small>{esc(sub[name])}</small>" if sub and sub.get(name) else ""
        out.append(f'<div class="pr"><div class="k">{esc(name)}{small}</div>'
                   f'<div class="t"><b style="width:{100 * c / top:.1f}%"></b><i style="width:{100 * p / top:.1f}%"></i></div>'
                   f'<div class="v">{c:,}<small>{p:,} in {prev_year}'
                   + (f' · <span class="up">{esc(ch)}</span>' if ch else "") + "</small></div></div>")
    return "".join(out)


def legend(year: int) -> str:
    return f'<span class="lg"><span><i></i>{year}</span><span><i class="old"></i>{year - 1}</span></span>'


def opening(data: dict) -> str:
    import year_stories as ys  # noqa: PLC0415
    cells = "".join(f"<div><b>{esc(n)}</b><span>{esc(w)}</span><em>{esc(p)}</em></div>"
                    for n, w, p in yr.card_numbers(data))
    rows = "".join(f'<li><i>{esc(t)}</i><span class="o">{esc(n)} <em>· {esc(d)}</em></span><span class="r">{esc(f)}</span></li>'
                   for t, n, d, f in yr.card_rows(data))
    extra = f"""body{{position:relative;background-color:{bs.AUB};{bs.grid_aubergine(36)}color:{bs.IVORY};
  padding:56px 72px 44px 56px;column-gap:80px}}
body > *:not(.snow){{position:relative;z-index:1}}
.L,.R{{background:none;padding:0}} .R{{display:flex;flex-direction:column}}
.yr{{font:600 236px/.8 Jost;letter-spacing:-.05em;margin-top:auto}}
.k{{display:grid;grid-template-columns:repeat(3,1fr);border-top:3px solid {bs.IVORY}}}
.k div{{padding:18px 20px 18px 0;border-bottom:1.5px solid rgba(244,241,232,.35)}}
.k b{{display:block;font:600 100px/.9 Jost;letter-spacing:-.04em}}
.k div:nth-child(-n+2) b{{color:{yr.ICE}}}
.k span{{display:block;font-size:28px;line-height:1.2;margin-top:10px}}
.k em{{display:block;font:500 22px 'IBM Plex Mono';font-style:normal;color:{bs.LIL_TEXT};margin-top:6px}}
ul{{list-style:none;flex:1;display:flex;flex-direction:column;justify-content:center;gap:4px}}
li{{display:grid;grid-template-columns:280px minmax(0,1fr) auto;column-gap:20px;align-items:baseline;padding:12px 0;
  border-bottom:1.5px solid rgba(244,241,232,.35)}}
li i{{font:500 22px 'IBM Plex Mono';white-space:nowrap;font-style:normal;color:{bs.AUB};background:{yr.ICE};
  padding:4px 10px;justify-self:start;text-transform:uppercase;letter-spacing:.02em}}
li .o{{font:600 38px/1.15 Jost;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
li .o em{{font-style:normal;font-weight:500;color:{bs.LIL_TEXT}}}
li .r{{font:500 32px 'IBM Plex Mono'}}
.nav{{border-top-color:{bs.IVORY}}} .nav .bar i{{background:rgba(244,241,232,.25)}} .nav .bar i.done{{background:{bs.IVORY}}}
.nav .bar i.on{{background:{yr.ICE}}} .nav .next{{color:{bs.LIL_TEXT}}} .nav .next b{{color:{bs.IVORY}}}
.was{{font:600 40px/1.15 Jost;color:{yr.ICE};margin:22px 0 auto}}"""
    body = (f'{yr.snowfall(FULL_SNOW)}<div class="L">{bs.wordmark(42, "yr-0")}'
            f'<div class="when">{esc(yr._span(data))} · vs {data["year"] - 1}</div>'
            f'<div class="yr">{data["year"]}</div><div class="lab">in biopharma records</div>'
            f'<div class="was">{esc(ys.thesis(data)[0])}</div><div class="url">{bs.SITE_LABEL}</div></div>'
            f'<div class="R"><div class="k">{cells}</div><ul>{rows}</ul>{_nav(0)}</div>')
    return _page(body, extra)


def surprises_slide(data: dict) -> str:
    sur = yr.surprises(data)
    rows = "".join(f'<div class="sp"><span class="n">{k + 1}</span><div><div class="h">{esc(x["head"])}</div>'
                   f'<div class="d">{esc(x["detail"])}</div></div></div>' for k, x in enumerate(sur))
    extra = f""".sp{{flex:1;display:grid;grid-template-columns:70px minmax(0,1fr);column-gap:22px;align-items:center;
  border-bottom:1.5px solid {bs.HAIR}}}
.sp .n{{font:600 56px/1 Jost;color:{yr.BLUE_TEXT}}}
.sp .h{{font:600 33px/1.1 Jost}} .sp .d{{font:400 24px/1.28 'IBM Plex Sans';color:{bs.MUTED};margin-top:4px;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}}"""
    return _page(_left(data, str(len(sur)), "surprises in the records", "what the trend lines\ndidn't show", "yr-s")
                 + f'<div class="R"><h2>The unexpected<small>each from the records</small></h2>'
                   f'<div class="chart" style="justify-content:stretch">{rows}</div>{_nav(5)}</div>',
                 ".was{white-space:pre-line}" + extra)


def ai_slide(data: dict) -> str:
    import year_stories as ys  # noqa: PLC0415
    ai, y = data.get("ai_nam") or {}, data["year"]
    dev, tr, sec = ai["devices"], ai["trials"], ai.get("sec") or {}
    eo = (ai.get("eo") or [{}])[0]
    nam_docs = yr._first_of_each(ai.get("fda_nam", []))
    rows = []
    if eo:
        rows.append(("EO", f"{eo.get('executive_order_number', '')}", "AI is now “Super Intelligence” (SI) for federal agencies",
                     f"signed {wb._md(eo['signing_date'])}"))
    rows.append(("AI/SI", f"{dev['now']}", "AI/SI-enabled medical devices authorized by FDA",
                 f"Jan–{date.fromisoformat(dev['through']):%b} · {dev['prev']} in {y - 1}"))
    rows.append(("AI/SI", f"{tr['all'][0]:,}", "trials using AI/SI or machine learning registered", f"{tr['all'][1]:,} in {y - 1}"))
    p3 = tr["ai_first"]["phase3"]
    if p3:
        rows.append(("AI/SI", str(len(p3)), "Phase 3s registered by AI-first developers: "
                     + ", ".join(f"{it['key']['org'].split()[0].capitalize()} {ys.ai_drug(it)}" for it in p3), f"{p3[0]['first'][:4]}"))
    if sec.get("nam"):
        rows.append(("NAMs", str(sec["nam"][0]), "biopharma annual reports citing new approach methodologies",
                     f"{sec['nam'][1]} in {y - 1}"))
    if nam_docs:
        def short(d):
            t = yr.fr_title(d)
            return ("NAM guidance" if "New Approach" in t else
                    "“animal” → “nonclinical” in its rules" if "Terminology" in t else
                    "fewer animal studies, cancer biologics" if "Oncology" in t else t.split(":")[0])
        rows.append(("NAMs", str(len(nam_docs)), "FDA: " + " · ".join(
            f"{short(d)}, {wb._md(d['publication_date'])}" for d in nam_docs[:3]), ""))
    body = "".join(f'<div class="ar"><span class="tg2">{esc(t)}</span><b>{esc(n)}</b><div class="tx">{esc(w)}</div>'
                   f'<span class="pv">{esc(p)}</span></div>' for t, n, w, p in rows)
    extra = f""".ar{{flex:1;display:grid;grid-template-columns:110px 200px minmax(0,1fr) auto;column-gap:22px;align-items:center;
  border-bottom:1.5px solid {bs.HAIR}}}
.ar .tg2{{font:500 20px 'IBM Plex Mono';color:{bs.IVORY};background:{yr.BLUE};padding:4px 8px;justify-self:start}}
.ar b{{font:600 66px/1 Jost;letter-spacing:-.03em;color:{yr.BLUE_TEXT}}}
.ar .tx{{font:500 29px/1.2 'IBM Plex Sans';display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}}
.ar .pv{{font:500 24px 'IBM Plex Mono';color:{bs.MUTED};white-space:nowrap}}"""
    return _page(_left(data, "AI/SI", "and new approach methodologies", "what the records show", "yr-ai")
                 + f'<div class="R"><h2>AI/SI & NAMs<small>FDA, ClinicalTrials.gov, SEC</small></h2>'
                   f'<div class="chart" style="justify-content:stretch">{body}</div>{_nav(4)}</div>', extra)


def areas_slide(data: dict) -> str:
    t, y = data["trials"]["new"], data["year"]
    rows = [(n, c, p) for n, c, p in t["areas"] if n != "Other"]
    rows.sort(key=lambda r: -r[1])
    return _page(_left(data, f"{t['total']:,}", "new industry Phase 3 trials",
                       f"{t['prev']:,} in {y - 1} · {yr.pct(t['total'], t['prev'])}", "yr-1")
                 + f'<div class="R"><h2>By therapy area<small>first registered, ClinicalTrials.gov</small>{legend(y)}</h2>'
                   f'<div class="chart">{paired_rows(rows, y - 1)}</div>{_nav(3)}</div>')


def obesity_slide(data: dict) -> str:
    ob, y, a = data["trials"]["obesity"], data["year"], data["approvals"]["items"]
    rows = [(s, c, p) for s, c, p in ob["sponsors"][:5]]
    approved = [it for it in a if re.search(r"glipron|glutide|cagrilintide", it["key"]["cond"])]
    box = "".join(f'<div class="box"><span class="tag">Approved {esc(wb._md(it["date"]))}</span><b>{esc(it["title"])}</b> '
                  f'<em>{esc(it["key"]["cond"].replace(", ", " + "))} · {esc(it["key"]["org"])}</em></div>' for it in approved)
    return _page(_left(data, str(ob["total"]), "new Phase 3 obesity trials",
                       f"{ob['prev']} in {y - 1}\n{ob['participants']:,} planned participants", "yr-2")
                 + f'<div class="R"><h2>The most active sponsors<small>new obesity Phase 3s</small>{legend(y)}</h2>'
                   f'<div class="chart">{paired_rows(rows, y - 1)}</div>{box}{_nav(1)}</div>',
                 ".was{white-space:pre-line}")


def sponsors_slide(data: dict) -> str:
    t, y = data["trials"]["new"], data["year"]
    s, c, p = t["sponsors"][0]
    rows = [(n, c2, p2) for n, c2, p2 in t["sponsors"][:8]]
    return _page(_left(data, str(c), f"new Phase 3s from {s}, the busiest sponsor", f"{p} in {y - 1}", "yr-3")
                 + f'<div class="R"><h2>Busiest Phase 3 sponsors<small>new industry trials</small>{legend(y)}</h2>'
                   f'<div class="chart" style="gap:4px">{paired_rows(rows, y - 1)}</div>{_nav(5)}</div>',
                 ".pr .t b{height:24px} .pr .t i{height:11px} .pr .k{font-size:32px} .pr .v{font-size:32px}")


def approvals_slide(data: dict) -> str:
    a, y = data["approvals"], data["year"]
    months = [(f"{y}-{m:02d}", a["by_month"].get(f"{y}-{m:02d}", 0)) for m in range(1, 13)]
    top = max(n for _, n in months) or 1
    cols = "".join(f'<div class="c"><span>{n}</span><b style="height:{100 * n / top:.0f}%"></b>'
                   f'<em>{date(y, int(k[5:]), 1):%b}</em></div>' for k, n in months)
    obesity = [it for it in a["items"] if re.search(r"glipron|glutide|cagrilintide", it["key"]["cond"])]
    known = sorted(a["items"], key=lambda r: -r.get("sponsor_apps", 0))
    picks = sorted({it["cite"]: it for it in (obesity + known)[:6]}.values(), key=lambda r: r["date"])
    names = " · ".join(f'<b>{esc(it["title"])}</b> <em>{esc(it["key"]["org"])}</em>' for it in picks)
    extra = f""".cols{{flex:1;display:grid;grid-template-columns:repeat(12,1fr);column-gap:18px;align-items:end;margin:28px 0 12px}}
.c{{height:100%;display:flex;flex-direction:column;justify-content:flex-end;align-items:center;gap:8px}}
.c b{{width:100%;background:{yr.BLUE};min-height:4px}} .c span{{font:500 32px 'IBM Plex Mono'}}
.c em{{font:500 26px 'IBM Plex Mono';font-style:normal;color:{bs.MUTED}}}
.box{{font-size:27px}}"""
    return _page(_left(data, str(a["total"]), "novel drugs approved by FDA",
                       f"{a['prev']} in {y - 1}\n{a['priority']} priority review · {a['orphan']} orphan", "yr-4")
                 + f'<div class="R"><h2>By month<small>new molecules and biologics, CDER</small></h2>'
                   f'<div class="cols">{cols}</div><div class="box">Among them: {names}</div>{_nav(6)}</div>',
                 ".was{white-space:pre-line}" + extra)


def deals_slide(data: dict) -> str:
    d, y = data["deals"], data["year"]
    rows = [r for r in d["items"] if r["usd"] >= 1e9][:8]
    top = max(r["usd"] for r in rows)
    bars = "".join(
        f'<div class="dl"><div class="k">{esc(r["key"]["org"])}<small>to {esc(r["by"])}</small></div>'
        f'<div class="t"><b style="width:{100 * r["usd"] / top:.1f}%"></b></div>'
        f'<div class="v">{esc(r["value"].split()[0])}{"<small>enterprise value</small>" if "enterprise" in r["value"] else ""}</div></div>'
        for r in rows)
    extra = f""".dl{{display:grid;grid-template-columns:400px minmax(0,1fr) 200px;align-items:center;column-gap:24px}}
.dl .k{{font:600 36px/1.05 Jost}} .dl .k small{{display:block;font:400 24px 'IBM Plex Sans';color:{bs.MUTED};
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.dl .t b{{display:block;height:34px;background:{yr.BLUE}}}
.dl .v{{font:500 38px 'IBM Plex Mono';text-align:right}} .dl .v small{{display:block;font:500 20px 'IBM Plex Mono';color:{bs.MUTED}}}"""
    prev = d.get("prev")
    if prev:
        a, b = yr.deal_sizes(d["items"]), yr.deal_sizes(prev["items"])
        m = lambda v: wb.money(v).replace(".0B", "B")  # noqa: E731
        was = (f"{b['billion']} in {y - 1}\n$10B+: {a['ten']} ({b['ten']})\nmedian {m(a['median'])} ({m(b['median'])})\n"
               f"together {m(a['total'])} ({m(b['total'])})")
    else:
        was = "US-listed companies;\nvalues from their own 8-Ks"
    return _page(_left(data, str(d["billion"]), "biopharma buyouts of $1B or more agreed", was, "yr-5")
                 + f'<div class="R"><h2>The biggest<small>agreed in {y}, by deal value</small></h2>'
                   f'<div class="chart">{bars}</div>{_nav(2)}</div>', ".was{white-space:pre-line}" + extra)


def stopped_slide(data: dict) -> str:
    st, y = data["trials"]["stopped"], data["year"]
    eff = next(((c, p) for b, c, p in st["reasons"] if b == "efficacy or futility"), (0, 0))
    rows = [(b[0].upper() + b[1:], c, p) for b, c, p in st["reasons"] if b in
            ("efficacy or futility", "business or sponsor decision", "enrolment", "safety")]
    fails = []
    for it in st.get("largest_failed", [])[:3]:
        why = "no reason given" if not it.get("note") or yr.stop_bucket(it["note"]) == "no reason given" \
            else bs.short_reason("x: " + it["note"])
        fails.append(f'<div class="box"><b>{esc(it["key"]["org"])}</b> · {esc(it["key"]["what"])} '
                     f'<em>· {it["n"]:,} patients · {esc(why)}</em></div>')
    who = "\n".join(f"{s} {row[1]}" + (f" ({'all' if row[3] == row[1] else row[3]} {row[2]})" if row[2] and row[3] > 1 else "")
                     for row in st["by_sponsor"][:2] for s in [row[0].replace("Merck Sharp & Dohme", "Merck")])
    return _page(_left(data, str(eff[0]), "Phase 3s ended for efficacy or futility",
                       f"{eff[1]} in {y - 1} · {st['total']} terminated in all\nMost ended:\n{who}", "yr-6")
                 + f'<div class="R"><h2>Why trials were terminated<small>as stated</small>{legend(y)}</h2>'
                   f'<div class="chart">{paired_rows(rows, y - 1)}</div>'
                   f'<div style="font:500 24px IBM Plex Mono;color:{bs.MUTED};padding:4px 0 8px">The largest:</div>'
                   f'{"".join(fails)}{_nav(8)}</div>',
                 ".was{white-space:pre-line;font-size:26px} .box{font-size:28px;padding:12px 0 13px}")


def answers_slide(data: dict) -> str:
    import year_stories as ys  # noqa: PLC0415
    st = next(x for x in ys.stories(data) if x["id"] == "answers")
    rows = st["chart"]["rows"]
    ch = [(n, (c - p) / p * 100 if p else 0, c, p) for n, c, p in rows]
    top = max([abs(x) for _, x, _, _ in ch] + [1])
    body = "".join(
        f'<div class="dvr"><div class="k">{esc(n)}<small>{c:,} vs {p:,}</small></div><div class="t"><div class="neg">'
        + (f'<b style="width:{100 * -x / top:.1f}%"></b>' if x < 0 else "") + '</div><div class="pos">'
        + (f'<b style="width:{100 * x / top:.1f}%"></b>' if x > 0 else "") + f'</div></div>'
        f'<div class="v{" down" if x < 0 else ""}">{x:+.0f}%</div></div>' for n, x, c, p in ch)
    facts = [re.sub(r"<[^>]+>", "", f) for f in st["facts"][1:4]]
    extra = f""".dvr{{display:grid;grid-template-columns:420px minmax(0,1fr) 170px;align-items:center;column-gap:24px}}
.dvr .k{{font:600 38px/1.1 Jost}} .dvr .k small{{display:block;font:400 26px 'IBM Plex Mono';color:{bs.MUTED}}}
.dvr .t{{display:grid;grid-template-columns:1fr 1fr}} .dvr .neg{{display:flex;justify-content:flex-end;border-right:3px solid {bs.INK}}}
.dvr .t b{{display:block;height:40px;background:{yr.BLUE}}} .dvr .neg b{{background:{OLD}}}
.dvr .v{{font:500 44px 'IBM Plex Mono';text-align:right}} .dvr .v.down{{color:{bs.MUTED}}}
.box{{font-size:25px;padding:10px 0 11px}}"""
    return _page(_left(data, st["big"], st["label"], st["was"], "yr-ans")
                 + f'<div class="R"><h2>{esc(st["head"])}<small>{esc(st["chart"]["title"])}</small></h2>'
                   f'<div class="chart">{body}</div>' + "".join(f'<div class="box">{esc(f)}</div>' for f in facts)
                 + f'{_nav(3)}</div>', extra)


def also_slide(data: dict) -> str:
    import year_stories as ys  # noqa: PLC0415
    rows = ys.also_rows(data)
    body = "".join(f'<div class="ar"><span class="tg2">{esc(t)}</span><b>{esc(n)}</b><div class="tx">{esc(w)}</div>'
                   f'<span class="pv">{esc(p)}</span></div>' for t, n, w, p in rows)
    extra = f""".ar{{flex:1;display:grid;grid-template-columns:130px 200px minmax(0,1fr) auto;column-gap:22px;align-items:center;
  border-bottom:1.5px solid {bs.HAIR}}}
.ar .tg2{{font:500 20px 'IBM Plex Mono';color:{bs.IVORY};background:{yr.BLUE};padding:4px 8px;justify-self:start}}
.ar b{{font:600 70px/1 Jost;letter-spacing:-.03em;color:{yr.BLUE_TEXT}}}
.ar .tx{{font:500 32px/1.2 'IBM Plex Sans'}} .ar .pv{{font:500 26px 'IBM Plex Mono';color:{bs.MUTED};white-space:nowrap}}"""
    first = rows[0] if rows else ("", "", "", "")
    return _page(_left(data, first[1], first[2], first[3], "yr-also")
                 + f'<div class="R"><h2>Also in the records<small>trials, IPOs, licensing</small></h2>'
                   f'<div class="chart" style="justify-content:stretch">{body}</div>{_nav(5)}</div>', extra)


def closing(data: dict) -> str:
    iss = data["issues"]
    news = re.sub(r"^https?://(www\.)?", "", wb.NEWSLETTER or "").rstrip("/")
    news = re.sub(r"-\d{6,}$", "", news)
    extra = f"""body{{position:relative;display:flex;flex-direction:column;justify-content:center;background-color:{bs.AUB};
  {bs.grid_aubergine(36)}color:{bs.IVORY};padding:72px 120px 56px}}
body > *:not(.snow){{position:relative;z-index:1}}
h1{{font:600 150px/.95 Jost;letter-spacing:-.04em;margin-top:auto}}
p{{font:500 46px/1.3 'IBM Plex Sans';margin-top:34px;max-width:1500px}}
p.m{{font:500 34px 'IBM Plex Mono';color:{yr.ICE};margin-top:22px}}
.foot{{margin-top:auto;font:500 28px 'IBM Plex Mono';color:{bs.LIL_TEXT};display:flex;justify-content:space-between}}"""
    body = (f'{yr.snowfall(FULL_SNOW)}{bs.wordmark(42, "yr-7")}<h1>Thank you for reading</h1>'
            f"<p>A new issue every Monday: the week in biopharma records, each linked to its source.</p>"
            + (f'<p class="m">{esc(news)}</p>' if news else "")
            + f'<p class="m">{iss["count"]} issues · {iss["records"]:,} records since we started</p>'
            f'<div class="foot"><span>ClinicalTrials.gov · openFDA · SEC EDGAR</span><b>{bs.SITE_LABEL}</b></div>')
    return _page(body, extra)


def slides(data: dict) -> list[str]:
    """The stories, in the edition's order: the year at a glance, obesity, deals, more bets and
    fewer answers, AI/SI and NAMs, what else the records show, a thank-you."""
    return [opening(data), obesity_slide(data), deals_slide(data), answers_slide(data),
            *([ai_slide(data)] if data.get("ai_nam") else []), also_slide(data), closing(data)]


def render(data: dict, out: Path) -> list[Path]:
    from playwright.sync_api import sync_playwright  # noqa: PLC0415
    frames_dir = out / "frames"
    if frames_dir.exists():
        shutil.rmtree(frames_dir)
    frames_dir.mkdir(parents=True)
    exe = os.environ.get("OBN_CHROMIUM")
    paths = []
    with sync_playwright() as p:
        browser = p.chromium.launch(**({"executable_path": exe} if exe else {}))
        page = browser.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
        for n, doc in enumerate(slides(data)):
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


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--year", type=int, required=True)
    ap.add_argument("--data", default=str(yr.OUT / "year"), help="the directory with <year>.json")
    ap.add_argument("--out", default="reel")
    args = ap.parse_args(argv)
    data = json.loads((Path(args.data) / f"{args.year}.json").read_text("utf-8"))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    frames = render(data, out)
    video = brief_reel.encode(frames, out, hold=5.0)
    print(f"{len(frames)} slides -> {out / 'reel.pdf'}" + (f", {video}" if video else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
