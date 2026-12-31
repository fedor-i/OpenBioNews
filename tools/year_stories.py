"""The year in review as a handful of stories, for the edition, the page and the video.

The year's records (tools/year_review.py, docs/brief/year/<year>.json) are many counts;
the stories say what they add up to. Each story is a headline, one number with last
year's, a few facts with their records, and a chart; every word in them comes from
the data file, so they're rebuilt with it. A sidebar ("Also in the records") carries
what doesn't fit a story: where the trials run, IPOs, licensing.
"""
from __future__ import annotations

import html
import re
from datetime import date

import weekly_brief as wb
import year_review as yr

esc = html.escape


def _m(usd: float) -> str:
    return wb.money(usd)


def _pct(now: int, before: int) -> str:
    return yr.pct(now, before) or "new"


def _a(text: str, url: str | None) -> str:
    return f'<a href="{esc(url)}">{esc(text)}</a>' if url else esc(text)


def _names(items: list[str]) -> str:
    return ", ".join(items[:-1]) + (" and " if len(items) > 1 else "") + (items[-1] if items else "")


def thesis(data: dict) -> tuple[str, str]:
    """(headline, lede)."""
    t, a, d, y = data["trials"], data["approvals"], data["deals"], data["year"]
    eff = next(((c, p) for b, c, p in t["stopped"]["reasons"] if b == "efficacy or futility"), (0, 0))
    prev_n = (d.get("prev") or {}).get("billion")
    ipo = ((data.get("also") or {}).get("sec") or {}).get("ipo")
    lede = (f"Companies registered {_pct(t['new']['total'], t['new']['prev']).lstrip('+')} more Phase 3 trials and FDA "
            f"approved {a['total']} novel drugs ({a['prev']} in {y - 1}). {d['billion']} biopharma companies agreed to be "
            f"bought for $1B or more" + (f" ({prev_n} in {y - 1})" if prev_n else "")
            + (f", and {ipo[0]} went public ({ipo[1]})" if ipo else "") + ". But fewer Phase 3s posted "
            f"results ({t['results']['total']}, from {t['results']['prev']}), and more were ended because the drug didn't "
            f"work ({eff[0]}, from {eff[1]}).")
    return "More bets, bigger checks, fewer answers", lede


def ai_drug(it: dict) -> str:
    """"Rentosertib (INS018_055)" in the title reads better than the code."""
    m = re.search(r"\b([A-Z][a-z]{5,})\s*\(" + re.escape(it["key"]["what"]), it.get("title", ""))
    return m.group(1).lower() if m else it["key"]["what"]


