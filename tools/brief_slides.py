"""The weekly brief in the OpenBioNews design: video slides and share images.

Everything here is drawn from the week's data file (docs/brief/data/<end>.json), the
same one the newsletter is built from, so every figure matches the newsletter:

  slides(brief)            [(part, html)]: the 1920x1080 slides for the video and PDF.
                           An all-aubergine opening slide (the week's total, the six
                           counts, four highlights), then one slide per section with
                           records: New Phase 3, Results posted, Stopped, FDA approvals,
                           SEC M&A, and Licensing, IPOs & other SEC filings.
  card_html(brief, kind)   the 1200x630 link-preview card ("card") or the 1080x1350
                           image to attach to a LinkedIn post ("post").

The design: aubergine and paper on a faint squared-notebook grid with a vermilion
margin rule, large Jost numerals, IBM Plex Sans for text and IBM Plex Mono for dates,
sizes and identifiers, and the mark from tools/brand.py. Vermilion picks out the
week's significant records by the rules in SIGNIFICANT; each section slide shows the
rule as a legend and says whether its rows are the whole section ("All 4") or a
selection ("Top 5 of 25"). A section whose source was unavailable is never shown as
zero: its count reads "unavailable" and it gets no slide.
"""

from __future__ import annotations

import datetime as dt
import html
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import brand  # noqa: E402
import weekly_brief as wb  # noqa: E402

AUB, INK, VER, LIL = brand.AUBERGINE, brand.INK, brand.VERMILION, brand.LILAC
PAPER, IVORY = brand.PAPER, brand.IVORY
VER_TEXT = "#A83F29"   # vermilion for text on paper (5.2:1); VER is for bars, tags and rules
LIL_TEXT = "#ECE7EF"   # secondary text on aubergine (6.5:1)
MUTED = "#463E4B"      # secondary text on paper (8.6:1)
HAIR = "#D3CBD8"       # hairlines on paper
FONTS = ('<link href="https://fonts.googleapis.com/css2?family=Jost:wght@500;600;700'
         '&family=IBM+Plex+Sans:wght@400;500;600&family=IBM+Plex+Mono:wght@400;500'
         '&display=block" rel="stylesheet">')
SITE_LABEL = "fedor-i.github.io/OpenBioNews"
esc = html.escape

# The six counts, in the newsletter's order.
SIX = [("new_trials", "New Phase 3 trials"), ("results", "Phase 3 results posted"),
       ("stopped", "Phase 3 trials stopped"), ("approvals", "FDA approvals"),
       ("recalls", "Class I recalls"), ("sec", "SEC deals & IPO filings")]
# The slides, in order, with their short names for the progress line.
PARTS = {"week": "The week", "new_trials": "New Phase 3", "results": "Results posted",
         "stopped": "Stopped", "approvals": "FDA approvals", "sec": "SEC: M&A",
         "sec_more": "Licensing, IPOs & other SEC"}
ROWS = 5   # records per section slide

STOP_WHY = re.compile(r"futility|efficacy|safety|benefit|toxicit|adverse|death|did not meet|"
                      r"primary endpoint", re.I)


def participants(item: dict) -> int:
    f = next((f for f in item.get("facts", []) if f.endswith("participants")), "")
    return int(re.sub(r"\D", "", f) or 0)


# Which records vermilion marks, and the legend shown for it.
SIGNIFICANT = {
    "new_trials": (lambda it: participants(it) >= 5000, "5,000+ participants"),
    "results": (lambda it: participants(it) >= 1000, "1,000+ participants"),
    "stopped": (lambda it: bool(STOP_WHY.search(affirmed(it.get("note", "")))), "efficacy or safety"),
    "sec": (lambda it: (it.get("size") or 0) >= 1e9, "$1B+ float"),
}


def significant(part: str, item: dict) -> bool:
    rule = SIGNIFICANT.get("sec" if part == "sec_more" else part)
    return bool(rule and rule[0](item))


# The sponsor's stated reason for stopping, in a few words.
# Phrases that rule a reason OUT ("unrelated to safety", "not safety-related") must
# not count as that reason.
NEGATED = re.compile(r"(?:un)?related to safety|not (?:a )?safety[- ]related|not related to safety|"
                     r"no (?:new )?(?:safety )?concerns?(?: identified)?|not due to (?:safety|efficacy)|"
                     r"(?:with )?no (?:new )?safety (?:signals?|issues?|concerns?)|"
                     r"fully (?:enrolled|recruited|accrued)|(?:enrollment|enrolment|recruitment) (?:was )?completed?", re.I)


