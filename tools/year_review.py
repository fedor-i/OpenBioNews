#!/usr/bin/env python3
"""The year in biopharma records: a holiday edition of the weekly brief.

Counts and lists for one calendar year (to a given day), each compared with the same
days of the year before, from the same public records as the weekly brief:

* ClinicalTrials.gov: industry Phase 3 trials registered, with results posted, and
  terminated (a recorded end date in the year);
* openFDA (Drugs@FDA): novel approvals, FDA's chemical "Type 1" on an original NDA or
  BLA (CDER only; vaccines and gene therapies are approved by CBER and aren't there);
* SEC EDGAR: biopharma companies that agreed to be bought, with the buyer and the
  deal's value as their own 8-Ks state them.

    python tools/year_review.py --year 2026 --end 2026-12-20           # collect, then render
    python tools/year_review.py --year 2026 --render-only              # pages from docs/brief/year/2026.json

Writes docs/brief/year/<year>.json, docs/brief/<year>.html (the review) and
docs/brief/<year>-edition.html (the newsletter edition, for the author).
"""
from __future__ import annotations

import argparse
import collections
import html
import json
import os
import re
import sys
import time
import urllib.parse
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import weekly_brief as wb  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "docs" / "brief"
CT_YEAR_FIELDS = ("NCTId,BriefTitle,LeadSponsorName,EnrollmentCount,OverallStatus,Condition,WhyStopped,"
                  "Acronym,InterventionName,StudyFirstPostDate,ResultsFirstPostDate,CompletionDate,LocationCountry")

# Therapy areas, by words in a trial's conditions and title; first match wins, so a
# trial of a heart drug in diabetics counts once. Rough by design, and the same rule
# for both years.
AREAS = [
    ("Obesity & metabolic", r"obes|overweight|weight|diabet|glyc|insulin|MASH|NASH|steatohep|lipid|cholester|"
                            r"hypertrigly"),
    ("Cancer", r"cancer|carcinom|tumou?r|lymphom|leuka?emi|myelom|melanom|sarcom|neoplas|glioblastom|NSCLC|"
               r"oncolog|metasta|myelodysplas"),
    ("Immunology & skin", r"psoria|atopic|dermatit|lupus|arthritis|crohn|colitis|bowel|hidradenit|urticari|"
                          r"alopecia|vitiligo|sj[öo]gren|spondyl|eczema|myasthen|asthma|COPD|eosinophil"),
    ("Heart & kidney", r"heart|cardi|hypertens|atrial|stroke|coronary|kidney|renal|IgA nephro|thrombo|vascular|"
                       r"aortic|amyloid"),
    ("Brain & nerves", r"alzheimer|parkinson|schizo|depress|bipolar|epilep|seizure|migraine|sclerosis|neuro|"
                       r"\bpain\b|dementia|autism|ADHD|insomnia|spinal muscular|\bALS\b"),
    ("Infection & vaccines", r"vaccin|infect|HIV|hepatitis|influenza|RSV|COVID|SARS|pneumococc|meningococc|"
                             r"bacteri|viral|virus|fung|malaria|tubercul|herpes|zoster|rabies"),
]
OBESITY = re.compile(r"obes|overweight", re.I)

# Why a Phase 3 was terminated, from the sponsor's stated reason.
STOP_BUCKETS = ["efficacy or futility", "business or sponsor decision", "safety", "enrolment", "other",
                "no reason given"]
_EFFICACY = re.compile(r"futil|efficacy|did not (?:meet|achieve|improve|show|demonstrate)|primary endpoint|"
                       r"lack of (?:benefit|effect)|no (?:clinical )?benefit|missed|fail(?:ed|s)? to|negative results|"
                       r"unlikely to (?:meet|demonstrate)|top-line results", re.I)
# Reasons a sponsor rules out ("not related to safety or efficacy concerns", "no safety
# concern", "recruitment was not stopped due to safety issues") don't count as stated.
_NOT_SAFETY = re.compile(r"(?:not (?:\w+ )?(?:related to|due to|driven by|based on|because of|a result of)|unrelated to|"
                         r"\bnor\b)[^.;]{0,40}?\b(?:safety|efficacy)"
                         r"(?:[^.;]{0,20}?\b(?:concerns?|issues?|reasons?|signals?|findings?)\b)?"
                         r"|\bno (?:new |unexpected )?(?:safety|efficacy) (?:concerns?|issues?|signals?)", re.I)
_NO_REASON = re.compile(r"^\s*(?:no longer looking for participants\.?)?\s*$", re.I)


def area(conditions: list[str], title: str) -> str:
    text = " ".join(conditions) + " " + title
    return next((name for name, pat in AREAS if re.search(pat, text, re.I)), "Other")


def stop_bucket(why: str) -> str:
    """"The study stopped due to futility" -> "efficacy or futility". Negated reasons
    ("not related to safety", "no safety concerns") don't count."""
    if _NO_REASON.match(why or ""):
        return "no reason given"
    plain = _NOT_SAFETY.sub(" ", why)
    if _EFFICACY.search(plain):
        return "efficacy or futility"
    if re.search(r"safety (?:concern|issue|signal|finding|reason|risk|event|data showed)s?|(?:due to|for|because of) "
                 r"(?:a )?safety|adverse|toxicit|benefit[- ](?:and[- ])?risk", plain, re.I):
        return "safety"
    if re.search(r"business|strateg|portfolio|commercial|priorit|sponsor(?:'s)? decision|company decision|"
                 r"funding|financial|development (?:was )?discontinued|cease further development|program", plain, re.I):
        return "business or sponsor decision"
    if re.search(r"enrol|recruit|accrual|number of patients", plain, re.I):
        return "enrolment"
    return "other"


def _n_word(n: int) -> str:
    return ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven"][n] if n < 8 else str(n)


def pct(now: int, before: int) -> str:
    """+22%, -19%; "" when there's nothing to compare with."""
    if not before:
        return ""
    return f"{(now - before) / before:+.0%}".replace("-", "−")


# --------------------------------------------------------------------------- #
# ClinicalTrials.gov
# --------------------------------------------------------------------------- #
def _ct_all(adv: str) -> list[dict]:
    studies, token = [], None
    while True:
        params = {"filter.advanced": adv, "fields": CT_YEAR_FIELDS, "pageSize": 1000}
        if token:
            params["pageToken"] = token
        page = wb.get_json(wb.CT_API, params=params)
        studies += page.get("studies", [])
        token = page.get("nextPageToken")
        if not token:
            return studies
        time.sleep(0.3)


def trial_record(study: dict) -> dict:
    ps = study.get("protocolSection", {})
    ident, status = ps.get("identificationModule", {}), ps.get("statusModule", {})
    nct, title = ident.get("nctId", ""), ident.get("briefTitle", "")
    sponsor = ps.get("sponsorCollaboratorsModule", {}).get("leadSponsor", {}).get("name", "")
    n = ps.get("designModule", {}).get("enrollmentInfo", {}).get("count") or 0
    conds = ps.get("conditionsModule", {}).get("conditions", []) or []
    drugs = [i.get("name", "") for i in ps.get("armsInterventionsModule", {}).get("interventions", []) or []]
    why = status.get("whyStopped") or ""
    facts = [sponsor] + ([f"{n:,} participants"] if n else []) + ([", ".join(conds[:2])] if conds else [])
    return {"title": title, "url": f"https://clinicaltrials.gov/study/{nct}", "cite": nct, "facts": facts,
            "key": {"org": wb.short_org(sponsor), "what": wb.trial_what(drugs, title) or ident.get("acronym", ""),
                    "cond": wb.key_cond(conds[0]) if conds else "", "acr": ident.get("acronym", "")},
            "n": n, "area": area(conds, title), "obesity": bool(OBESITY.search(" ".join(conds) + " " + title)),
            "first": status.get("studyFirstPostDateStruct", {}).get("date", ""),
            "results": status.get("resultsFirstPostDateStruct", {}).get("date", ""),
            "note": why, "stop": stop_bucket(why) if status.get("overallStatus") == "TERMINATED" else "",
            "countries": sorted({loc.get("country") for loc in ps.get("contactsLocationsModule", {}).get("locations", []) or []
                                 if loc.get("country")})}


def _main_drug(items: list[dict]) -> list:
    """[drug, how many of the items name it, how many of those were stopped for efficacy
    or futility]: the drug a sponsor's records share most (Novartis's terminated
    trials: pelacarsen, 4 of 9, all 4 for efficacy)."""
    words = collections.Counter(w for i in items for w in {x.lower() for x in re.findall(r"[A-Za-z][\w-]{4,}",
                                                                                          i["key"]["what"])})
    if not words:
        return ["", 0, 0]
    drug, n = words.most_common(1)[0]
    eff = sum(1 for i in items if drug in i["key"]["what"].lower() and i.get("stop") == "efficacy or futility")
    return [drug, n, eff]