def stories(data: dict) -> list[dict]:
    """[{id, head, big, label, was, facts: [html], chart: {...}}], in reading order. A story
    whose data is missing is left out."""
    t, a, d, y, prev = data["trials"], data["approvals"], data["deals"], data["year"], data["year"] - 1
    ob, out = t["obesity"], []

    # 1. Obesity
    new = [(s, c) for s, c, p in ob["sponsors"] if not p and c]
    down = [(s, c, p) for s, c, p in ob["sponsors"] if p and c < p]
    lead = [(s, c, p) for s, c, p in ob["sponsors"] if p and c >= p]
    facts = []
    if new:
        facts.append(f"{_names([s for s, _ in new])} registered {_names([str(c) for _, c in new])} obesity Phase 3s; "
                     f"none the year before.")
    if lead:
        facts.append(f"{lead[0][0]} registered {lead[0][1]} ({lead[0][2]} in {prev})"
                     + (f"; {down[0][0]}, the {prev} leader, {down[0][1]} ({down[0][2]})." if down else "."))
    obes = [it for it in a["items"] if re.search(r"glipron|glutide|cagrilintide", it["key"].get("cond", ""))]
    if obes:
        facts.append("FDA approved " + _names([f"{_a(it['title'], it['url'])} ({esc(it['key']['cond'])}, "
                                                f"{wb._md(it['date'])})" for it in obes]) + ".")
    if ob["largest"]:
        big = ob["largest"][0]
        facts.append(f"Largest: {_a(big['key']['org'] + ' · ' + big['key']['what'], big['url'])}, "
                     f"{big['n']:,} participants.")
    out.append({"id": "obesity", "head": "The obesity land-grab", "big": str(ob["total"]),
                "label": "new Phase 3 obesity trials",
                "was": f"{ob['prev']} in {prev} · {ob['participants']:,} planned participants ({ob['participants_prev']:,})",
                "facts": facts, "chart": {"kind": "paired", "title": "New obesity Phase 3s, by sponsor",
                                          "rows": [[s, c, p] for s, c, p in ob["sponsors"][:6]], "years": [y, prev]}})

    # 2. Deals
    big_deals = [r for r in d["items"] if r["usd"] >= 1e9]
    if big_deals:
        sz = yr.deal_sizes(d["items"])
        pv = d.get("prev")
        psz = yr.deal_sizes(pv["items"]) if pv else None
        facts = []
        if psz:
            facts.append(f"{sz['ten']} of them $10B or more ({psz['ten']} in {prev}); together {_m(sz['total'])} "
                         f"({_m(psz['total'])}).")
            facts.append(f"The typical big deal didn't grow: median {_m(sz['median'])} ({_m(psz['median'])}). "
                         f"There were more of them, and a bigger top.")
        top, second = big_deals[0], big_deals[1] if len(big_deals) > 1 else None
        if second:
            facts.append(f"{_a(top['by'] + ' agreed to pay ' + top['value'].split()[0] + ' for ' + top['key']['org'], top['url'])}"
                         f", {top['usd'] / second['usd']:.1f} times the next-biggest.")
        px = top.get("proxy")
        if px and px.get("bids"):          # the merger proxy's background: how the price got there
            md = lambda iso: f"{date.fromisoformat(iso):%b} {date.fromisoformat(iso).day}"  # noqa: E731
            vote = f"; shareholders vote {md(px['vote'])}, {px['vote'][:4]}" if px.get("vote") else ""
            facts.append(_a(f"Its merger proxy ({md(px['filed'])})", px["url"])
                         + f": {esc(top['by'])} opened at {px['bids'][0]} a share on {md(px['first_date'])} and raised "
                         f"{len(px['bids']) - 1} times, to {px['bids'][-1]}{vote}.")
        buyers: dict[str, list] = {}
        for r in big_deals:
            buyers.setdefault(wb._buyer(r["by"]), []).append(r)
        ipo = ((data.get("also") or {}).get("sec") or {}).get("ipo")
        if ipo:
            facts.append(f"And more companies went public: {ipo[0]} biopharma IPOs priced ({ipo[1]} in {prev}).")
        busy = sorted(((b, rs) for b, rs in buyers.items() if len(rs) > 1), key=lambda x: -len(x[1]))
        if busy:
            b, rs = busy[0]
            facts.append(f"Busiest buyer: {esc(b)}, {len(rs)} deals ({_names([r['key']['org'] for r in rs])}), "
                         f"{_m(sum(r['usd'] for r in rs))} together.")
        out.append({"id": "deals", "head": "Big pharma went shopping", "big": str(d["billion"]),
                    "label": "biopharma buyouts of $1B or more",
                    "was": f"{pv['billion']} in {prev}" if pv else "US-listed companies, from their 8-Ks",
                    "facts": facts,
                    "chart": {"kind": "bars", "title": f"agreed in {y}",
                              "rows": [[r["key"]["org"], wb._buyer(r["by"]), r["usd"], r["value"].split()[0]]
                                       for r in big_deals[:8]],
                              "mark": [pv["items"][0]["usd"], f"{prev}'s largest ({pv['items'][0]['value']})"] if pv else None}})

    # 3. More bets, fewer answers
    eff = next(((c, p) for b, c, p in t["stopped"]["reasons"] if b == "efficacy or futility"), (0, 0))
    comp = t["results"].get("completed") or {}
    facts = [f"FDA approved {a['total']} novel drugs ({a['prev']} in {prev}).",
             f"Phase 3 results posted: {t['results']['total']} ({t['results']['prev']})."
             + (f" Part of the reason is upstream: {comp[str(prev)]} industry Phase 3s reached primary completion in "
                f"{prev}, against {comp[str(prev - 1)]} and {comp[str(prev - 2)]} the two years before." if comp else "")]
    for s, c, drug, n, eff_n in [row for row in t["stopped"].get("by_sponsor", []) if len(row) >= 5][:2]:
        if n < 4:
            continue
        hit = next((it for it in t["stopped"].get("largest_failed", []) if drug in it["key"]["what"].lower()), None)
        lead = f"{s} ended {c} Phase 3s, every one with {drug}" if n == c else f"{s} ended {n} {drug} Phase 3s"
        if eff_n == n and hit and hit.get("note"):
            import brief_slides as bs  # noqa: PLC0415
            why = f", all {bs.short_reason('x: ' + hit['note'])}"
        else:
            why = f", {eff_n} of them for efficacy or futility" if eff_n else ""
        facts.append(lead + why + ".")
    quiet = next((it for it in t["stopped"].get("largest_failed", [])
                  if yr.stop_bucket(it.get("note", "")) == "no reason given"), None)
    if quiet:
        facts.append(f"{_a(quiet['key']['org'] + ' ended a ' + format(quiet['n'], ',') + '-patient Phase 3', quiet['url'])} "
                     f"of {esc(quiet['key']['what'].lower())} and gave no reason.")
    out.append({"id": "answers", "head": "More bets, fewer answers", "big": _pct(t["new"]["total"], t["new"]["prev"]),
                "label": "new Phase 3 trials", "was": f"{t['new']['total']:,} vs {t['new']['prev']:,}",
                "facts": facts,
                "chart": {"kind": "diverging", "title": f"{y} against {prev}",
                          "rows": [["New Phase 3 trials", t["new"]["total"], t["new"]["prev"]],
                                   ["Novel FDA approvals", a["total"], a["prev"]],
                                   ["Phase 3 results posted", t["results"]["total"], t["results"]["prev"]],
                                   ["Ended for efficacy or futility", eff[0], eff[1]]]}})

    # 4. AI / SI
    ai = data.get("ai_nam") or {}
    if ai:
        dev, tr, sec = ai["devices"], ai["trials"], ai.get("sec") or {}
        af = tr["ai_first"]
        facts = []
        for e in ai.get("eo", [])[:1]:
            facts.append(f"{_a('Executive Order ' + str(e.get('executive_order_number', '')), e['html_url'])} "
                         f"({wb._md(e['signing_date'])}) renamed it: federal agencies now say “Super Intelligence” (SI).")
        if tr.get("all_base") and all(tr["all_base"]):
            sh = [a / b * 100 for a, b in zip(tr["all"], tr["all_base"])]
            grew = tr["all_base"][0] / tr["all_base"][1] * 100 - 100
            facts.append(f"Trials mentioning AI/SI: {tr['all'][0]:,} ({tr['all'][1]:,}). All new trials grew too "
                         f"({grew:+.0f}%), so the share rose less: {sh[0]:.1f}% of new interventional trials, "
                         f"from {sh[1]:.1f}%.")
        facts.append(f"{_a(str(dev['now']) + ' AI/SI-enabled devices', dev['url'])} authorized Jan–"
                     f"{wb._md(dev['through']).split()[0]} ({dev['prev']} in the same months of {prev}).")
        if af["phase3"]:
            drug = ai_drug
            facts.append(f"AI-first developers registered {len(af['phase3'])} Phase 3s this year: " + _names(
                [_a(f"{it['key']['org'].split()[0].capitalize()}'s {drug(it)} ({it['key']['cond'].lower()})", it["url"])
                 for it in af["phase3"]]) + ".")
        went = ((data.get("also") or {}).get("sec") or {}).get("ipo_ai_first") or []
        if went:
            plain = [re.sub(r",? Inc\.?$", "", n) for n in went]
            facts.append(f"{_names(plain)} went public.")
        if sec.get("ai"):
            facts.append(f"Biopharma annual reports mentioning AI/SI: {sec['ai'][0]} ({sec['ai'][1]} in {prev}), "
                         f"flat.")
        rows = [["Trials mentioning AI/SI", tr["all"][0], tr["all"][1]],
                ["AI-first developers' new trials", af["trials"][0], af["trials"][1]],
                [f"AI/SI devices, Jan–{wb._md(dev['through']).split()[0]}", dev["now"], dev["prev"]]]
        if sec.get("ai"):
            rows.append(["Annual reports mentioning AI/SI", sec["ai"][0], sec["ai"][1]])
        out.append({"id": "ai", "head": "AI: renamed, not yet delivered", "big": _pct(tr["all"][0], tr["all"][1]),
                    "label": "trials mentioning AI/SI", "was": f"{tr['all'][0]:,} vs {tr['all'][1]:,}",
                    "facts": facts, "chart": {"kind": "diverging", "title": f"AI/SI in the records, {y} against {prev}",
                                              "rows": rows}})
        # 5. NAMs
        nam = sec.get("nam")
        docs = yr._first_of_each(ai.get("fda_nam", []))
        if nam or docs:
            facts = [f"{_a(yr.fr_title(doc), doc['html_url'])} ({wb._md(doc['publication_date'])})" for doc in docs]
            facts += [f"The year before: {_a(yr.fr_title(doc), doc['html_url'])} ({wb._md(doc['publication_date'])}, "
                      f"{doc['publication_date'][:4]})" for doc in ai.get("fda_nam_prev", [])]
            facts = ["FDA's moves: " + "; ".join(facts) + "."] if facts else []
            facts.append("The September rule changed the word (“animal” to “nonclinical” tests); it doesn't require "
                         "new methods.")
            out.append({"id": "nams", "head": "Fewer animals, on paper", "big": str(nam[0]) if nam else str(len(docs)),
                        "label": "biopharma annual reports citing NAMs" if nam else "FDA documents on NAMs",
                        "was": f"{nam[1]} in {prev}" if nam else "", "facts": facts,
                        "chart": {"kind": "paired", "title": "NAMs in the records", "rowscale": True, "years": [y, prev],
                                  "rows": ([["Biopharma 10-Ks citing NAMs", nam[0], nam[1]]] if nam else [])
                                  + [["FDA documents on NAMs", len(docs), len(yr._first_of_each(ai.get("fda_nam_prev", [])))]]}})
    return out