def affirmed(note: str) -> str:
    """The note with its negated reasons removed."""
    return NEGATED.sub(" ", note)


REASONS = [
    (re.compile(r"not enrolled any|no (?:patients|participants) (?:were )?enrolled", re.I),
     lambda m, t: "no patients enrolled"),
    (re.compile(r"\b(?:LTE|long[- ]term extension|extension)\b[^.]{0,40}?terminated[^.]{0,30}?"
                r"(?:based on|after|following|due to) the (?:primary|main) results", re.I),
     lambda m, t: "extension stopped after the primary results"),
    (re.compile(r"(\w+) extension was terminated", re.I),
     lambda m, t: f"{m.group(1)} extension stopped early"
     + ("; main study completed" if re.search(r"finished|completed|as planned", t, re.I) else "")),
    (re.compile(r"futility", re.I),
     lambda m, t: "futility at interim analysis" if re.search("interim", t, re.I) else "futility"),
    (re.compile(r"(insufficient|lack of) efficacy", re.I), lambda m, t: "insufficient efficacy"),
    (re.compile(r"outcome of the (\S+) (study|trial)", re.I),
     lambda m, t: f"after {m.group(1)} missed its primary endpoint"
     if re.search(r"did not meet|missed", t, re.I) else f"after the {m.group(1)} results"),
    (re.compile(r"business|strategic|strategy|portfolio|commercial|priorit", re.I), lambda m, t: "business decision"),
    (re.compile(r"sponsor(?:'s)? decision", re.I), lambda m, t: "sponsor decision"),
    (re.compile(r"enrol|recruit|accrual", re.I), lambda m, t: "slow enrolment"),
    (re.compile(r"safety", re.I), lambda m, t: "safety"),
]


def short_reason(note: str) -> str:
    """The stated reason in a few words; otherwise its opening words."""
    text = note.split(":", 1)[-1].strip().rstrip(".")
    plain = affirmed(text)
    for pat, say in REASONS:
        m = pat.search(plain)
        if m:
            return say(m, text)
    return wb._short(text, 48)


def tidy_drug(what: str) -> str:
    """'co-administration of a and b + co-administration of c and d' -> 'a/b + c/d';
    names the registry shouts in capitals are written in title case (codes kept)."""
    w = re.sub(r"(?i)co-?administration of\s+", "", what)
    letters = [c for c in w if c.isalpha()]
    if len(letters) > 12 and sum(c.isupper() for c in letters) / len(letters) > 0.8:
        w = " ".join(t.capitalize() if len(t) > 3 and t.isalpha() and t.isupper() else t
                     for t in w.split(" "))
    if " + " in w:
        w = " + ".join(re.sub(r"\s+and\s+", "/", part) for part in w.split(" + "))
    return w


def _date(iso: str) -> str:
    d = dt.date.fromisoformat(iso)
    return f"{d:%b} {d.day}"


def tags(part: str, item: dict) -> list[str]:
    """Short labels for how a record continues a story: "3rd since Nov 23" for the same
    company and drug in an earlier issue, "also posted results" for a trial in two
    sections this week. The full wording is in the brief and the post draft."""
    key = "sec" if part == "sec_more" else part
    out = []
    th = item.get("thread")
    if th:
        d = dt.date.fromisoformat(th["since"])
        out.append(f"{wb._ordinal(th['n'])} this week" if th.get("this_week") else f"{wb._ordinal(th['n'])} since {d:%b} {d.day}")
    out += [{"new_trials": "also new", "results": "also posted results", "stopped": "also stopped"}[o]
            for o in item.get("also") or [] if key != o]
    for r in (item.get("related") or [])[:1]:          # one tag: the slide has little room
        when = _date(r.get("date") or r["week"])
        if r.get("role") == "buyer":
            continue                                    # the buyer's past is for the brief, not the tag
        out.append({"approvals": f"approved {when}", "sec": f"M&A filing {when}",
                    "new_trials": f"new Phase 3 {when}", "results": f"results {when}",
                    "stopped": f"stopped {when}"}[r["kind"]])
    return out