def trials_summary(new: list[dict], new_prev: list[dict], results: list[dict], results_prev_total: int,
                   stopped: list[dict], stopped_prev: list[dict], top: int = 8) -> dict:
    def biggest(items, n=top):
        return [{k: v for k, v in it.items() if k not in ("area", "obesity", "stop", "countries")}
                for it in sorted(items, key=lambda i: -i["n"])[:n]]
    sponsors = collections.Counter(it["key"]["org"] for it in new)
    sponsors_prev = collections.Counter(it["key"]["org"] for it in new_prev)
    areas = collections.Counter(it["area"] for it in new)
    areas_prev = collections.Counter(it["area"] for it in new_prev)
    ob, ob_prev = [i for i in new if i["obesity"]], [i for i in new_prev if i["obesity"]]

    def sites(items):          # where the new trials will run, among those that list sites yet
        listed = [i for i in items if i.get("countries")]
        return {"listed": len(listed), "china_only": sum(set(i["countries"]) == {"China"} for i in listed),
                "us": sum("United States" in i["countries"] for i in listed),
                "china_sponsors": [[s, c] for s, c in collections.Counter(
                    i["key"]["org"] for i in listed if set(i["countries"]) == {"China"}).most_common(5)]}
    ob_sponsors = collections.Counter(it["key"]["org"] for it in ob)
    return {
        "new": {"total": len(new), "prev": len(new_prev), "sites": sites(new), "sites_prev": sites(new_prev),
                "by_month": dict(sorted(collections.Counter(i["first"][:7] for i in new).items())),
                "areas": [[a, areas[a], areas_prev[a]] for a, _ in AREAS + [("Other", "")]],
                "sponsors": [[s, c, sponsors_prev[s]] for s, c in sponsors.most_common(10)],
                "largest": biggest(new)},
        "results": {"total": len(results), "prev": results_prev_total, "largest": biggest(results)},
        "stopped": {"total": len(stopped), "prev": len(stopped_prev),
                    "reasons": [[b, sum(i["stop"] == b for i in stopped), sum(i["stop"] == b for i in stopped_prev)]
                                for b in STOP_BUCKETS],
                    "largest": biggest(stopped),
                    # the failures, not the paperwork: a study closed because its question was answered elsewhere
                    "largest_failed": biggest([i for i in stopped if i["stop"] in ("efficacy or futility", "no reason given")]),
                    "by_sponsor": [[s, c, *_main_drug([i for i in stopped if i["key"]["org"] == s])]
                                   for s, c in collections.Counter(i["key"]["org"] for i in stopped).most_common(5)]},
        "obesity": {"total": len(ob), "prev": len(ob_prev),
                    "participants": sum(i["n"] for i in ob), "participants_prev": sum(i["n"] for i in ob_prev),
                    "sponsors": [[s, c, collections.Counter(i["key"]["org"] for i in ob_prev)[s]]
                                 for s, c in ob_sponsors.most_common(6)],
                    "largest": biggest(ob, 5)},
    }


def collect_trials(year: int, end: date) -> dict:
    p3, span = wb.INDUSTRY_P3, lambda y: f"RANGE[{y}-01-01,{y}-{end:%m-%d}]"
    get = lambda adv: [trial_record(s) for s in _ct_all(adv)]  # noqa: E731
    new, new_prev = get(f"{p3} AND AREA[StudyFirstPostDate]{span(year)}"), get(f"{p3} AND AREA[StudyFirstPostDate]{span(year - 1)}")
    results = get(f"{p3} AND AREA[ResultsFirstPostDate]{span(year)}")
    prev = wb.get_json(wb.CT_API, params={"filter.advanced": f"{p3} AND AREA[ResultsFirstPostDate]{span(year - 1)}",
                                          "fields": "NCTId", "pageSize": 1, "countTotal": "true"})
    term = lambda y: get(f"{p3} AND AREA[OverallStatus]TERMINATED AND AREA[CompletionDate]{span(y)}")  # noqa: E731
    out = trials_summary(new, new_prev, results, int(prev.get("totalCount") or 0), term(year), term(year - 1))
    # Results are due about a year after a trial's primary completion: how many completed the
    # years before (by today's records) shows how many results there were to post.
    count = lambda adv: int(wb.get_json(wb.CT_API, params={"filter.advanced": adv, "countTotal": "true",  # noqa: E731
                                                            "pageSize": 1, "fields": "NCTId"}).get("totalCount") or 0)
    out["results"]["completed"] = {str(y): count(f"{p3} AND AREA[OverallStatus]COMPLETED AND "
                                                 f"AREA[PrimaryCompletionDate]RANGE[{y}-01-01,{y}-12-31]")
                                   for y in (year - 3, year - 2, year - 1)}
    return out


# --------------------------------------------------------------------------- #
# openFDA
# --------------------------------------------------------------------------- #
def _fda_all(year: int, end: date) -> list[dict]:
    out, skip = [], 0
    s8, e8 = f"{year}0101", f"{year}{end:%m%d}"
    search = (f'submissions.submission_type:"ORIG"+AND+submissions.submission_status:"AP"'
              f"+AND+submissions.submission_status_date:[{s8}+TO+{e8}]")
    while True:
        page = wb.get_json(wb.APPROVALS_API, raw_query=f"search={search}&limit=1000&skip={skip}", not_found_ok=True)
        out += page.get("results", []) or []
        total = ((page.get("meta") or {}).get("results") or {}).get("total", 0)
        skip += 1000
        if skip >= total or not page.get("results"):
            return out
        time.sleep(0.5)


def novel_approvals(apps: list[dict], year: int, end: date, type1_only: bool = True) -> list[dict]:
    """Original NDAs and BLAs FDA classed "Type 1" (a new molecular entity), approved in
    the span; one per active ingredient (giredestrant came as two NDAs, two salts)."""
    s8, e8 = f"{year}0101", f"{year}{end:%m%d}"
    rows, seen = [], set()
    for app in apps:
        appno = app.get("application_number", "")
        if not appno.startswith(("NDA", "BLA")):
            continue
        orig = [s for s in app.get("submissions", []) or [] if s.get("submission_type") == "ORIG"
                and s.get("submission_status") == "AP" and s8 <= s.get("submission_status_date", "") <= e8]
        if not orig or (type1_only and (orig[0].get("submission_class_code") or "").upper() != "TYPE 1"):
            continue
        sub, of = orig[0], app.get("openfda", {}) or {}
        product = (app.get("products") or [{}])[0]
        brand = (of.get("brand_name") or [product.get("brand_name") or appno])[0]
        generic = ((of.get("generic_name") or [""])[0] or
                   ", ".join(a.get("name", "") for a in product.get("active_ingredients", []) or [])).lower()
        d = sub["submission_status_date"]
        rows.append({"title": brand.title() if brand.isupper() else brand, "url": wb.daf_url(appno),
                     "source_url": wb._appl_url(appno), "cite": appno,
                     "facts": [app.get("sponsor_name", "").title(), generic,
                               *(["priority review"] if (sub.get("review_priority") or "").upper() == "PRIORITY" else []),
                               *(["orphan drug"] if any(p.get("code") == "Orphan" for p in sub.get("submission_property_type") or []) else []),
                               f"approved {d[:4]}-{d[4:6]}-{d[6:]}"],
                     "key": {"org": wb.short_org(app.get("sponsor_name", "").title()), "what": brand.title() if brand.isupper() else brand,
                             "cond": generic},
                     "date": f"{d[:4]}-{d[4:6]}-{d[6:]}"})
    rows.sort(key=lambda r: r["date"])
    out = []
    for r in rows:
        base = re.sub(r"\s+(?:tartrate|hydrochloride|mesylate|sodium|potassium)$", "", r["key"]["cond"])
        if base in seen:
            continue
        seen.add(base)
        out.append(r)
    return out


NOVEL_PAGE = "https://www.fda.gov/drugs/novel-drug-approvals-fda/novel-drug-approvals-{year}"


def official_novel(year: int, end: date) -> list[dict]:
    """FDA's own list of the year's novel drug approvals (CDER), to the given day:
    [{"brand", "ingredient", "date", "use"}]. FDA decides what counts as novel; openFDA's
    "Type 1" code misses some (a new molecule approved in a combination, Idvynso)."""
    import urllib.request  # noqa: PLC0415
    req = urllib.request.Request(NOVEL_PAGE.format(year=year), headers={"User-Agent": "Mozilla/5.0 OpenBioNews"})
    page = urllib.request.urlopen(req, timeout=60).read().decode("utf-8", "ignore")
    out = []
    for row in re.findall(r"<tr>(.*?)</tr>", page, re.S):
        cells = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", c))).strip()
                 for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
        m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", " ".join(cells))
        if len(cells) >= 4 and m:
            d = f"{m.group(3)}-{int(m.group(1)):02d}-{int(m.group(2)):02d}"
            if d[:4] == str(year) and d[5:] <= f"{end:%m-%d}":
                out.append({"brand": cells[1], "ingredient": cells[2], "date": d, "use": cells[4] if len(cells) > 4 else ""})
    return sorted(out, key=lambda r: r["date"])


def merge_official(official: list[dict], rows: list[dict], year: int) -> list[dict]:
    """FDA's list, each drug with its openFDA record (sponsor, review, links) where
    openFDA has it yet; otherwise linked to FDA's list."""
    by_brand = {}
    for r in rows:
        by_brand.setdefault(r["title"].upper().split()[0] if r["title"] else "", r)
    out = []
    for o in official:
        r = by_brand.get(o["brand"].upper().split()[0])
        if r:
            out.append({**r, "use": o["use"]})
        else:
            out.append({"title": o["brand"], "url": NOVEL_PAGE.format(year=year), "cite": "FDA novel approvals",
                        "facts": [o["ingredient"], f"approved {o['date']}"], "date": o["date"], "use": o["use"],
                        "key": {"org": "", "what": o["brand"], "cond": o["ingredient"].lower()}})
    return out


def collect_approvals(year: int, end: date) -> dict:
    apps = _fda_all(year, end)
    now = merge_official(official_novel(year, end), novel_approvals(apps, year, end, type1_only=False), year)
    prev = official_novel(year - 1, end)
    for r in now:            # how established the sponsor is (applications at FDA): the edition leads with known names
        r["sponsor_apps"] = wb._sponsor_apps(r["facts"][0].upper()) if r.get("source_url") else 0
    known = [r for r in now if r.get("source_url")]
    return {"total": len(now), "prev": len(prev), "source": NOVEL_PAGE.format(year=year),
            "in_openfda": len(known),
            "priority": sum("priority review" in r["facts"] for r in known),
            "orphan": sum("orphan drug" in r["facts"] for r in known),
            "by_month": dict(sorted(collections.Counter(r["date"][:7] for r in now).items())),
            "items": now}


# --------------------------------------------------------------------------- #
# SEC EDGAR
# --------------------------------------------------------------------------- #
DEAL_SEARCHES = ['"Agreement and Plan of Merger" "per share in cash"',
                 '"Agreement and Plan of Merger" "in cash, without interest"',
                 '"Agreement and Plan of Merger" "tender offer"',
                 '"Agreement and Plan of Merger" "contingent value right"',
                 '"completion of acquisition or disposition of assets" "Merger Sub"']


def deal_value(text: str) -> float:
    """"$10.1B" -> 10.1e9; 0 when there's no number."""
    m = re.search(r"\$\s*([\d.,]+)\s*(B|M|billion|million)?", text or "", re.I)
    if not m:
        return 0.0
    v = float(m.group(1).replace(",", ""))
    return v * (1e9 if (m.group(2) or "").lower().startswith("b") else 1e6 if m.group(2) else 1)