def also(data: dict) -> list[str]:
    """What doesn't fit a story, as facts (HTML)."""
    t, prev = data["trials"], data["year"] - 1
    out = []
    s, sp = t["new"].get("sites"), t["new"].get("sites_prev")
    if s and sp and s["listed"] and sp["listed"]:
        out.append(f"<strong>China:</strong> {100 * s['china_only'] / s['listed']:.0f}% of new industry Phase 3s that list "
                   f"sites run only in China ({100 * sp['china_only'] / sp['listed']:.0f}% in {prev}); "
                   f"{100 * s['us'] / s['listed']:.0f}% have a US site ({100 * sp['us'] / sp['listed']:.0f}%). Most: "
                   + ", ".join(f"{esc(n)} {c}" for n, c in s["china_sponsors"][:3]) + ".")
    sec = (data.get("also") or {}).get("sec") or {}
    if sec.get("ipo"):
        now, before, names = sec["ipo"]
        short = [re.sub(r",? (?:Inc|Ltd|LTD|AG|NV|Corp)\.?$", "", n) for n in names[:4]]
        out.append(f"<strong>IPOs:</strong> {now} biopharma IPOs priced ({before} in {prev})"
                   + (f", among them {esc(_names(short))}" if short else "") + ".")
    if sec.get("licensing"):
        now, before = sec["licensing"]
        out.append(f"<strong>Licensing:</strong> {now} biopharma companies reported a new license or collaboration "
                   f"deal in an 8-K ({before} in {prev}).")
    return out