def fields(part: str, item: dict, drop: tuple[str, ...] = ()) -> tuple[str, str, str, str]:
    """(company, what, detail line, right-hand value) for one record. ``drop`` removes
    words the slide's header already says (e.g. "priority review" when all are)."""
    k = item.get("key") or {}
    org = k.get("org", "")
    what = tidy_drug(k.get("what") or wb._short(item.get("title", ""), 80))
    cond, right = k.get("cond", ""), ""
    if part == "stopped" and item.get("note"):
        why = short_reason(item["note"])
        cond = f"{cond} · {why}" if cond else why
    if part in ("new_trials", "results", "stopped"):
        right = f"n = {participants(item):,}" if participants(item) else ""
    elif part == "approvals":
        d = next((f[9:] for f in item.get("facts", []) if f.startswith("approved ")), "")
        right = _date(d) if d else ""
        cond = " · ".join(x for x in (cond, k.get("kind"), k.get("extra")) if x and x not in drop)
    elif part in ("sec", "sec_more"):
        right = " · ".join(x for x in (k.get("acr"), k.get("cond", "").replace(" float", "")) if x)
        cond = ""
        d = item.get("deal") or item.get("terms") or {}
        if d.get("by"):                    # a company that was bought (or agreed to be): the deal, not its float
            what = f"acquired by {d['by']}" if item.get("deal") else f"to be acquired by {d['by']}"
            right = " · ".join(x for x in (k.get("acr"), d.get("value") and f"{d['value']} deal") if x)
            cond = d.get("per_share", "")
    return org, what, cond, right


def _grid(cell: int, minor: str, major: str, margin: tuple[int, str] | None = None) -> str:
    """A squared-notebook background: fine lines, a stronger line every five squares,
    and optionally a margin rule."""
    g = (f"linear-gradient({minor} 1px,transparent 1px),linear-gradient(90deg,{minor} 1px,transparent 1px),"
         f"linear-gradient({major} 1px,transparent 1px),linear-gradient(90deg,{major} 1px,transparent 1px)")
    size = f"{cell}px {cell}px,{cell}px {cell}px,{cell * 5}px {cell * 5}px,{cell * 5}px {cell * 5}px"
    if margin:
        x, c = margin
        g = f"linear-gradient(90deg,transparent {x}px,{c} {x}px,{c} {x + 2}px,transparent {x + 2}px)," + g
        size = "100% 100%," + size
    return f"background-image:{g};background-size:{size};"


def grid_paper(cell: int) -> str:
    return _grid(cell, "rgba(101,70,111,.06)", "rgba(101,70,111,.12)", (cell, VER))


def grid_aubergine(cell: int) -> str:
    return _grid(cell, "rgba(244,241,232,.036)", "rgba(244,241,232,.072)")


def wordmark(px: int, uid: str) -> str:
    return (f'<span class="wm" style="font-size:{px}px">'
            f'{brand.mark_svg(int(px * 1.7), body=IVORY, hole=AUB, uid=uid)}<span>OpenBioNews</span></span>')


def numeral_size(n: int, width: int, cap: int = 620) -> int:
    """The largest Jost numeral that fits ``width`` px (a digit is about 0.64 em)."""
    return min(cap, int(width / (0.64 * len(str(n)))))


def name_size(text: str) -> int:
    """Company · drug line: smaller type for longer names, so they wrap rather than cut."""
    n = len(text)
    return 54 if n <= 30 else 48 if n <= 40 else 42 if n <= 54 else 38


def scope(shown: int, total: int) -> str:
    """Whether the rows are the whole section or a selection of it."""
    return f"All {total}" if shown >= total else f"Top {shown} of {total}"


def _ok(sec: dict) -> bool:
    return "error" not in sec


def counts(brief: dict) -> list[tuple[str, int | None, str]]:
    """(label, count, why) for the six counts; count is None when there is no figure:
    the source was unavailable, or (older weeks) the brief didn't cover it yet."""
    secs = wb.with_all_sections(brief)["sections"]
    return [(name, secs[k].get("total", 0), "") if _ok(secs[k]) else
            (name, None, "not tracked yet" if secs[k]["error"] == wb.NOT_YET else "unavailable")
            for k, name in SIX]


def _count_cells(brief: dict) -> str:
    cells = []
    for name, n, why in counts(brief):
        if n is None:
            cells.append(f'<div class="na"><b>–</b><span>{esc(name)}: {why}</span></div>')
        else:
            cells.append(f'<div><b>{n:,}</b><span>{esc(name)}</span></div>')
    return "".join(cells)


def week_total(brief: dict) -> int:
    """Records this week, each counted once (a trial that posted results and was stopped
    in the same week is one record)."""
    return wb.distinct_records(brief)


def overlap_note(brief: dict) -> str:
    """Why the tiles add up to more than the total: a trial that posted results and was
    stopped in the same week is in two tiles and counted once (Dec 7-13, 2026: the
    tiles add to 87, the week has 86 records)."""
    n = wb.distinct_overlap(brief)
    if not n:
        return ""
    return "1 trial is in two tiles, counted once" if n == 1 else f"{n} trials are in two tiles, counted once"