def clean_buyer(by: str) -> str:
    """"the Company, Chiesi Farmaceutici S.p.A." -> "Chiesi Farmaceutici S.p.A."."""
    by = re.sub(r"^(?:the\s+)?Company,\s*(?:and\s+)?", "", by.strip(), flags=re.I)
    return wb._buyer(by)


def deals_from_items(items: list[dict]) -> list[dict]:
    """One row per company bought: the buyer, the value and per-share price as its
    filings state them, when it signed (first 8-K) and whether it closed (Item 2.01)."""
    by_co: dict[str, list[dict]] = collections.defaultdict(list)
    for it in items:
        t = it.get("terms_raw") or {}
        by = clean_buyer(t.get("by") or "")
        org = wb._org1(it)
        squash = lambda x: re.sub(r"\W", "", x.lower())  # noqa: E731 - "B OUNDLESS B IO" is Boundless Bio
        if not by or (org and squash(by).startswith(squash(org))):
            continue                                        # the filer is the buyer, or no buyer read
        by_co[it["facts"][0]].append({**it, "_by": by})
    rows = []
    for company, its in by_co.items():
        filed = lambda i: next((f[6:] for f in i["facts"] if f.startswith("filed ")), "")  # noqa: E731
        its.sort(key=filed)
        closed = next((i for i in its if "2.01" in i["facts"][1]), None)
        terms = {}
        for i in its:                                       # the signing filing's terms first, then the rest
            terms = {**(i.get("terms_raw") or {}), **terms}
        value = deal_value(terms.get("value", ""))
        main = its[0]
        rows.append({"title": f"{company}: {'acquired' if closed else 'to be acquired'} by {its[0]['_by']}",
                     "url": main["url"], "cite": main["cite"], "facts": [company, *main["facts"][1:]],
                     "key": {"org": wb.short_org(company), "what": its[0]["_by"], "acr": main["key"].get("acr", "")},
                     "by": its[0]["_by"], "value": terms.get("value", ""), "usd": value,
                     "per_share": terms.get("per_share", ""), "signed": filed(main),
                     "closed": filed(closed) if closed else "", "closed_url": closed["url"] if closed else ""})
    rows.sort(key=lambda r: -r["usd"])
    return rows


def collect_deals(year: int, end: date, ua: str) -> dict:
    hits: dict[str, dict] = {}
    for q in DEAL_SEARCHES:
        for s, e in [(f"{year}-01-01", f"{year}-04-30"), (f"{year}-05-01", f"{year}-08-31"),
                     (f"{year}-09-01", str(end))]:
            try:
                found = wb._efts({"q": q, "forms": "8-K", "dateRange": "custom", "startdt": s, "enddt": e}, ua)
            except wb.HTTPJSONError:
                continue
            for h in found:
                hits.setdefault((h.get("_id") or "").partition(":")[0], h)
            time.sleep(0.5)
    items = wb.parse_sec_hits(list(hits.values()), "deal", {})
    for it in items:
        it["terms_raw"] = wb.acquisition_terms(it, ua)
        it.pop("cik", None)
    rows = deals_from_items(items)
    return {"total": len(rows), "billion": sum(r["usd"] >= 1e9 for r in rows), "items": rows}


# --------------------------------------------------------------------------- #
# AI and new approach methodologies (NAMs): what the records show
# --------------------------------------------------------------------------- #
FR_API = "https://www.federalregister.gov/api/v1/documents.json"
AI_TERMS = ['"artificial intelligence"', '"machine learning"', '"super intelligence"']
NAM_TERMS = ['"new approach methodologies"', '"nonclinical testing terminology"', '"streamlined nonclinical"']
# FDA documents that are about AI or NAMs (not ones that only mention them in passing,
# such as a device classification listing animal testing among its special controls).
AI_TITLE = re.compile(r"\bAI\b|AI-Enabled|Artificial Intelligence|Machine Learning|Super Intelligence|\bSI\b", re.I)
NAM_TITLE = re.compile(r"New Approach Methodolog|Nonclinical Testing Terminology|Streamlined Nonclinical", re.I)
# Drug developers built on AI as their core platform, as they describe themselves: the
# list is ours and is stated on the page.
AI_FIRST = ["Insilico", "Recursion", "Isomorphic", "Iambic", "Schrodinger", "Relay Therapeutics", "BenevolentAI",
            "XtalPi", "Absci", "Generate Biomedicines", "insitro", "Exscientia", "Valo Health", "Verge Genomics",
            "Formation Bio", "Enveda", "BigHat", "Chai Discovery", "Xaira"]
AI_DEVICES = "https://www.fda.gov/media/178541/download?attachment"     # FDA's AI (now "SI")-enabled device list, CSV
AI_DEVICES_PAGE = ("https://www.fda.gov/medical-devices/super-intelligence-enabled-medical-devices/"
                   "list-super-intelligence-enabled-medical-devices")


def _fr(params: list[tuple[str, str]]) -> dict:
    return wb.get_json(FR_API, raw_query=urllib.parse.urlencode(params))


def fda_documents(terms: list[str], year: int, end: date, title: re.Pattern | None = None) -> list[dict]:
    """FDA's Federal Register documents in the span that mention any of ``terms``; with
    ``title``, only those whose title is about it. One row per document."""
    seen: dict[str, dict] = {}
    for term in terms:
        page = _fr([("conditions[agencies][]", "food-and-drug-administration"), ("conditions[term]", term),
                    ("conditions[publication_date][gte]", f"{year}-01-01"),
                    ("conditions[publication_date][lte]", f"{year}-{end:%m-%d}"), ("per_page", "200"),
                    ("order", "oldest"), *[("fields[]", f) for f in ("title", "type", "publication_date",
                                                                       "html_url", "document_number")]])
        for r in page.get("results", []) or []:
            seen.setdefault(r["document_number"], r)
        time.sleep(0.3)
    rows = sorted(seen.values(), key=lambda r: r["publication_date"])
    return [r for r in rows if not title or title.search(r["title"])]


def executive_orders(term: str, year: int) -> list[dict]:
    page = _fr([("conditions[presidential_document_type]", "executive_order"), ("conditions[term]", term),
                ("conditions[signing_date][gte]", f"{year}-01-01"), ("conditions[signing_date][lte]", f"{year}-12-31"),
                *[("fields[]", f) for f in ("title", "signing_date", "publication_date", "html_url",
                                              "executive_order_number", "document_number")]])
    return [r for r in page.get("results", []) or [] if re.search(term.strip('"'), r["title"], re.I)]


def ai_devices(year: int, end: date) -> dict:
    """FDA's list of AI-enabled devices, by final-decision date: this year to the list's
    latest decision, against the same months of the two years before."""
    import csv  # noqa: PLC0415
    import io  # noqa: PLC0415
    import urllib.request  # noqa: PLC0415
    req = urllib.request.Request(AI_DEVICES, headers={"User-Agent": "Mozilla/5.0 OpenBioNews"})
    text = urllib.request.urlopen(req, timeout=60).read().decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text)))[1:]
    def iso(d):  # noqa: E306 - "09/30/2026" -> "2026-09-30"
        m, dd, yy = d.split("/")
        return f"{yy}-{int(m):02d}-{int(dd):02d}"
    dates = [(iso(r[0]), r[4] if len(r) > 4 else "") for r in rows if r and "/" in r[0]]
    latest = min(max(d for d, _ in dates), f"{year}-{end:%m-%d}")
    mmdd = latest[5:]
    count = lambda y: sum(1 for d, _ in dates if d[:4] == str(y) and d[5:] <= mmdd)  # noqa: E731
    panels = collections.Counter(p for d, p in dates if d[:4] == str(year) and d[5:] <= mmdd)
    return {"now": count(year), "prev": count(year - 1), "prev2": count(year - 2), "through": latest,
            "panels": panels.most_common(3), "url": AI_DEVICES_PAGE}


def _ct_count(adv: str, term: str | None = None) -> int:
    params = {"filter.advanced": adv, "countTotal": "true", "pageSize": 1, "fields": "NCTId"}
    if term:
        params["query.term"] = term
    return int(wb.get_json(wb.CT_API, params=params).get("totalCount") or 0)


def ai_trials(year: int, end: date) -> dict:
    span = lambda y: f"AREA[StudyFirstPostDate]RANGE[{y}-01-01,{y}-{end:%m-%d}]"  # noqa: E731
    term = '"artificial intelligence" OR "super intelligence" OR "machine learning" OR "deep learning"'
    out = {}
    for key, adv in (("all", "AREA[StudyType]INTERVENTIONAL"),
                     ("industry", "AREA[StudyType]INTERVENTIONAL AND AREA[LeadSponsorClass]INDUSTRY")):
        out[key] = [_ct_count(f"{adv} AND {span(year)}", term), _ct_count(f"{adv} AND {span(year - 1)}", term)]
        out[key + "_base"] = [_ct_count(f"{adv} AND {span(year)}"), _ct_count(f"{adv} AND {span(year - 1)}")]
    # Phase 3s from AI-first developers registered in the year, and all their new trials
    phase3, trials = [], {year: set(), year - 1: set()}
    for name in AI_FIRST:
        page = wb.get_json(wb.CT_API, params={"query.lead": name, "pageSize": 200, "fields": CT_YEAR_FIELDS + ",Phase",
                                              "filter.advanced": f"AREA[StudyFirstPostDate]RANGE[{year - 1}-01-01,"
                                                                 f"{year}-{end:%m-%d}]"})
        for st in page.get("studies", []) or []:
            rec = trial_record(st)
            y = int(rec["first"][:4])
            if rec["first"][5:] <= f"{end:%m-%d}":
                trials[y].add(rec["cite"])
            phases = st.get("protocolSection", {}).get("designModule", {}).get("phases") or []
            if "PHASE3" in phases and rec["first"][:4] == str(year) and rec["cite"] not in {p["cite"] for p in phase3}:
                phase3.append({k: v for k, v in rec.items() if k not in ("area", "obesity", "stop")})
        time.sleep(0.3)
    out["ai_first"] = {"phase3": sorted(phase3, key=lambda r: r["first"]),
                       "trials": [len(trials[year]), len(trials[year - 1])], "list": AI_FIRST}
    return out