def also_rows(data: dict) -> list[tuple[str, str, str, str]]:
    """(tag, number, what, last year) for the video's sidebar slide."""
    t, prev = data["trials"], data["year"] - 1
    rows = []
    s, sp = t["new"].get("sites"), t["new"].get("sites_prev")
    if s and sp and s["listed"] and sp["listed"]:
        rows.append(("China", f"{100 * s['china_only'] / s['listed']:.0f}%", "of new Phase 3s listing sites run only in China",
                     f"{100 * sp['china_only'] / sp['listed']:.0f}% in {prev}"))
        rows.append(("US", f"{100 * s['us'] / s['listed']:.0f}%", "have a US site", f"{100 * sp['us'] / sp['listed']:.0f}% in {prev}"))
    sec = (data.get("also") or {}).get("sec") or {}
    if sec.get("ipo"):
        rows.append(("IPOs", str(sec["ipo"][0]), "biopharma IPOs priced", f"{sec['ipo'][1]} in {prev}"))
    if sec.get("licensing"):
        rows.append(("Deals", str(sec["licensing"][0]), "companies reporting a licensing deal", f"{sec['licensing'][1]} in {prev}"))
    comp = t["results"].get("completed") or {}
    if comp:
        rows.append(("Results", str(comp[str(prev)]), f"Phase 3s completed in {prev}, so fewer results to post",
                     f"{comp[str(prev - 1)]} in {prev - 1}"))
    return rows