def highlights(brief: dict, approvals: int = 1) -> list[tuple[str, str, dict]]:
    """(tag, part, record) for the opening slide and the share images: the largest new
    trial, the largest company in an M&A filing, an approval (priority review first)
    and the largest stopped trial. Sections without records are left out."""
    secs = wb.with_all_sections(brief)["sections"]
    items = lambda k: secs[k].get("items", []) if _ok(secs[k]) else []  # noqa: E731
    ma = [i for i in items("sec") if (i.get("key") or {}).get("extra") == "M&A"]
    appr = sorted(items("approvals"), key=lambda i: (i.get("key") or {}).get("extra") != "priority review")
    out = []
    if items("new_trials"):
        out.append(("Largest trial", "new_trials", items("new_trials")[0]))
    if ma:
        out.append(("Biggest deal" if (ma[0].get("deal") or {}).get("value") else "Largest M&A filer", "sec", ma[0]))
    out += [("Approved", "approvals", i) for i in appr[:approvals]]
    if items("stopped"):
        out.append(("Stopped", "stopped", items("stopped")[0]))
    return out


# ------------------------------------------------------------------ slides (1920x1080)

SLIDE_CSS = f"""*{{margin:0;padding:0;box-sizing:border-box}}
html,body{{width:1920px;height:1080px;overflow:hidden}}
body{{font-family:"IBM Plex Sans",sans-serif;color:{INK};background:{PAPER}}}
.wm{{display:inline-flex;align-items:center;gap:.4em;font-family:Jost;font-weight:700;color:{IVORY};
  letter-spacing:-.015em;line-height:1}}
.when{{margin-top:32px;font:500 34px 'IBM Plex Mono';color:{LIL_TEXT}}}
.lab{{font:600 72px/1.04 Jost;letter-spacing:-.015em;margin:26px 0 auto}}
.url{{font:500 27px 'IBM Plex Mono';color:{IVORY}}}
.nav{{display:flex;align-items:center;gap:28px;padding-top:22px;border-top:3px solid {INK};
  font-size:30px;white-space:nowrap}}
.nav .pos{{font:500 30px 'IBM Plex Mono'}}
.nav .bar{{flex:1;display:flex;gap:8px}} .nav .bar i{{flex:1;height:10px;background:{HAIR}}}
.nav .bar i.done{{background:{INK}}} .nav .bar i.on{{background:{VER}}}
.nav .next{{color:{MUTED}}} .nav .next b{{color:{INK};font-weight:600}}
"""


def _nav(order: list[str], part: str) -> str:
    i = order.index(part)
    bars = "".join(f'<i class="{"on" if k == i else "done" if k < i else ""}"></i>' for k in range(len(order)))
    nxt = (f'Next · <b>{esc(PARTS[order[i + 1]])}</b>' if i + 1 < len(order)
           else f'Full brief · <b>{SITE_LABEL}</b>')
    return (f'<div class="nav"><span class="pos">{i + 1:02d} / {len(order):02d}</span>'
            f'<div class="bar">{bars}</div><span class="next">{nxt}</span></div>')