def ai_companies(year: int, end: date, ua: str) -> dict:
    """Biopharma companies (SIC 2834-2836) whose 10-K mentions each phrase, this year and last."""
    def cos(q, y):
        out = set()
        for m in range(1, 13):
            s, e = f"{y}-{m:02d}-01", (date(y, m + 1, 1) if m < 12 else date(y + 1, 1, 1)).toordinal() - 1
            e = min(date.fromordinal(e), date(y, end.month, end.day))
            if date.fromisoformat(s) > e:
                break
            hits = None
            for attempt in range(3):          # EDGAR's search answers a heavy query with a 500 now and then
                try:
                    hits = wb._efts({"q": q, "forms": "10-K", "dateRange": "custom", "startdt": s, "enddt": str(e)}, ua)
                    break
                except wb.HTTPJSONError:
                    time.sleep(10 * (attempt + 1))
            if hits is None:
                raise RuntimeError(f"EDGAR search failed for {q} {s}")
            for h in hits:
                src = h.get("_source") or {}
                if wb.BIOPHARMA_SICS & set(map(str, src.get("sics") or [])):
                    out.add((src.get("ciks") or [""])[0])
            time.sleep(0.3)
        return out
    res = {}
    for key, qs in (("ai", ('"artificial intelligence"', '"super intelligence"')),   # AI/SI: both names count
                    ("nam", ('"new approach methodologies"',)), ("base", ('"clinical trials"',))):
        res[key] = [len(set().union(*(cos(q, y) for q in qs))) for y in (year, year - 1)]
    return res


def collect_ai_nam(year: int, end: date, ua: str, sec: dict | None = None) -> dict:
    eo = executive_orders('"Super Intelligence"', year)
    return {"fda_ai": fda_documents(AI_TERMS, year, end, AI_TITLE),
            "fda_nam": fda_documents(NAM_TERMS, year, end, NAM_TITLE),
            "fda_nam_prev": fda_documents(NAM_TERMS, year - 1, date(year - 1, 12, 31), NAM_TITLE),
            "eo": eo, "devices": ai_devices(year, end), "trials": ai_trials(year, end),
            "sec": sec or ai_companies(year, end, ua)}


def _opens_with_licensing(adsh: str, cik: str, ua: str) -> bool:
    """The 8-K's Item 1.01 opens with a license or collaboration agreement (not an
    underwriting agreement or a loan whose exhibits mention one)."""
    idx = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{adsh.replace('-', '')}/{adsh}-index.htm"
    try:
        docs = wb.filing_docs(wb._fetch_text(idx, ua))
        time.sleep(0.12)
        text = wb._text(wb._fetch_text("https://www.sec.gov" + docs[0], ua)) if docs else ""
    except (OSError, ValueError):
        return False
    return wb.opening_type(text) == "licensing"