# --------------------------------------------------------------------------- #
# Charts (1200x675), in the edition's holiday look
# --------------------------------------------------------------------------- #
def chart_html(chart: dict, story: dict) -> str:
    import brief_slides as bs  # noqa: PLC0415
    kind, rows = chart["kind"], chart["rows"]
    body = ""
    if kind == "paired":
        top = max([max(c, p) for _, c, p in rows] + [1])
        y, prev = chart.get("years", ["", ""])
        scale = (lambda c, p: max(c, p, 1)) if chart.get("rowscale") else (lambda c, p: top)  # noqa: E731
        body = "".join(f'<div class="pr"><span class="k">{esc(n)}</span><div class="t"><b style="width:{100 * c / scale(c, p):.1f}%">'
                       f'</b><i style="width:{100 * p / scale(c, p):.1f}%"></i></div><span class="v">{c}<small>{p}</small></span></div>'
                       for n, c, p in rows)
        legend = f'<span><i></i>{y}</span><span><i class="old"></i>{prev}</span>'
    elif kind == "bars":
        top = max(r[2] for r in rows)
        mark = chart.get("mark")
        body = "".join(f'<div class="br"><span class="k">{esc(o)}<small>to {esc(b)}</small></span>'
                       f'<div class="t"><b style="width:{100 * u / top:.1f}%"></b>'
                       + (f'<em style="left:{100 * mark[0] / top:.1f}%"></em>' if mark else "")
                       + f'</div><span class="v">{esc(v)}</span></div>' for o, b, u, v in rows)
        legend = ""
        if mark:
            chart = {**chart, "title": f"line = {mark[1]}"}
    else:  # diverging: percent change, a bar either side of zero
        ch = [(n, (c - p) / p * 100 if p else 0, c, p) for n, c, p in rows]
        top = max([abs(x) for _, x, _, _ in ch] + [1])
        body = "".join(f'<div class="dv"><span class="k">{esc(n)}<small>{c:,} vs {p:,}</small></span><div class="t">'
                       f'<div class="neg">{"<b style=width:" + format(100 * -x / top, ".1f") + "%></b>" if x < 0 else ""}</div>'
                       f'<div class="pos">{"<b style=width:" + format(100 * x / top, ".1f") + "%></b>" if x > 0 else ""}</div>'
                       f'</div><span class="v {"down" if x < 0 else ""}">{"0%" if abs(x) < 0.5 else format(x, "+.0f") + "%"}</span></div>'
                       for n, x, c, p in ch)
        legend = ""
    return f"""<!doctype html><html><head><meta charset="utf-8">{bs.FONTS}<style>
*{{margin:0;padding:0;box-sizing:border-box}} html,body{{width:1200px;height:675px;overflow:hidden}}
body{{font-family:"IBM Plex Sans";color:{bs.INK};background:{bs.PAPER};display:grid;grid-template-columns:330px 1fr}}
.L{{position:relative;overflow:hidden;background-color:{bs.AUB};{bs.grid_aubergine(22)}color:{bs.IVORY};padding:34px 30px;
  display:flex;flex-direction:column}} .L > *:not(.snow){{position:relative;z-index:1}} {yr.SNOW_CSS}
.wm{{display:inline-flex;align-items:center;gap:.4em;font:700 24px Jost}}
.big{{margin-top:auto;font:600 {140 if len(story['big']) <= 2 else 116 if len(story['big']) == 3 else 88 if len(story['big']) == 4 else 72}px/.85 Jost;letter-spacing:-.04em}}
.lab{{margin-top:14px;font:600 30px/1.05 Jost}} .was{{margin-top:12px;font:500 16px/1.35 'IBM Plex Mono';color:{yr.ICE}}}
.R{{{yr.paper_rule(22)}padding:30px 40px 24px 44px;display:flex;flex-direction:column;min-width:0}}
h2{{font:600 30px/1.1 Jost;padding-bottom:12px;border-bottom:3px solid {bs.INK};display:flex;align-items:baseline;gap:16px;
  white-space:nowrap}}
h2 small{{font:400 18px 'IBM Plex Sans';color:{bs.MUTED};overflow:hidden;text-overflow:ellipsis}}
.lg{{margin-left:auto;display:flex;gap:18px;font:500 16px 'IBM Plex Sans'}} .lg span{{display:flex;align-items:center;gap:8px}}
.lg i{{width:16px;height:16px;background:{yr.BLUE}}} .lg i.old{{background:#B4A9BC}}
.lg .mk{{width:3px;height:18px;background:{bs.INK}}}
.c{{flex:1;display:flex;flex-direction:column;justify-content:space-evenly;margin-top:10px}}
.pr,.br,.dv{{display:grid;grid-template-columns:250px minmax(0,1fr) 110px;align-items:center;column-gap:16px}}
.k{{font:600 22px/1.1 Jost}} .k small{{display:block;font:400 15px 'IBM Plex Sans';color:{bs.MUTED};white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.pr .t b{{display:block;height:22px;background:{yr.BLUE}}} .pr .t i{{display:block;height:10px;margin-top:5px;background:#B4A9BC}}
.br .t{{position:relative}} .br .t b{{display:block;height:24px;background:{yr.BLUE}}}
.br .t em{{position:absolute;top:-6px;bottom:-6px;width:3px;background:{bs.INK}}}
.dv .t{{display:grid;grid-template-columns:1fr 1fr;border-left:0}} .dv .neg{{display:flex;justify-content:flex-end;border-right:2px solid {bs.INK}}}
.dv .t b{{display:block;height:26px;background:{yr.BLUE}}} .dv .neg b{{background:#B4A9BC}}
.v{{font:500 24px 'IBM Plex Mono';text-align:right}} .v small{{display:block;font-size:15px;color:{bs.MUTED}}} .v.down{{color:{bs.MUTED}}}
.ft{{margin-top:8px;font:500 13px 'IBM Plex Mono';color:{bs.MUTED}}}
</style></head><body>
<div class="L">{yr.snowfall([(120, -90, 300, .14), (260, 300, 30, .45), (20, 160, 20, .4)])}
<div class="wm">{bs.brand.mark_svg(28, body=bs.IVORY, hole=bs.AUB, uid="st-" + story["id"])}OpenBioNews</div>
<div class="big">{esc(story['big'])}</div><div class="lab">{esc(story['label'])}</div><div class="was">{esc(story['was'])}</div></div>
<div class="R"><h2>{esc(story['head'])}<small>{esc(chart['title'])}</small><span class="lg">{legend}</span></h2>
<div class="c">{body}</div><div class="ft">From the records: ClinicalTrials.gov · openFDA · FDA · SEC EDGAR · {bs.SITE_LABEL}</div></div>
</body></html>"""