def section_slide(brief: dict, order: list[str], part: str, label: str, items: list[dict],
                  total: int, note: str, drop: tuple[str, ...] = ()) -> str:
    shown = items[:ROWS]
    rule = SIGNIFICANT.get("sec" if part == "sec_more" else part)
    marked = [significant(part, it) for it in shown]
    legend = f'<span class="lg"><i></i>{esc(rule[1])}</span>' if rule and any(marked) else ""
    rows = []
    for n, (it, hot) in enumerate(zip(shown, marked)):
        org, what, cond, right = fields(part, it, drop)
        name = f'{esc(org)} <span>· {esc(what)}</span>' if org else esc(what)
        tg = "".join(f'<em class="tg">{esc(t)}</em>' for t in tags(part, it))
        rows.append(f'<div class="row{" hot" if hot else ""}"><span class="n">{n + 1:02d}</span>'
                    f'<div><div class="o" style="font-size:{name_size(f"{org} · {what}")}px">{name}{tg}</div>'
                    f'{"<div class=s>" + esc(cond) + "</div>" if cond else ""}</div>'
                    f'<span class="r">{esc(right)}</span></div>')
    return f"""<!doctype html><html><head><meta charset="utf-8">{FONTS}<style>{SLIDE_CSS}
body{{display:grid;grid-template-columns:640px 1fr}}
.L{{background-color:{AUB};{grid_aubergine(36)}color:{IVORY};padding:56px 56px 48px;display:flex;flex-direction:column}}
.num{{font:600 {numeral_size(total, 540)}px/.8 Jost;letter-spacing:-.05em;margin-top:auto}}
.R{{{grid_paper(36)}padding:56px 72px 44px 76px;display:flex;flex-direction:column;min-width:0}}
h2{{font:600 46px/1.1 Jost;white-space:nowrap;display:flex;align-items:baseline;gap:22px;padding-bottom:18px;
  border-bottom:3px solid {INK}}}
h2 small{{font:400 32px 'IBM Plex Sans';color:{MUTED}}}
h2 .lg{{margin-left:auto;font:500 26px 'IBM Plex Sans';color:{INK};display:flex;align-items:center;gap:12px}}
h2 .lg i{{width:22px;height:22px;background:{VER}}}
.rows{{flex:1;display:flex;flex-direction:column;margin-bottom:20px}}
.row{{flex:1;display:grid;grid-template-columns:70px minmax(0,1fr) auto;align-items:center;column-gap:22px;
  border-bottom:1.5px solid {HAIR};max-height:240px;position:relative}}
.row .n{{font:500 28px 'IBM Plex Mono';color:{MUTED}}}
.row .o{{font-family:Jost;font-weight:600;line-height:1.08;display:-webkit-box;-webkit-line-clamp:2;
  -webkit-box-orient:vertical;overflow:hidden}}
.row .o span{{font-weight:500}}
.row .o .tg{{font:500 22px/1 'IBM Plex Mono';font-style:normal;color:{IVORY};background:{AUB};padding:5px 9px 4px;
  margin-left:16px;vertical-align:.35em;text-transform:uppercase;letter-spacing:.02em;white-space:nowrap}}
.row .s{{font:400 33px/1.25 'IBM Plex Sans';color:{MUTED};margin-top:8px;display:-webkit-box;
  -webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}}
.row .r{{font:500 38px 'IBM Plex Mono';text-align:right;white-space:nowrap}}
.row.hot .n,.row.hot .r{{color:{VER_TEXT}}}
.row.hot::before{{content:"";position:absolute;left:-40px;top:22%;bottom:22%;width:8px;background:{VER}}}
</style></head><body>
<div class="L">{wordmark(42, "w-" + part)}<div class="when">{esc(wb.week_label(brief))}</div>
<div class="num">{total:,}</div><div class="lab">{esc(label)}</div><div class="url">{SITE_LABEL}</div></div>
<div class="R"><h2>{esc(scope(len(shown), total))}<small>{esc(note)}</small>{legend}</h2>
<div class="rows">{''.join(rows)}</div>{_nav(order, part)}</div>
</body></html>"""


def opening_slide(brief: dict, order: list[str]) -> str:
    """The week at a glance, all aubergine so it stands apart from the section slides."""
    picks = []
    for tag, part, item in highlights(brief):
        org, what, _, right = fields(part, item)
        picks.append(f'<li><i>{esc(tag)}</i><span class="o">{esc(org)} <em>· {esc(what)}</em></span>'
                     f'<span class="r">{esc(right)}</span></li>')
    total = week_total(brief)
    return f"""<!doctype html><html><head><meta charset="utf-8">{FONTS}<style>{SLIDE_CSS}
body{{background-color:{AUB};{grid_aubergine(36)}color:{IVORY};display:grid;grid-template-columns:640px 1fr;
  padding:56px 72px 44px 56px;column-gap:80px}}
.L{{display:flex;flex-direction:column}}
.num{{font:600 {numeral_size(total, 560)}px/.8 Jost;letter-spacing:-.05em;margin-top:auto}}
.R{{display:flex;flex-direction:column;min-width:0}}
.dup{{font:500 24px/1.3 'IBM Plex Mono';color:{LIL_TEXT};margin:-14px 0 18px}}
.k{{display:grid;grid-template-columns:repeat(3,1fr);border-top:3px solid {IVORY}}}
.k div{{padding:18px 20px 18px 0;border-bottom:1.5px solid rgba(244,241,232,.35)}}
.k b{{display:block;font:600 150px/.9 Jost;letter-spacing:-.04em}}
.k span{{display:block;font-size:31px;line-height:1.2;color:{LIL_TEXT};margin-top:10px}}
.k .na b{{color:{LIL_TEXT}}}
ul{{list-style:none;flex:1;display:flex;flex-direction:column;justify-content:center;gap:6px}}
li{{display:grid;grid-template-columns:270px minmax(0,1fr) auto;column-gap:20px;align-items:baseline;padding:12px 0;
  border-bottom:1.5px solid rgba(244,241,232,.35)}}
li i{{font:500 22px 'IBM Plex Mono';white-space:nowrap;font-style:normal;color:{IVORY};background:{VER};
  padding:4px 10px;justify-self:start;text-transform:uppercase;letter-spacing:.02em}}
li .o{{font:600 38px/1.15 Jost;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}}
li .o em{{font-style:normal;font-weight:500;color:{LIL_TEXT}}}
li .r{{font:500 32px 'IBM Plex Mono'}}
.nav{{border-top-color:{IVORY}}} .nav .bar i{{background:rgba(244,241,232,.25)}} .nav .bar i.done{{background:{IVORY}}}
.nav .next{{color:{LIL_TEXT}}} .nav .next b{{color:{IVORY}}}
</style></head><body>
<div class="L">{wordmark(42, "w-week")}<div class="when">{esc(wb.week_label(brief))}</div>
<div class="num">{total:,}</div><div class="lab">biopharma records this week</div>{_dup(brief)}<div class="url">{SITE_LABEL}</div></div>
<div class="R"><div class="k">{_count_cells(brief)}</div><ul>{''.join(picks)}</ul>{_nav(order, "week")}</div>
</body></html>"""