def collect_also(year: int, end: date, ua: str) -> dict:
    """IPOs that priced (a final 424B4 prospectus from a biopharma company with no annual or
    quarterly report before it: follow-on offerings excluded) and companies whose 8-K (Item
    1.01) opens with a license or collaboration deal, this year and last. The phrase search
    alone also counts offerings and loans whose exhibits mention a license (Dec 2026: 279
    filings matched, 93 opened with a licensing deal)."""
    import calendar  # noqa: PLC0415

    def months(y):
        for m in range(1, 13):
            last = calendar.monthrange(y, m)[1]
            e = min(last, end.day) if m == end.month else last
            if m > end.month:
                return
            yield f"{y}-{m:02d}-01", f"{y}-{m:02d}-{e:02d}"

    def search(q, form, s, e):
        for attempt in range(4):
            try:
                return wb._efts({"q": q, "forms": form, "dateRange": "custom", "startdt": s, "enddt": e}, ua)
            except wb.HTTPJSONError:
                time.sleep(15 * (attempt + 1))
        raise RuntimeError(f"EDGAR search failed: {q} {s}")

    out = {}
    for y in (year, year - 1):
        ipo, lic = {}, set()
        for s, e in months(y):
            for h in search('"initial public offering"', "424B4", s, e):
                src = h["_source"]
                if wb.BIOPHARMA_SICS & set(map(str, src.get("sics") or [])):
                    ipo.setdefault(src["ciks"][0], src["file_date"])
            for h in search('"license agreement"', "8-K", s, e):
                src = h["_source"]
                if (wb.BIOPHARMA_SICS & set(map(str, src.get("sics") or [])) and "1.01" in (src.get("items") or [])
                        and src["ciks"][0] not in lic and _opens_with_licensing(src["adsh"], src["ciks"][0], ua)):
                    lic.add(src["ciks"][0])
            time.sleep(0.3)
        firsts = []
        for cik, filed in ipo.items():
            sub = json.loads(wb._fetch_text(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json", ua))
            time.sleep(0.15)
            r = sub["filings"]["recent"]
            if not any(f in ("10-K", "10-Q", "20-F", "40-F") and d < filed for f, d in zip(r["form"], r["filingDate"])):
                firsts.append([filed, sub["name"]])
        out[y] = {"ipos": sorted(firsts), "licensing": len(lic)}
    return {"sec": also_summary(out[year], out[year - 1])}


def also_summary(now: dict, before: dict) -> dict:
    names = [n for _, n in now["ipos"]]
    ai_first = [n for n in names if any(a.lower() in n.lower() for a in AI_FIRST)]
    return {"ipo": [len(now["ipos"]), len(before["ipos"]), ai_first + [n for n in names if n not in ai_first]],
            "ipo_ai_first": ai_first, "ipo_list": now["ipos"], "licensing": [now["licensing"], before["licensing"]]}


# --------------------------------------------------------------------------- #
# The year's issues of the weekly brief
# --------------------------------------------------------------------------- #
def issues_summary(data_dir: Path, year: int) -> dict:
    weeks = [json.loads(f.read_text("utf-8")) for f in sorted(data_dir.glob(f"{year}-*.json"))]
    return {"count": len(weeks), "records": sum(wb.distinct_records(b) for b in weeks),
            "weeks": [{"end": b["end"], "label": wb.week_label(b), "records": wb.distinct_records(b)} for b in weeks]}


# --------------------------------------------------------------------------- #
# Rendering
# --------------------------------------------------------------------------- #
def _span(data: dict) -> str:
    e = date.fromisoformat(data["end"])
    return f"Jan 1–{e:%b} {e.day}, {data['year']}"


def headline_numbers(data: dict) -> list[tuple[str, str, str]]:
    """(number, what, compared with last year), the order the review shows them."""
    t, a, d = data["trials"], data["approvals"], data["deals"]
    prev = data["year"] - 1
    return [(f"{t['new']['total']:,}", "new industry Phase 3 trials", f"{t['new']['prev']:,} in {prev}"),
            (f"{t['results']['total']:,}", "Phase 3 trials posted results", f"{t['results']['prev']:,} in {prev}"),
            (f"{a['total']}", "novel drugs approved by FDA", f"{a['prev']} in {prev}"),
            (f"{t['stopped']['total']}", "Phase 3 trials terminated", f"{t['stopped']['prev']} in {prev}"),
            (f"{d['billion']}", "biopharma companies agreed to be bought for $1B or more",
             f"{d['prev']['billion']} in {prev}" if d.get("prev") else "")]


def _trial_li(it: dict, extra: str = "") -> str:
    esc = html.escape
    facts = " · ".join(esc(f) for f in it["facts"])
    return (f'<li><a href="{esc(it["url"])}"><strong>{esc(wb.key_line(it))}</strong></a>'
            f'<div class="facts">{facts} · {wb.cite_html(it)}{esc(extra)}</div></li>')


def _deal_li(r: dict) -> str:
    esc = html.escape
    terms = " · ".join(x for x in (r["value"] and f"{r['value']} deal" or "no total value stated", r["per_share"],
                                   f"announced {wb._md(r['signed'])}" if r["signed"] else "",
                                   f"closed {wb._md(r['closed'])}" if r["closed"] else "") if x)
    return (f'<li><a href="{esc(r["url"])}"><strong>{esc(r["key"]["org"])}, '
            f'{"acquired" if r["closed"] else "to be acquired"} by {esc(r["by"])}</strong></a>'
            f'<div class="facts">{esc(terms)} · {esc(r["cite"])}</div></li>')


def _vs(now: int, before: int, prev_year: int) -> str:
    return f"{now:,} ({before:,} in {prev_year}, {pct(now, before)})" if before else f"{now:,}"


def sections(data: dict) -> list[tuple[str, str, str, list[str], list[str]]]:
    """(id, heading, explanation, list items as HTML, the items the edition shows) for
    the review page and the newsletter edition."""
    esc, y, prev = html.escape, data["year"], data["year"] - 1
    t, a, d, ob = data["trials"], data["approvals"], data["deals"], data["trials"]["obesity"]
    out = []
    known = sorted(a["items"], key=lambda r: -r.get("sponsor_apps", 0))[:8]
    edition_picks = {"approvals": [_trial_li(it) for it in sorted(known, key=lambda r: r["date"])]}
    areas = [f"<li><strong>{esc(n)}</strong>: {_vs(c, p, prev)}</li>" for n, c, p in t["new"]["areas"] if n != "Other"]
    out.append(("areas", "Where the new Phase 3 trials went",
                f"Industry-sponsored Phase 3 trials first registered on ClinicalTrials.gov, {_span(data)}, "
                f"by therapy area (from the conditions and title; each trial counted once).", areas))
    out.append(("obesity", "Obesity",
                f"{ob['total']} new Phase 3 obesity trials ({ob['prev']} in {prev}), planning to enrol "
                f"{ob['participants']:,} people ({ob['participants_prev']:,} in {prev}). Most active sponsors:",
                [f"<li><strong>{esc(s)}</strong>: {c} ({p} in {prev})</li>" for s, c, p in ob["sponsors"]]
                + [_trial_li(it) for it in ob["largest"][:3]]
                + [_trial_li(it) for it in a["items"] if re.search(r"glipron|glutide|cagrilintide", it["key"]["cond"])]))
    out.append(("sponsors", "Busiest Phase 3 sponsors", f"New industry Phase 3 trials by lead sponsor, {y} vs {prev}.",
                [f"<li><strong>{esc(s)}</strong>: {c} ({p} in {prev})</li>" for s, c, p in t["new"]["sponsors"]]))
    out.append(("largest", "Largest new Phase 3 trials", "By planned enrolment.",
                [_trial_li(it) for it in t["new"]["largest"]]))
    out.append(("approvals", "FDA's novel approvals",
                f"{a['total']} novel drugs on FDA's own list ({a['prev']} in {prev}, same days); of the "
                f"{a.get('in_openfda', a['total'])} already in openFDA's records, {a['priority']} had priority review and "
                f"{a['orphan']} an orphan designation. CDER's list: vaccines and gene therapies (CBER) aren't on it.",
                [_trial_li(it) for it in a["items"]]))
    deals = [_deal_li(r) for r in d["items"] if r["usd"] >= 1e9]
    deals += [_deal_li(r) + "" for r in d.get("unstated", [])]
    before = d.get("closed_signed_before", [])
    out.append(("deals", "Biggest deals",
                f"US-listed biopharma companies that agreed in {y} to be bought for $1B or more upfront: "
                f"{d['billion']}, by the value their own 8-K filings state"
                + (f", plus {len(d.get('unstated', []))} whose filings state no total" if d.get("unstated") else "")
                + (f". Closed in {y} but agreed in {prev}: "
                   + "; ".join(f"{r['org']} ({r['by']}, {r['value']})" for r in before) if before else "") + "."
                + (f" Deal sizes, {deal_size_line(data)}" if deal_size_line(data) else ""),
                deals))
    reasons = [f"<li><strong>{esc(b)}</strong>: {c} ({p} in {prev})</li>" for b, c, p in t["stopped"]["reasons"] if c or p]
    out.append(("stopped", "Phase 3 trials terminated",
                f"{t['stopped']['total']} industry Phase 3 trials terminated with an end date in {y} "
                f"({t['stopped']['prev']} in {prev}), by the reason the sponsor gave"
                + (f"; most by one sponsor: {t['stopped']['by_sponsor'][0][0]}, {t['stopped']['by_sponsor'][0][1]}"
                   if t["stopped"].get("by_sponsor") else "") + ". The largest stopped for efficacy, futility or "
                "no stated reason:",
                reasons + [_trial_li(it, f" · {wb._short(it['note'], 140)}" if it.get("note") else "")
                           for it in t["stopped"].get("largest_failed", t["stopped"]["largest"])[:6]]))
    out.append(("results", "Largest Phase 3 results posted", f"{t['results']['total']} industry Phase 3 trials posted "
                f"results ({t['results']['prev']} in {prev}). The largest:",
                [_trial_li(it) for it in t["results"]["largest"][:6]]))
    a_items, n_items, a_what, n_what = ai_nam_lines(data)
    if a_items:
        out.insert(2, ("ai", "AI/SI", a_what, a_items))
        out.insert(3, ("nams", "New approach methodologies", n_what, n_items))
    pick = {"largest": 5, "deals": 8, "results": 4}
    full = []
    for sid, head, what, lis in out:
        if sid in edition_picks:
            ed = edition_picks[sid]
        elif sid == "stopped":
            ed = lis[:len(reasons)] + lis[len(reasons):len(reasons) + 4]
        else:
            ed = lis[:pick.get(sid, len(lis))]
        full.append((sid, head, what, lis, ed))
    return full


def fr_title(doc: dict) -> str:
    """A Federal Register title, short: the notice's subject ("...; Draft Guidance for Industry;
    Availability" -> the guidance's name), or a device rule's last part ("Medical Devices;
    Radiology Devices; Classification of the ..." -> "Classification of the ...")."""
    parts = [p.strip() for p in doc["title"].split(";")]
    if parts[0] == "Medical Devices" or parts[0].endswith(" Devices"):
        return parts[-1]
    return parts[0]


def _fr_li(doc: dict, note: str = "") -> str:
    esc = html.escape
    if doc.get("executive_order_number"):
        meta = (f"Executive Order {doc['executive_order_number']}, signed {wb._md(doc['signing_date'])} · "
                f"Federal Register, {wb._md(doc['publication_date'])}")
    else:
        meta = f"{doc.get('type', '')} · Federal Register, {wb._md(doc['publication_date'])}{note}"
    return (f'<li><a href="{esc(doc["html_url"])}"><strong>{esc(fr_title(doc))}</strong></a>'
            f'<div class="facts">{esc(meta)} · {esc(doc["document_number"])}</div></li>')


def _first_of_each(docs: list[dict]) -> list[dict]:
    """One row per subject: a comment-period extension, or a direct final rule's companion
    proposed rule, is the same item (the final rule is kept)."""
    order = sorted(docs, key=lambda d: (d["publication_date"], d.get("type") != "Rule"))
    seen, out = set(), []
    for d in order:
        k = fr_title(d)
        if k not in seen:
            seen.add(k)
            out.append(d)
    return out


def ai_nam_lines(data: dict) -> tuple[list[str], list[str], str, str]:
    """(AI/SI items, NAM items, AI explanation, NAM explanation) as HTML list items."""
    esc, ai, prev = html.escape, data.get("ai_nam") or {}, data["year"] - 1
    if not ai:
        return [], [], "", ""
    dev, tr, sec = ai["devices"], ai["trials"], ai.get("sec") or {}
    a_items = [_fr_li(e) for e in ai.get("eo", [])]
    a_items.append(f'<li><a href="{esc(dev["url"])}"><strong>{dev["now"]} AI/SI-enabled medical devices authorized</strong></a>'
                   f'<div class="facts">Jan 1–{esc(wb._md(dev["through"]))}, FDA\'s list ({dev["prev"]} in the same months of '
                   f'{prev}, {dev["prev2"]} in {prev - 1}); {dev["panels"][0][1]} in {esc(dev["panels"][0][0].lower())}</div></li>')
    a_items += [_fr_li(d) for d in _first_of_each(ai.get("fda_ai", []))]
    share = lambda n, base: f"{100 * n / base:.1f}%" if base else ""  # noqa: E731
    a_items.append(f'<li><strong>{tr["all"][0]:,} trials using AI/SI or machine learning registered</strong>'
                   f'<div class="facts">Interventional trials whose record mentions it: {share(tr["all"][0], tr["all_base"][0])} of all '
                   f'({tr["all"][1]:,}, {share(tr["all"][1], tr["all_base"][1])}, in {prev}); industry-sponsored '
                   f'{tr["industry"][0]} ({tr["industry"][1]})</div></li>')
    af = tr["ai_first"]
    a_items += [_trial_li(it, f" · registered {wb._md(it['first'])}") for it in af["phase3"]]
    if sec.get("ai") and sec.get("base"):
        a_items.append(f'<li><strong>{sec["ai"][0]} biopharma companies mention AI/SI in their annual report</strong>'
                       f'<div class="facts">{share(sec["ai"][0], sec["base"][0])} of those whose 10-K mentions clinical trials '
                       f'({sec["ai"][1]}, {share(sec["ai"][1], sec["base"][1])}, in {prev}); SEC EDGAR full-text search</div></li>')
    n_items = [_fr_li(d, " · direct final rule, with a proposed rule" if "Terminology" in d["title"] else "")
               for d in _first_of_each(ai.get("fda_nam", []))]
    if sec.get("nam"):
        n_items.append(f'<li><strong>{sec["nam"][0]} biopharma annual reports mention new approach methodologies</strong>'
                       f'<div class="facts">{sec["nam"][1]} in {prev}; 10-Ks, SEC EDGAR full-text search</div></li>')
    n_items += [_fr_li(d, " · the year before") for d in ai.get("fda_nam_prev", [])]
    a_what = (f"What the records show about AI, which the executive branch now calls Super Intelligence (SI), "
              f"{_span(data)}. Phase 3s registered in {data['year']} by AI-first developers ({len(af['list'])} companies built on AI, our list: "
              f"{', '.join(af['list'])}): {len(af['phase3'])}; their new trials of any phase: {af['trials'][0]} "
              f"({af['trials'][1]} in {prev}).")
    n_what = ("New approach methodologies (NAMs): non-animal methods such as cell and organ models and computer "
              "models. FDA's documents on them, and how many companies now mention them.")
    return a_items, n_items, a_what, n_what


def deal_sizes(items: list[dict]) -> dict:
    """How big the year's $1B+ buyouts were: how many, how many of $10B or more, the
    median and the total, by the value each filing states (Organon's is an enterprise
    value; the rest are equity values)."""
    usd = sorted((r["usd"] for r in items if r["usd"] >= 1e9), reverse=True)
    if not usd:
        return {"billion": 0}
    mid = len(usd) // 2
    median = usd[mid] if len(usd) % 2 else (usd[mid - 1] + usd[mid]) / 2
    return {"billion": len(usd), "ten": sum(u >= 10e9 for u in usd), "five": sum(u >= 5e9 for u in usd),
            "median": median, "total": sum(usd), "largest": usd[0]}


def deal_size_line(data: dict) -> str:
    d, y = data["deals"], data["year"]
    prev = d.get("prev")
    if not prev:
        return ""
    a, b = deal_sizes(d["items"]), deal_sizes(prev["items"])
    if not (a["billion"] and b["billion"]):
        return ""
    m = lambda v: wb.money(v).replace(".0B", "B")  # noqa: E731
    return (f"{y}: {a['billion']} deals of $1B or more, {a['ten']} of them $10B or more, median {m(a['median'])}, "
            f"together {m(a['total'])}. {y - 1}: {b['billion']}, {b['ten']} of $10B or more, median {m(b['median'])}, "
            f"together {m(b['total'])}; the largest was {prev['items'][0]['org']} ({prev['items'][0]['by']}, "
            f"{prev['items'][0]['value']}).")


def surprises(data: dict) -> list[dict]:
    """The year's least expected turns, each a fact from the data with its record:
    {"head", "detail", "url"}. Only the ones the data supports are returned."""
    t, d, prev = data["trials"], data["deals"], data["year"] - 1
    out = []
    ai = data.get("ai_nam") or {}
    for e in ai.get("eo", [])[:1]:
        dev = ai.get("devices") or {}
        out.append({"head": "The government renamed AI: it's “Super Intelligence” now",
                    "detail": f"Executive Order {e.get('executive_order_number', '')} ({wb._md(e['signing_date'])}) tells "
                              "federal agencies to use “Super Intelligence” and “SI” in place of “AI”"
                              + ("; FDA's AI-enabled device list is now the “List of Super Intelligence-Enabled "
                                 "Medical Devices”." if dev else "."), "url": e["html_url"]})
    nam = (ai.get("sec") or {}).get("nam")
    if nam and nam[1] and nam[0] >= 5 * nam[1]:
        out.append({"head": f"Annual reports citing NAMs went from {nam[1]} to {nam[0]}",
                    "detail": "Biopharma 10-Ks that mention new approach methodologies, the non-animal methods FDA "
                              "set out in a draft guidance in March; in September its rules swapped “animal” tests "
                              "for “nonclinical” ones.", "url": ""})
    deals = [r for r in d["items"] if r["usd"] >= 1e9]
    if len(deals) > 1 and deals[0]["usd"] >= 2.5 * deals[1]["usd"]:
        a, b = deals[0], deals[1]
        verb = "paid" if a.get("closed") else "agreed to pay"
        out.append({"head": f"One deal dwarfed the rest: {a['by']} {verb} {a['value'].split()[0]} for {a['key']['org']}",
                    "detail": f"{a['usd'] / b['usd']:.1f} times the year's next-biggest ({b['key']['org']}, "
                              f"{b['value'].replace(' (', ' ').rstrip(')')}); announced {wb._md(a['signed'])}.",
                    "url": a["url"]})
    ob = t["obesity"]
    new = [(s, c) for s, c, p in ob["sponsors"] if not p and c]
    down = [(s, c, p) for s, c, p in ob["sponsors"] if p and c < p]
    if new:
        names = ", ".join(s for s, _ in new[:-1]) + (" and " if len(new) > 1 else "") + new[-1][0]
        counts = ", ".join(str(c) for _, c in new[:-1]) + (" and " if len(new) > 1 else "") + str(new[-1][1])
        out.append({"head": f"{names} went from no obesity Phase 3s to {counts}",
                    "detail": (f"{down[0][0]}, the {prev} leader, registered fewer: {down[0][1]}, from {down[0][2]}."
                               if down and down[0][2] == max(p for _, _, p in ob["sponsors"]) else
                               f"{down[0][0]} registered fewer than in {prev}: {down[0][1]}, from {down[0][2]}."
                               if down else f"Obesity Phase 3s overall: {ob['total']}, from {ob['prev']}."),
                    "url": ""})
    quiet = next((it for it in t["stopped"].get("largest_failed", [])
                  if stop_bucket(it.get("note", "")) == "no reason given"), None)
    if quiet:
        out.append({"head": f"{quiet['key']['org']} ended a {quiet['n']:,}-patient Phase 3 of {quiet['key']['what'].lower()} "
                            f"without saying why",
                    "detail": f"In {quiet['key']['cond'].lower()}. The reason in the registry, in full: "
                              f"“{quiet['note'].strip() or 'none'}”",
                    "url": quiet["url"]})
    many = [row for row in t["stopped"].get("by_sponsor", []) if len(row) >= 5 and row[2] and row[3] >= 4]
    if many:
        import brief_slides as bs  # noqa: PLC0415
        parts = []
        for s, c, drug, n, eff in many[:2]:
            hit = next((it for it in t["stopped"].get("largest_failed", []) if drug in it["key"]["what"].lower()), None)
            if n == eff and hit and hit.get("note"):
                why = f", all {bs.short_reason('x: ' + hit['note'])}"
            elif eff:
                why = f", {eff} of them for efficacy or futility"
            else:
                why = ""
            lead = f"{n} {drug} Phase 3s" if n < c else f"{c} Phase 3s, every one with {drug}"
            parts.append(f"{s} ended {lead}{why}")
        names = " and ".join(row[0] for row in many[:2])
        out.append({"head": f"{names} ended the most Phase 3s, around one drug each" if len(parts) > 1
                    else parts[0], "detail": "; ".join(parts) + ".", "url": ""})
    fell = [(a, c, p) for a, c, p in t["new"]["areas"] if a != "Other" and c < p]
    if len(fell) == 1:
        a, c, p = fell[0]
        out.append({"head": f"{a} was the only area with fewer new Phase 3s",
                    "detail": f"{c}, from {p} in {prev}, while new Phase 3s overall rose {pct(t['new']['total'], t['new']['prev']).lstrip('+')}.",
                    "url": ""})
    return out[:6]


def _method() -> str:
    return ("<p class=\"what\">How these were counted: ClinicalTrials.gov industry-sponsored Phase 3 (Phase 2/3 "
            "included) by first-posted date, results first-posted date, and terminated trials by their recorded "
            "end date; FDA's own list of novel drug approvals (CDER), with each drug's openFDA record; SEC "
            "EDGAR full-text search of 8-K merger and scheme-of-arrangement filings by pharmaceutical, biological "
            "and diagnostic companies (SIC 2834-2836): cash buyouts only (all-stock mergers of equals left out), "
            "upfront value as the filing states it, the buyer and dates read from each filing and checked by hand, "
            "the year before the same way. AI/SI: FDA documents in the Federal Register about it, FDA's list of "
            "AI-enabled (now SI-enabled) devices by decision date, trial records that mention artificial or super "
            "intelligence or machine learning, and 10-Ks that mention either name; AI-first developers are our list, "
            "named on the page. NAMs: FDA documents about them and 10-Ks that mention them. Each count uses the same "
            "rule for both years. Records change: a trial can be registered late or its status updated.</p>")


def render_page(data: dict) -> str:
    esc, y = html.escape, data["year"]
    nums = "".join(f"<li><b>{esc(n)}</b> {esc(w)}" + (f" ({esc(c)})" if c else "") + "</li>"
                   for n, w, c in headline_numbers(data))
    import year_stories as ys  # noqa: PLC0415
    head, lede = ys.thesis(data)
    parts = [f'<a class="brand" href="{wb.SITE}"><img src="{wb.SITE}brand/favicon.svg" alt="">OpenBioNews</a>',
             f"<h1>{y} in biopharma records: {esc(head.lower())}</h1>",
             f'<p class="sub">{esc(_span(data))}, compared with the same days of {y - 1} · every item links to its '
             f'official record · <a href="./">the weekly brief</a></p>', f"<p>{esc(lede)}</p>",
             f'<ul class="stats">{nums}</ul>', ys.stories_html(data, "cards/")]
    extra = ys.also(data)
    if extra:
        parts.append('<section id="also"><h2>Also in the records</h2><ul>' + "".join(f"<li>{x}</li>" for x in extra)
                     + "</ul></section>")
    sur = surprises(data)
    if sur:
        lis = "".join(f'<li><strong>{esc(x["head"])}</strong>' + (f' <a href="{esc(x["url"])}">record</a>' if x["url"] else "")
                      + f'<div class="facts">{esc(x["detail"])}</div></li>' for x in sur)
        parts.append(f'<section id="surprises"><h2>{_n_word(len(sur))} surprises in the records</h2>'
                     f'<p class="what">What the year\'s records show that the trend lines didn\'t.</p><ol>{lis}</ol></section>')
    parts.append('<h2 style="margin-top:2rem">The full record</h2><p class="what">Every count and list behind the stories.</p>')
    for sid, head, what, lis, _ in sections(data):
        parts.append(f'<section id="{sid}"><h2>{esc(head)}</h2><p class="what">{esc(what)}</p>'
                     f'<{"ol" if sid in ("largest", "approvals", "deals", "results") else "ul"}>{"".join(lis)}'
                     f'</{"ol" if sid in ("largest", "approvals", "deals", "results") else "ul"}></section>')
    iss = data["issues"]
    weeks = "".join(f'<li><a href="{w["end"]}.html">{esc(w["label"])}</a>: {w["records"]} records</li>'
                    for w in iss["weeks"])
    parts.append(f'<section id="issues"><h2>This year in the weekly brief</h2><p class="what">{iss["count"]} '
                 f'issues, {iss["records"]:,} records.</p><ul>{weeks}</ul></section>')
    parts.append(_method())
    parts.append(f"<footer>Built from ClinicalTrials.gov, openFDA and SEC EDGAR on {esc(data['generated_at'][:10])}. "
                 f"Nothing here is editorialised; check the linked record before relying on an item. Not investment "
                 f'or medical advice. · <a href="{wb.SITE}">OpenBioNews</a> (free, open source){wb._subscribe_link()}</footer>')
    desc = "; ".join(f"{n} {w}" for n, w, _ in headline_numbers(data)[:4]) + ". Every item linked to its record."
    return wb._page(f"{y} in biopharma records", "".join(parts), f"{_span(data)}: {desc}",
                    url=f"{wb.SITE}brief/{y}.html", image=f"{wb.SITE}brief/cards/{y}.png")


def share_lines(data: dict) -> list[str]:
    """The post that shares the edition: the year's records in a few plain lines."""
    t, a, d, ob, prev = data["trials"], data["approvals"], data["deals"], data["trials"]["obesity"], data["year"] - 1
    lines = [f"Companies registered {t['new']['total']:,} new Phase 3 trials, {pct(t['new']['total'], t['new']['prev'])} "
             f"on {prev}. Obesity trials went from {ob['prev']} to {ob['total']}."]
    lines.append(f"FDA approved {a['total']} novel drugs ({a['prev']} in {prev}).")
    ai = data.get("ai_nam") or {}
    if ai.get("eo"):
        nam = (ai.get("sec") or {}).get("nam")
        lines.append("AI got a new official name, “Super Intelligence” (Executive Order "
                     f"{ai['eo'][0].get('executive_order_number', '')})"
                     + (f"; annual reports citing NAMs, the non-animal methods FDA backed this year, went from "
                        f"{nam[1]} to {nam[0]}." if nam else "."))
    top = next((r for r in d["items"] if r["usd"] >= 1e9), None)
    if top:
        prev_n = (d.get("prev") or {}).get("billion")
        lines.append(f"{d['billion']} biopharma companies agreed to be bought for $1B or more"
                     + (f" ({prev_n} in {prev})" if prev_n else "") + f"; the biggest, "
                     f"{top['key']['org']}, by {wb._buyer(top['by'])} ({top['value']}).")
    eff = next((c for b, c, _ in t["stopped"]["reasons"] if b == "efficacy or futility"), 0)
    eff_prev = next((p for b, _, p in t["stopped"]["reasons"] if b == "efficacy or futility"), 0)
    lines.append(f"{eff} Phase 3s were ended for efficacy or futility ({eff_prev} in {prev}).")
    return lines


def render_share(data: dict) -> str:
    """The post that shares the edition: the thesis, one line per part of it."""
    import year_stories as ys  # noqa: PLC0415
    t, a, d, ob, y = data["trials"], data["approvals"], data["deals"], data["trials"]["obesity"], data["year"]
    prev = y - 1
    eff = next(((c, p) for b, c, p in t["stopped"]["reasons"] if b == "efficacy or futility"), (0, 0))
    top = next((r for r in d["items"] if r["usd"] >= 1e9), None)
    prev_n = (d.get("prev") or {}).get("billion")
    lines = [f"{y} in biopharma records: {ys.thesis(data)[0].lower()}.",
             f"More bets: {t['new']['total']:,} new Phase 3 trials ({pct(t['new']['total'], t['new']['prev'])}), and "
             f"obesity trials went from {ob['prev']} to {ob['total']}. FDA approved {a['total']} novel drugs ({a['prev']})."]
    if top:
        ipo = ((data.get("also") or {}).get("sec") or {}).get("ipo")
        verb = "paid" if top.get("closed") else "agreed to pay"
        lines.append(f"Bigger checks: {d['billion']} buyouts of $1B or more" + (f" ({prev_n} in {prev})" if prev_n else "")
                     + f"; {top['by']} {verb} {top['value'].split()[0]} for {top['key']['org']}."
                     + (f" And {ipo[0]} biopharma IPOs priced ({ipo[1]})." if ipo else ""))
    lines.append(f"Fewer answers: Phase 3 results posted fell to {t['results']['total']} ({t['results']['prev']}), and "
                 f"{eff[0]} trials were ended for efficacy or futility ({eff[1]}).")
    ai = data.get("ai_nam") or {}
    if ai.get("eo"):
        p3 = len(ai["trials"]["ai_first"]["phase3"])
        lines.append(f"And AI was renamed “Super Intelligence” by executive order. In the trial records, AI-first "
                     f"developers registered {p3} Phase 3s.")
    return "\n\n".join(lines + ["Five stories, every number linked to its source:",
                                 "#biotech #pharma #FDA #clinicaltrials #yearinreview"])


def render_edition(data: dict, per_section: int = 5) -> str:
    esc, y = html.escape, data["year"]
    page_url = f"{wb.SITE}brief/{y}.html"
    nums = "".join(f"<li><strong>{esc(n)}</strong> {esc(w)}" + (f" ({esc(c)})" if c else "") + "</li>"
                   for n, w, c in headline_numbers(data))
    import year_stories as ys  # noqa: PLC0415
    head, lede = ys.thesis(data)
    art = [f"<p><strong>{esc(head)}.</strong> {esc(lede)}</p>",
           f"<p>{esc(_span(data))} in official records, compared with the same days of {y - 1}. Every item links to "
           f"the record itself.</p>", f"<h2>The year in numbers</h2><ul>{nums}</ul>",
           ys.stories_html(data, f"{wb.SITE}brief/cards/").replace("<section", "<div").replace("</section>", "</div>")]
    extra = ys.also(data)
    if extra:
        art.append("<h2>Also in the records</h2><ul>" + "".join(f"<li>{x}</li>" for x in extra) + "</ul>")
    sub = f'<a href="{esc(wb.NEWSLETTER)}">subscribe to the newsletter</a>' if wb.NEWSLETTER else "subscribe to the newsletter"
    art.append(f"<h2>Thank you for reading</h2><p>{data['issues']['count']} weekly issues so far, "
               f"{data['issues']['records']:,} records. A new issue every Monday, records only, each linked to its "
               f"source: {sub} to get it in your inbox.</p>")
    art.append(f'<p>Every count and list behind the stories, and how each was counted: <a href="{page_url}">{page_url}</a></p>'
               f'<p>Built from ClinicalTrials.gov, openFDA, FDA, the Federal Register and SEC EDGAR with '
               f'<a href="{wb.SITE}">OpenBioNews</a>, free and open source. Nothing here is made up; check the linked '
               f"record before relying on an item. Not investment or medical advice.</p>")
    body = (f'<p><button id="copy" type="button">Copy article</button> <span id="ok"></span></p>'
            f'<section id="article">{"".join(art)}</section>'
            "<script>document.getElementById('copy').onclick=async()=>{const a=document.getElementById('article');"
            "try{await navigator.clipboard.write([new ClipboardItem({'text/html':new Blob([a.innerHTML],{type:'text/html'}),"
            "'text/plain':new Blob([a.innerText],{type:'text/plain'})})]);document.getElementById('ok').textContent='Copied.'}"
            "catch(e){const r=document.createRange();r.selectNodeContents(a);const s=getSelection();s.removeAllRanges();"
            "s.addRange(r);document.getElementById('ok').textContent='Selected: press Ctrl/Cmd+C.'}}</script>")
    page = wb._page(f"{y} in biopharma records", body, f"{_span(data)} in official records.")
    return page.replace("<head>", '<head><meta name="robots" content="noindex">', 1)


def render_author_notes(data: dict) -> str:
    """The author's notes for the year edition, kept off the public site (Markdown)."""
    y = data["year"]
    titles = "\n".join(f"{n}. {t}" for n, t in enumerate(edition_titles(data), 1))
    return (f"## Posting the edition\n\nLinkedIn → your newsletter → Create new edition. Upload the cover image, paste "
            f"the title, then open {wb.SITE}brief/{y}-edition.html, click Copy article and paste into the body. If the "
            f"five charts don't come across, insert docs/brief/cards/{y}-story-1.png to -5.png where they belong.\n\n"
            f"Cover image: docs/brief/cards/{y}.png ({wb.SITE}brief/cards/{y}.png)\n\n"
            f"## Title options\n\n{titles}\n\n## Post that shares the edition\n\n{render_share(data)}\n")


def edition_titles(data: dict) -> list[str]:
    import year_stories as ys  # noqa: PLC0415
    t, a, ob, y = data["trials"], data["approvals"], data["trials"]["obesity"], data["year"]
    return [f"{y}: {ys.thesis(data)[0].lower()}",
            f"{y} in biopharma records: five stories",
            f"{y} in biopharma records: {t['new']['total']:,} Phase 3 starts, {a['total']} new drugs, "
            f"obesity trials from {ob['prev']} to {ob['total']}"]


# --------------------------------------------------------------------------- #
# Share images: the edition's cover (1200x630) and a portrait post image (1080x1350)
# --------------------------------------------------------------------------- #
# The holiday edition's look: the brand's aubergine and paper, with snowflakes on the
# aubergine and an icy blue where the weekly brief uses vermilion.
BLUE = "#3A78B5"        # rules, bars and tags
BLUE_TEXT = "#2B5F94"   # blue text on paper (about 6:1)
ICE = "#BFDDF5"         # blue on aubergine


def snowflake_svg(size: int, color: str = ICE, opacity: float = 1.0, stroke: float = 3.2) -> str:
    """A six-armed snowflake: each arm with two pairs of branches and a forked tip."""
    import math  # noqa: PLC0415
    r, parts = 50.0, []
    for k in range(6):
        a = math.radians(60 * k - 90)
        dx, dy = math.cos(a), math.sin(a)
        parts.append(f"M0 0L{r * dx:.2f} {r * dy:.2f}")
        for d, ln in ((0.38, 0.22), (0.64, 0.17), (0.86, 0.09)):
            px, py = d * r * dx, d * r * dy
            for side in (-1, 1):
                b = a + side * math.radians(48)
                parts.append(f"M{px:.2f} {py:.2f}L{px + ln * r * math.cos(b):.2f} {py + ln * r * math.sin(b):.2f}")
    hexagon = " ".join(f"{9 * math.cos(math.radians(60 * k)):.2f},{9 * math.sin(math.radians(60 * k)):.2f}"
                       for k in range(6))
    return (f'<svg width="{size}" height="{size}" viewBox="-56 -56 112 112" style="opacity:{opacity}">'
            f'<path d="{"".join(parts)}" fill="none" stroke="{color}" stroke-width="{stroke}" '
            f'stroke-linecap="round"/><polygon points="{hexagon}" fill="none" stroke="{color}" '
            f'stroke-width="{stroke * 0.8}"/></svg>')


def snowfall(flakes: list[tuple[int, int, int, float]], color: str = ICE) -> str:
    """Absolutely placed snowflakes, (left, top, size, opacity) each, behind the content
    of a ``position:relative`` box."""
    return ('<div class="snow" aria-hidden="true">' + "".join(
        f'<span style="left:{x}px;top:{y}px">{snowflake_svg(sz, color, op, 3.2 if sz > 120 else 4.5)}</span>'
        for x, y, sz, op in flakes) + "</div>")


SNOW_CSS = (".snow{position:absolute;inset:0;overflow:hidden;pointer-events:none;z-index:0}"
            ".snow span{position:absolute;display:block;line-height:0}")


def paper_rule(cell: int) -> str:
    """The paper's squared background with a blue margin rule."""
    import brief_slides as bs  # noqa: PLC0415
    return bs._grid(cell, "rgba(43,95,148,.06)", "rgba(43,95,148,.12)", (cell, BLUE))
def card_numbers(data: dict) -> list[tuple[str, str, str]]:
    """(number, what, last year) for the six cells of the images."""
    t, a, d, ob, prev = data["trials"], data["approvals"], data["deals"], data["trials"]["obesity"], data["year"] - 1
    eff = next(((c, p) for b, c, p in t["stopped"]["reasons"] if b == "efficacy or futility"), (0, 0))
    return [(f"{t['new']['total']:,}", "New Phase 3 trials", f"{t['new']['prev']:,} in {prev}"),
            (f"{ob['total']}", "of them in obesity", f"{ob['prev']} in {prev}"),
            (f"{a['total']}", "Novel FDA approvals", f"{a['prev']} in {prev}"),
            (f"{t['results']['total']}", "Phase 3 results posted", f"{t['results']['prev']} in {prev}"),
            (f"{eff[0]}", "Phase 3s ended for efficacy or futility", f"{eff[1]} in {prev}"),
            (f"{d['billion']}", "$1B+ biopharma buyouts agreed",
             f"{d['prev']['billion']} in {prev}" if d.get("prev") else "SEC filings")]


def card_rows(data: dict) -> list[tuple[str, str, str, str]]:
    """(tag, name, detail, figure) for the image's named records."""
    t, d = data["trials"], data["deals"]
    rows = []
    top = next((r for r in d["items"] if r["usd"] >= 1e9), None)
    if top:
        rows.append(("Biggest deal", top["key"]["org"], f"to {top['by']}", top["value"]))
    big = t["new"]["largest"][0] if t["new"]["largest"] else None
    if big:
        rows.append(("Largest trial", big["key"]["org"], big["key"]["what"].split(" + ")[0], f"n = {big['n']:,}"))
    if t["new"]["sponsors"]:
        s, c, p = t["new"]["sponsors"][0]
        rows.append(("Busiest sponsor", s, f"{c} new Phase 3s", f"{p} in {data['year'] - 1}"))
    return rows


def card_html(data: dict, kind: str = "card") -> str:
    import brief_slides as bs  # noqa: PLC0415 - only the images need the design module
    esc, post = html.escape, kind == "post"
    w, h = (1080, 1350) if post else (1200, 630)
    cells = "".join(f"<div><b>{esc(n)}</b><span>{esc(what)}</span><em>{esc(prev)}</em></div>"
                    for n, what, prev in card_numbers(data))
    rows = "".join(f'<li><span class="t">{esc(tag)}</span><span class="o">{esc(name)} <i>{esc(detail)}</i></span>'
                   f'<span class="r">{esc(fig)}</span></li>' for tag, name, detail, fig in card_rows(data))
    wm = (f'<div class="wm">{bs.brand.mark_svg(46 if post else 40, body=bs.IVORY, hole=bs.AUB, uid="yr")}'
          f"OpenBioNews</div>")
    head = (f'{wm}<div class="yr">{data["year"]}</div><div class="in">in biopharma records</div>'
            f'<div class="when">{esc(_span(data))} · vs {data["year"] - 1}</div>')
    snow = snowfall([(640, -110, 520, .18), (640, 330, 64, .5), (430, 40, 42, .45), (980, 420, 34, .4),
                     (600, 150, 26, .5), (890, 380, 50, .45), (760, 440, 22, .45)] if post else
                    [(170, 150, 330, .15), (300, 40, 46, .5), (40, 300, 28, .4), (250, 330, 22, .45),
                     (330, 250, 30, .35)])
    layout = (f"""body{{display:flex;flex-direction:column}}
.L{{background-color:{bs.AUB};{bs.grid_aubergine(24)}color:{bs.IVORY};padding:56px 64px 44px;height:500px;display:flex;flex-direction:column}}
.wm{{font-size:40px}} .yr{{margin-top:auto;font:600 210px/.8 Jost;letter-spacing:-.04em}}
.in{{margin-top:22px;font:600 56px/1 Jost;letter-spacing:-.02em}} .when{{margin-top:18px;font:500 24px 'IBM Plex Mono';color:{bs.LIL_TEXT}}}
.R{{{paper_rule(24)}flex:1;padding:40px 64px 34px;display:flex;flex-direction:column}}
.g b{{font-size:84px}} .g span{{font-size:22px}} .g em{{font-size:18px}} .g div{{padding:14px 10px 16px 0}}
li{{grid-template-columns:200px minmax(0,1fr) auto}} li .t{{font-size:16px}} li .o{{font-size:28px}} li .o i{{font-size:22px}} li .r{{font-size:22px}}
.foot{{font-size:18px}}""" if post else f"""body{{display:grid;grid-template-columns:400px 1fr}}
.L{{background-color:{bs.AUB};{bs.grid_aubergine(22)}color:{bs.IVORY};padding:40px 36px 34px;display:flex;flex-direction:column}}
.wm{{font-size:32px}} .yr{{margin-top:auto;font:600 150px/.8 Jost;letter-spacing:-.04em}}
.in{{margin-top:16px;font:600 40px/1.02 Jost;letter-spacing:-.02em}} .when{{margin-top:16px;font:500 18px 'IBM Plex Mono';color:{bs.LIL_TEXT}}}
.R{{{paper_rule(22)}padding:30px 36px 22px 40px;display:flex;flex-direction:column;min-width:0}}
.g b{{font-size:56px}} .g span{{font-size:16px}} .g em{{font-size:14px}} .g div{{padding:9px 8px 10px 0}}
li{{grid-template-columns:150px minmax(0,1fr) auto}} li .t{{font-size:13px}} li .o{{font-size:21px}} li .o i{{font-size:17px}} li .r{{font-size:17px}}
.foot{{font-size:14px;white-space:nowrap}}""")
    return f"""<!doctype html><html><head><meta charset="utf-8">{bs.FONTS}<style>
*{{margin:0;padding:0;box-sizing:border-box}}
html,body{{width:{w}px;height:{h}px;overflow:hidden}}
body{{font-family:"IBM Plex Sans",sans-serif;color:{bs.INK};background:{bs.PAPER}}}
.wm{{display:inline-flex;align-items:center;gap:.4em;font-family:Jost;font-weight:700;letter-spacing:-.015em;line-height:1}}
.g{{display:grid;grid-template-columns:repeat(3,1fr);border-top:3px solid {bs.INK}}}
.g div{{border-bottom:1.5px solid {bs.HAIR}}}
.g b{{display:block;font-family:Jost;font-weight:600;line-height:.95;letter-spacing:-.03em}}
.g span{{display:block;line-height:1.2;color:{bs.INK};margin-top:4px}}
.g em{{display:block;font-family:'IBM Plex Mono';font-style:normal;color:{bs.MUTED};margin-top:3px}}
ul{{list-style:none;flex:1;display:flex;flex-direction:column}}
li{{flex:1;display:grid;column-gap:12px;align-items:center;border-bottom:1.5px solid {bs.HAIR}}}
li .t{{font-family:'IBM Plex Mono';font-weight:500;color:{BLUE_TEXT};text-transform:uppercase}}
li .o{{font-family:Jost;font-weight:600;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}}
.L{{position:relative;overflow:hidden}} .L > *:not(.snow){{position:relative;z-index:1}} {SNOW_CSS}
.g b{{color:{bs.INK}}} .g div:first-child b,.g div:nth-child(2) b{{color:{BLUE_TEXT}}}
li .o i{{font-family:'IBM Plex Sans';font-weight:400;font-style:normal;color:{bs.MUTED}}}
li .r{{font-family:'IBM Plex Mono';font-weight:500;white-space:nowrap}}
.foot{{margin-top:12px;font-family:'IBM Plex Mono';font-weight:500;color:{bs.MUTED};line-height:1.45}}
.foot b{{color:{bs.INK};font-weight:500}}
{layout}
</style></head><body>
<div class="L">{snow}{head}</div>
<div class="R"><div class="g">{cells}</div><ul>{rows}</ul>
<div class="foot">{"Every number from the records: ClinicalTrials.gov · openFDA · SEC EDGAR<br>" if post
else "Records: ClinicalTrials.gov · openFDA · SEC EDGAR · "}<b>{bs.SITE_LABEL}</b></div></div>
</body></html>"""


def render_cards(data: dict, out_dir: Path) -> list[Path]:
    import brief_card  # noqa: PLC0415
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for kind, suffix, (w, h) in (("card", "", (1200, 630)), ("post", "-post", (1080, 1350))):
        path = out_dir / f"{data['year']}{suffix}.png"
        if brief_card.render_page(card_html(data, kind), path, w, h):
            paths.append(path)
    return paths


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--year", type=int, default=date.today().year)
    ap.add_argument("--end", help="the last day counted (YYYY-MM-DD); default Dec 31")
    ap.add_argument("--render-only", action="store_true", help="pages from docs/brief/year/<year>.json")
    ap.add_argument("--deals", help="read the deals from this JSON instead of searching EDGAR")
    ap.add_argument("--share", action="store_true", help="print the post that shares the edition")
    ap.add_argument("--kit", action="store_true", help="print the author's notes for the edition (steps, titles, share post)")
    ap.add_argument("--cards", action="store_true", help="also render the share images (needs Playwright)")
    ap.add_argument("--out", default=str(OUT))
    args = ap.parse_args(argv)
    out = Path(args.out)
    path = out / "year" / f"{args.year}.json"
    if not args.render_only and not args.share and not args.kit:
        end = date.fromisoformat(args.end) if args.end else date(args.year, 12, 31)
        ua = os.environ.get("OPENBIONEWS_EDGAR_UA", "")
        if not args.deals and "@" not in ua:
            print("SEC needs a contact email: set OPENBIONEWS_EDGAR_UA", file=sys.stderr)
            return 2
        data = {"year": args.year, "end": str(end),
                "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "trials": collect_trials(args.year, end), "approvals": collect_approvals(args.year, end),
                "deals": (json.loads(Path(args.deals).read_text("utf-8")) if args.deals
                          else collect_deals(args.year, end, ua)),
                "issues": issues_summary(out / "data", args.year),
                "ai_nam": collect_ai_nam(args.year, end, ua), "also": collect_also(args.year, end, ua)}
        prev_deals = out / "year" / f"{args.year - 1}-deals.json"     # the year before, checked the same way
        if prev_deals.exists():
            data["deals"]["prev"] = json.loads(prev_deals.read_text("utf-8"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=1, ensure_ascii=False), "utf-8")
    data = json.loads(path.read_text("utf-8"))
    if args.share:
        print(render_share(data))
        return 0
    if args.kit:
        print(render_author_notes(data))
        return 0
    (out / f"{args.year}.html").write_text(render_page(data), "utf-8")
    (out / f"{args.year}-edition.html").write_text(render_edition(data), "utf-8")
    print(out / f"{args.year}.html")
    if args.cards:
        render_cards(data, out / "cards")
        import year_stories as ys  # noqa: PLC0415
        ys.render_charts(data, out / "cards")
    return 0


if __name__ == "__main__":
    sys.exit(main())