def render_charts(data: dict, out_dir) -> list:
    import brief_card  # noqa: PLC0415
    paths = []
    for k, st in enumerate(stories(data), 1):
        if not st["chart"].get("rows"):
            continue
        path = out_dir / f"{data['year']}-story-{k}.png"
        if brief_card.render_page(chart_html(st["chart"], st), path, 1200, 675):
            paths.append(path)
    return paths


def stories_html(data: dict, img_base: str) -> str:
    """The stories as HTML sections; ``img_base`` is where the chart images are served."""
    parts = []
    for k, st in enumerate(stories(data), 1):
        img = (f'<p><img src="{esc(img_base)}{data["year"]}-story-{k}.png" alt="{esc(st["head"])}: chart" '
               f'style="max-width:100%"></p>' if st["chart"].get("rows") else "")
        parts.append(f'<section id="story-{st["id"]}"><h2>{k}. {esc(st["head"])}</h2>'
                     f'<p class="what"><b style="font-size:1.25rem">{esc(st["big"])}</b> {esc(st["label"])}'
                     f'{" (" + esc(st["was"]) + ")" if st["was"] else ""}</p>{img}'
                     f'<ul>{"".join(f"<li>{f}</li>" for f in st["facts"])}</ul></section>')
    return "".join(parts)