def approvals_note(appr: list, all_prio: bool, prio: int) -> str:
    """The approvals slide's subtitle; says so when approvals reached FDA's records late."""
    note = "all under priority review" if all_prio else f"{prio} under priority review" if prio else "new drugs first"
    late = [i for i in appr if i.get("late")]
    if late:
        days = sorted({re.sub(r"^approved \d{4}-(\d\d)-(\d\d)$", r"\1-\2", f) for i in late
                       for f in i.get("facts", []) if f.startswith("approved ")})
        span = ""
        if days:
            fmt = lambda md: f"{wb.date(2000, int(md[:2]), int(md[3:])):%b} {int(md[3:])}"  # noqa: E731
            span = fmt(days[0]) if len(days) == 1 else f"{fmt(days[0])}–{int(days[-1][3:])}" \
                if days[0][:2] == days[-1][:2] else f"{fmt(days[0])}–{fmt(days[-1])}"
        who = "all" if len(late) == len(appr) else f"{len(late)}"
        note = f"{who} approved {span}, published by FDA after the last issue" if span else note
    return note


def slides(brief: dict) -> list[tuple[str, str]]:
    """[(part, html)] for the video and PDF: the opening slide, then one slide for each
    section that has records this week (an unavailable or empty section gets none)."""
    secs = wb.with_all_sections(brief)["sections"]
    items = lambda k: secs[k].get("items", []) if _ok(secs[k]) else []  # noqa: E731
    total = lambda k: secs[k].get("total", 0)  # noqa: E731
    sec = items("sec")
    ma = [i for i in sec if (i.get("key") or {}).get("extra") == "M&A"]
    more = [i for i in sec if (i.get("key") or {}).get("extra") != "M&A"]
    appr = items("approvals")
    prio = sum(1 for i in appr if (i.get("key") or {}).get("extra") == "priority review")
    all_prio = bool(appr) and prio == total("approvals")
    plan = [
        ("new_trials", "New Phase 3 trials", items("new_trials"), total("new_trials"), "by enrolment", ()),
        ("results", "Phase 3 results posted", items("results"), total("results"), "by enrolment", ()),
        ("stopped", "Phase 3 trials stopped", items("stopped"), total("stopped"),
         "by enrolment, with the stated reason", ()),
        ("approvals", "FDA approvals", appr, total("approvals"),
         approvals_note(appr, all_prio, prio),
         ("priority review",) if all_prio else ()),
        ("sec", "SEC: M&A filings", ma, len(ma), "largest companies first · ticker · public float", ()),
        ("sec_more", "Licensing, IPOs & other SEC filings", more, len(more),
         "licensing and IPOs first · ticker · float", ()),
    ]
    plan = [p for p in plan if p[2]]
    order = ["week"] + [p[0] for p in plan]
    return [("week", opening_slide(brief, order))] + [
        (part, section_slide(brief, order, part, label, its, tot, note, drop))
        for part, label, its, tot, note, drop in plan]


# ------------------------------------------------- share images (1200x630, 1080x1350)

SIZES = {"card": (1200, 630), "post": (1080, 1350)}


def _dup(brief: dict) -> str:
    note = overlap_note(brief)
    return f'<div class="dup">{esc(note)}</div>' if note else ""


def card_html(brief: dict, kind: str = "card") -> str:
    """The link-preview card ("card") or the portrait post image ("post")."""
    w, h = SIZES[kind]
    post = kind == "post"
    picks = []
    for tag, part, item in highlights(brief, approvals=2 if post else 1):
        org, what, _, right = fields(part, item)
        picks.append(f'<li><span class="t">{esc(tag)}</span><span class="o">{esc(org)} <i>· {esc(what)}</i></span>'
                     f'<span class="r">{esc(right)}</span></li>')
    total = week_total(brief)
    head = (f'{wordmark(36 if post else 27, "w-" + kind)}'
            f'<div class="num">{total:,}</div><div class="lab">biopharma records this week</div>'
            + (f'<div class="when">{esc(wb.week_label(brief))}'
               + (f'<br><span class="dupi">{esc(overlap_note(brief))}</span>' if overlap_note(brief) else "")
               + '</div>' if post else
               f'<div class="when">{esc(wb.week_label(brief))}</div>{_dup(brief)}<div class="url">{SITE_LABEL}</div>'))
    if post:
        layout = f"""body{{display:flex;flex-direction:column}}
.L{{background-color:{AUB};{grid_aubergine(27)}color:{IVORY};padding:48px 56px 40px;display:grid;
  grid-template-columns:auto 1fr;grid-template-rows:auto 1fr auto;column-gap:40px;height:520px}}
.L .wm{{grid-column:1/3}}
.num{{grid-row:2/4;align-self:end;font:600 {numeral_size(total, 470, 330)}px/.8 Jost;letter-spacing:-.05em}}
.lab{{grid-column:2;grid-row:2;align-self:end;font:600 58px/1.05 Jost;letter-spacing:-.015em}}
.when{{grid-column:2;grid-row:3;margin-top:16px;font:500 28px 'IBM Plex Mono';color:{LIL_TEXT}}}
.dupi{{display:inline-block;margin-top:8px;font-size:21px}}
.R{{{grid_paper(27)}flex:1;padding:40px 56px 36px 64px;display:flex;flex-direction:column}}
.g b{{font-size:104px}} .g span{{font-size:24px}} .g div{{padding:14px 10px 16px 0}}
ul{{margin-top:10px}} li{{grid-template-columns:200px minmax(0,1fr) auto;padding:16px 0}}
li .t{{font-size:18px}} li .o{{font-size:31px;white-space:normal;display:-webkit-box;-webkit-line-clamp:2;
  -webkit-box-orient:vertical}} li .o i{{font-size:27px}} li .r{{font-size:24px}}
.foot{{font-size:20px}}"""
    else:
        layout = f"""body{{display:grid;grid-template-columns:370px 1fr}}
.L{{background-color:{AUB};{grid_aubergine(22)}color:{IVORY};padding:32px 32px 28px;display:flex;flex-direction:column}}
.num{{font:600 {numeral_size(total, 300, 230)}px/.8 Jost;letter-spacing:-.05em;margin-top:auto}}
.lab{{font:600 40px/1.05 Jost;letter-spacing:-.015em;margin-top:14px}}
.when{{margin:16px 0 auto;font:500 21px 'IBM Plex Mono';color:{LIL_TEXT}}}
.when:has(+ .dup){{margin-bottom:0}} .dup{{margin:10px 0 auto;font:500 17px/1.3 'IBM Plex Mono';color:{LIL_TEXT}}}
.R{{{grid_paper(22)}padding:30px 34px 22px 40px;display:flex;flex-direction:column;min-width:0}}
.g b{{font-size:72px}} .g span{{font-size:17px}} .g div{{padding:10px 8px 10px 0}}
li{{grid-template-columns:150px minmax(0,1fr) auto}}
li .t{{font-size:13px}} li .o{{font-size:23px;white-space:nowrap;text-overflow:ellipsis}} li .o i{{font-size:20px}}
li .r{{font-size:18px}} .foot{{font-size:15px}}
.url{{font:500 16px 'IBM Plex Mono'}}"""
    return f"""<!doctype html><html><head><meta charset="utf-8">{FONTS}<style>
*{{margin:0;padding:0;box-sizing:border-box}}
html,body{{width:{w}px;height:{h}px;overflow:hidden}}
body{{font-family:"IBM Plex Sans",sans-serif;color:{INK};background:{PAPER}}}
.wm{{display:inline-flex;align-items:center;gap:.4em;font-family:Jost;font-weight:700;color:{IVORY};
  letter-spacing:-.015em;line-height:1}}
.g{{display:grid;grid-template-columns:repeat(3,1fr);border-top:3px solid {INK}}}
.g div{{border-bottom:1.5px solid {HAIR}}}
.g b{{display:block;font-family:Jost;font-weight:600;line-height:.95;letter-spacing:-.03em}}
.g span{{display:block;line-height:1.2;color:{MUTED};margin-top:4px}}
.g .na b{{color:{MUTED}}}
ul{{list-style:none;flex:1;display:flex;flex-direction:column}}
li{{flex:1;display:grid;column-gap:12px;align-items:center;border-bottom:1.5px solid {HAIR}}}
li .t{{font-family:'IBM Plex Mono';font-weight:500;color:{VER_TEXT};text-transform:uppercase}}
li .o{{font-family:Jost;font-weight:600;overflow:hidden}}
li .o i{{font-family:'IBM Plex Sans';font-weight:400;font-style:normal;color:{MUTED}}}
li .r{{font-family:'IBM Plex Mono';font-weight:500;white-space:nowrap}}
.foot{{margin-top:12px;font-family:'IBM Plex Mono';font-weight:500;color:{MUTED};line-height:1.45}}
.foot b{{color:{INK};font-weight:500}}
{layout}
</style></head><body>
<div class="L">{head}</div>
<div class="R"><div class="g">{_count_cells(brief)}</div><ul>{''.join(picks)}</ul>
<div class="foot">{"Every record linked: ClinicalTrials.gov · openFDA · SEC EDGAR<br><b>" + SITE_LABEL + "</b>" if post
else "Every item linked to its official record · ClinicalTrials.gov · openFDA · SEC EDGAR"}</div></div>
</body></html>"""


def site_card_html() -> str:
    """The site-wide 1200x630 preview image (docs/og.png), for links to the site
    itself rather than to one week: the mark, what the site does and where it reads from."""
    rows = [("Trials", "New Phase 3, results, stopped trials", "ClinicalTrials.gov"),
            ("FDA", "Approvals, Class I recalls, notices", "openFDA"),
            ("Deals", "M&A, licensing and IPO filings", "SEC EDGAR")]
    lis = "".join(f'<li><span class="t">{esc(t)}</span><span class="o">{esc(w)}</span>'
                  f'<span class="r">{esc(s)}</span></li>' for t, w, s in rows)
    return f"""<!doctype html><html><head><meta charset="utf-8">{FONTS}<style>
*{{margin:0;padding:0;box-sizing:border-box}}
html,body{{width:1200px;height:630px;overflow:hidden}}
body{{font-family:"IBM Plex Sans",sans-serif;color:{INK};background:{PAPER};display:grid;grid-template-columns:430px 1fr}}
.L{{background-color:{AUB};{grid_aubergine(22)}color:{IVORY};padding:40px 36px 32px;display:flex;flex-direction:column;align-items:flex-start}}
.L .m{{margin:auto 0}}
.wm{{font:700 40px/1 Jost;letter-spacing:-.015em}}
.when{{margin-top:12px;font:500 19px 'IBM Plex Mono';color:{LIL_TEXT}}}
.R{{{grid_paper(22)}padding:44px 48px 30px 54px;display:flex;flex-direction:column}}
h1{{font:600 52px/1.04 Jost;letter-spacing:-.02em}}
p{{margin-top:16px;font-size:22px;line-height:1.35;color:{MUTED}}}
ul{{list-style:none;margin-top:auto;border-top:3px solid {INK}}}
li{{display:grid;grid-template-columns:96px minmax(0,1fr) auto;column-gap:14px;align-items:baseline;padding:13px 0;
  border-bottom:1.5px solid {HAIR}}}
li .t{{font:500 15px 'IBM Plex Mono';color:{VER_TEXT};text-transform:uppercase}}
li .o{{font:600 21px Jost;white-space:nowrap}}
li .r{{font:500 16px 'IBM Plex Mono';color:{MUTED}}}
.foot{{margin-top:14px;display:flex;justify-content:space-between;white-space:nowrap;font:500 16px 'IBM Plex Mono';color:{MUTED}}}
.foot b{{color:{INK};font-weight:500}}
</style></head><body>
<div class="L"><div class="m">{brand.mark_svg(300, body=IVORY, hole=AUB, uid="og")}</div>
<div class="wm">OpenBioNews</div><div class="when">Every Monday · free · no login</div></div>
<div class="R"><h1>Biopharma competitors, tracked in official records</h1>
<p>Every item cited to its source, nothing made up.</p><ul>{lis}</ul>
<div class="foot"><span>Weekly brief · live feeds · MCP</span><b>{SITE_LABEL}</b></div></div>
</body></html>"""
