"""Weekly public brief: "This week in biopharma records".

Builds a one-page summary of the past Monday–Sunday week from official records,
written for business-development and competitive-intelligence analysts:

- new industry Phase 3 trials registered on ClinicalTrials.gov
- industry Phase 3 trials that posted results
- industry Phase 3 trials marked terminated, suspended or withdrawn
- original FDA approvals (NDA/BLA; generics left out)
- Class I drug recalls
- FDA notices in the Federal Register (routine paperwork notices left out)

Every item links to its official record, and nothing is editorialised. If a source
can't be reached, the page says that section is unavailable, never that nothing
happened.

Writes into docs/brief/ (served by GitHub Pages):
  data/<week-end>.json   the collected records, the source of truth for rendering
  <week-end>.html        the week's page
  index.html, feed.xml   all weeks, newest first, and an RSS feed of them
  ../sitemap.xml         the site's pages, for search engines
and prints a LinkedIn draft to review before posting. tools/brief_card.py adds each
week's share images (cards/); run --render-only afterwards to link them in.

Usage:
  python tools/weekly_brief.py                 # the last full Mon–Sun week
  python tools/weekly_brief.py --end 2026-11-22
  python tools/weekly_brief.py --render-only   # rebuild pages from data/*.json
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import urllib.error
import urllib.request
import sys
import time
import urllib.parse
from datetime import date, datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from openbionews.connectors.openfda_approvals import _appl_url  # noqa: E402
from openbionews.httputil import HTTPJSONError, get_json  # noqa: E402

OUT = ROOT / "docs" / "brief"
SITE = "https://fedor-i.github.io/OpenBioNews/"
# The LinkedIn newsletter that carries the brief each Monday. Subscribing is where
# readers become a weekly audience, so every place the brief appears asks for it,
# with this link where one is shown (empty: the ask is made without a link).
NEWSLETTER = (os.environ.get("OPENBIONEWS_NEWSLETTER")    # empty (an unset repo variable) -> default
              or "https://www.linkedin.com/newsletters/this-week-in-biopharma-records-7531562838427885568/")
CT_API = "https://clinicaltrials.gov/api/v2/studies"
APPROVALS_API = "https://api.fda.gov/drug/drugsfda.json"
RECALLS_API = "https://api.fda.gov/drug/enforcement.json"
FEDREG_API = "https://www.federalregister.gov/api/v1/documents.json"
EFTS_API = "https://efts.sec.gov/LATEST/search-index"
# SEC industry codes (SIC) counted as biopharma: pharmaceutical preparations, in vitro
# diagnostics, biological products.
BIOPHARMA_SICS = {"2834", "2835", "2836"}
# 8-K items worth a BD reader's attention, in plain words.
SEC_ITEMS = {"1.01": "entered a material agreement", "1.02": "ended a material agreement",
             "2.01": "completed an acquisition or sale"}
# What kind of agreement an 8-K is about, from the wording its documents use, checked in
# this order (a licensing deal with an equity investment counts as licensing).
DEAL_TYPES = [
    ("M&A", "merger or acquisition agreement",
     ('"agreement and plan of merger"', '"merger agreement"', '"asset purchase agreement"')),
    ("licensing", "licensing or collaboration agreement",
     ('"license agreement"', '"collaboration agreement"')),
    ("financing", "financing agreement",
     ('"securities purchase agreement"', '"underwriting agreement"', '"sales agreement"',
      '"loan agreement"', '"credit agreement"')),
]
# Filers under the pharma industry codes that aren't biopharma (miners, cannabis,
# supplements), by words in their names.
NOT_BIOPHARMA = re.compile(r"\b(mines?|mining|minerals|cannabis|hemp|cbd|nutrition(al)?|vitamins?|"
                           r"supplements?|nutraceuticals?|cyber|crypto|bitcoin|blockchain|"
                           r"digital assets?)\b", re.I)
FLOAT_API = "https://data.sec.gov/api/xbrl/companyconcept/CIK{cik}/dei/EntityPublicFloat.json"
MAX_ITEMS = 50
CT_FIELDS = ("NCTId,BriefTitle,LeadSponsorName,EnrollmentCount,OverallStatus,Condition,"
             "WhyStopped,Phase,Acronym,InterventionName,ArmGroupType,ArmGroupInterventionName")
INDUSTRY_P3 = "AREA[Phase]PHASE3 AND AREA[LeadSponsorClass]INDUSTRY"
# Routine Paperwork Reduction Act notices: real records, but noise for this reader.
FEDREG_SKIP = ("Agency Information Collection Activities",)

SECTIONS = [
    ("new_trials", "New Phase 3 trials",
     "Industry-sponsored Phase 3 trials first posted on ClinicalTrials.gov this week, largest first."),
    ("results", "Phase 3 results posted",
     "Industry-sponsored Phase 3 trials that posted results on ClinicalTrials.gov this week."),
    ("stopped", "Phase 3 trials stopped",
     "Industry-sponsored Phase 3 trials marked terminated, suspended or withdrawn whose "
     "record was updated this week. The status may have changed earlier; see the record."),
    ("approvals", "New FDA approvals",
     "Original NDA and BLA approvals dated this week in Drugs@FDA. Generics (ANDAs) "
     "and supplements are left out. Drugs@FDA can lag by a few days."),
    ("sec", "SEC: deals and IPO filings",
     "Biopharma companies' 8-Ks reporting a material agreement entered or ended (licensing, "
     "collaborations, M&A) or a completed acquisition, and new IPO registrations (S-1, F-1), "
     "filed with the SEC this week. Biopharma means SEC industry codes 2834, 2835 and 2836."),
    ("recalls", "Class I recalls",
     "The most serious class of drug recall, reported to FDA's enforcement database this week."),
    ("fda_notices", "FDA notices",
     "FDA documents published in the Federal Register this week: guidances, meetings, "
     "approval withdrawals and rules. Routine paperwork notices are left out."),
]


def last_full_week(today: date) -> tuple[date, date]:
    """The most recent Monday–Sunday week that has fully ended before ``today``."""
    end = today - timedelta(days=today.weekday() + 1)      # last Sunday
    return end - timedelta(days=6), end


# --------------------------------------------------------------------------- #
# Collect
# --------------------------------------------------------------------------- #
# ---- key words -------------------------------------------------------------
# Registry titles are long ("A Study of Aticaprant 10 mg as Adjunctive Therapy in
# Adult Participants With…"), so short displays use the record's own fields instead:
# company, drug, condition, acronym. docs/index.html builds the same key words for
# its live tiles; keep the two in step.
_ORG_NOISE = re.compile(
    r"\b(Inc|Incorporated|LLC|L\.L\.C|Ltd|Limited|Co|Corp|Corporation|Holdings?|GmbH|AG|A/S|S\.A\.S|SAS|SA|S\.A|plc|Pharmaceuticals?|Pharms|"
    r"Pharma|Pharm|Theraps?|Therap|AB|Healthcare|Biosciences|Biotherapeutics|Therapeutics|Biopharma(ceuticals)?|"
    r"Research (&|and) Development|Development (&|and) Commercialization|USA)\b\.?", re.I)
_NOT_A_DRUG = re.compile(r"placebo|sham|vehicle|standard of care|usual care|best supportive|"
                         r"\bcontrol\b|^intervention\s*\d|^arm\b", re.I)
# Not a drug when it is the whole name: the trial's inhaler device (Gossamer's PROSERA), or
# saline given as the placebo (TLC599's knee osteoarthritis trial).
_DEVICE_ONLY = re.compile(r"^(?:generic\s+)?(?:dry[- ]powder\s+|metered[- ]dose\s+)?inhaler(?:\s+device)?$|"
                          r"^(?:normal\s+|physiological\s+)?saline(?:\s+solution)?$|^0\.9\s*%\s*(?:sodium chloride|nacl|saline)", re.I)
# "Fostamatinib and Standard of care may consist of ..." is fostamatinib (Rigel).
_PLUS_SOC = re.compile(r"\s+(?:and|\+|plus|with)\s+(?:the\s+)?standard[- ]of[- ]care\b.*$", re.I)
# "Investigator's choice of Chemotherapy" is chemotherapy.
_CHOICE = re.compile(r"^(?:treatment of\s+)?(?:investigator|physician|doctor)[’']?s?[’']?\s+choice(?:\s+of)?\s+", re.I)
_DOSE_FORM = re.compile(r"\s+(oral|tablets?|capsules?|injection|injectable|solution|"
                        r"suspension|usp|for)$", re.I)


# openFDA spells sponsors in capitals, and title case undoes their own spelling.
_ORG_CASE = {"glaxosmithkline": "GlaxoSmithKline", "abbvie": "AbbVie", "emd serono": "EMD Serono", "ml bio": "ML Bio",
             "beone medicines": "BeOne Medicines", "beone": "BeOne", "biontech": "BioNTech", "ucb": "UCB", "msd": "MSD", "astrazeneca": "AstraZeneca", "ani": "ANI"}


def short_org(name: str) -> str:
    """"Janssen Research & Development, LLC" -> "Janssen"."""
    full = (name or "").strip()
    head = re.split(r",| - |\s+[Aa]n?\s+(?=[A-Z])", full)[0]     # "…, LLC", "… - a GSK company", "… A Sanofi Co"
    head = re.sub(r"\s+(?:and|&)\s+Company\b", "", head, flags=re.I)       # "Eli Lilly and Company", as on the site
    head = re.sub(r"^(?:F\.\s*)?Hoffmann-La Roche\b", "Roche", head)          # the registry's name for Roche
    short = re.sub(r"[\s&-]+$", "", re.sub(r"\s+", " ", _ORG_NOISE.sub("", head))).strip()
    short = re.sub(r"(?:\s+(?:and|&))+$", "", short, flags=re.I)        # FDA's "Eli Lilly And Co"
    short = _ORG_CASE.get(short.lower(), short)                           # FDA's names, title-cased
    return short or full


def _clean_names(names) -> list:
    """Intervention names as drugs: no placebo/control arms, devices, dosage-form words,
    regional sourcing ("Opdivo-EU") or "Drug:" prefixes; each once, in order."""
    out = []
    for n in names or []:
        n = _PLUS_SOC.sub("", n or "")
        if not n or _NOT_A_DRUG.search(n):
            continue
        n = re.sub(r"\([^)]*\)", "", n).strip()
        n = re.sub(r"^(?:treatment\s+)?arm\s*\w{1,3}\s*:\s*", "", n, flags=re.I)   # "Treatment arm 2: OXY/APAP"
        n = re.sub(r"^(?:Drug|Biological|Device|Other|Combination Product)\s*:\s*", "", n)   # "Drug: KVD900 300 mg"
        n = re.sub(r"[-\s](?:EU|US|EU-sourced|US-sourced)$", "", n)          # a biosimilar's reference, by region
        if _CHOICE.search(n):
            n = _CHOICE.sub("", n)
            n = n[:1].upper() + n[1:]
        while _DOSE_FORM.search(n):
            n = _DOSE_FORM.sub("", n).strip()
        if n and not _DEVICE_ONLY.match(n) and n.lower() not in (o.lower() for o in out):
            out.append(n)
    return out


def key_drug(names) -> str:
    """The investigational products, without placebo/control arms or dosage-form words."""
    return " + ".join(_one_drug(_no_vaccine_substudy(_clean_names(names)))[:2])


def _title_first(names: list, title: str) -> list:
    """Put the drug the title names first at the front when the registry lists it after
    the comparators: MajesTEC-3 lists daratumumab, pomalidomide, dexamethasone and
    bortezomib before teclistamab, the drug it tests ("A Study of Teclistamab in
    Combination With Daratumumab ... Versus ...")."""
    clean = _clean_names(names)
    low = (title or "").lower()

    def pos(n):
        words = re.findall(r"[a-z0-9][a-z0-9-]{2,}", n.lower())
        i = low.find(words[0]) if words else -1
        return i if i >= 0 else len(low) + 1
    if len(clean) < 3:
        return clean
    lead = min(clean, key=pos)
    top = key_drug(clean).lower().split(" + ")
    vs = _VERSUS.search(low)
    if pos(lead) > (vs.start() if vs else len(low)) or lead.lower() in top:     # named before any "versus"
        return clean
    return sorted(clean, key=pos)


_COMPARATOR_ARMS = ("ACTIVE_COMPARATOR", "PLACEBO_COMPARATOR", "SHAM_COMPARATOR")


def arm_versus(what: str, arms) -> str:
    """Mark a comparator from the trial's arms when the title doesn't say "versus": a drug
    given only in the comparator arms (Eddingpharm's GB268 trial gives durvalumab only in
    its control arm) reads "GB268 vs Durvalumab"."""
    parts = what.split(" + ")
    exp, comp = set(), set()
    for arm in arms or []:
        names = {n.lower() for n in _clean_names(arm.get("interventionNames") or [])}
        if arm.get("type") == "EXPERIMENTAL":
            exp |= names
        elif arm.get("type") in _COMPARATOR_ARMS:
            comp |= names
    only = comp - exp
    if len(parts) < 2 or not exp or not only:
        return what
    for k in range(1, len(parts)):
        if parts[k].lower() in only and not any(p.lower() in only for p in parts[:k]):
            return " + ".join(parts[:k]) + " vs " + " + ".join(parts[k:])
    return what


def trial_what(drugs, title: str, arms=None) -> str:
    """A trial's drugs in a few words, comparators marked: "Teclistamab + Daratumumab",
    "Insulin Ludefen vs Insulin Glargine U100", "JPB898 vs Opdivo"."""
    what = versus(key_drug(_title_first(drugs, title)), title)
    return what if " vs " in what else arm_versus(what, arms)


def _one_drug(names: list) -> list:
    """Doses of one drug are one drug: ["Secukinumab 300 mg", "Secukinumab 150 mg"] ->
    ["Secukinumab"]. Only when the names share their opening words and differ only in a
    dose or timing (with a number); "co-administration of cefepime and nacubactam" and
    "... of aztreonam and nacubactam" stay two."""
    if len(names) < 2:
        return names
    a, b = (re.sub(r"\s*,\s*", " , ", n).split() for n in names[:2])
    k = 0
    while k < min(len(a), len(b)) and a[k].lower() == b[k].lower():
        k += 1
    lead = " ".join(a[:k]).rstrip(" ,-")
    if k and len(lead) > 3 and re.search(r"\d", " ".join(a[k:])) and re.search(r"\d", " ".join(b[k:])):
        return [lead] + names[2:]
    return names


def _no_vaccine_substudy(names: list) -> list:
    """A vaccine listed after a drug that isn't one is a vaccine-response sub-study
    (AbbVie's zumilokibart program lists a Tdap vaccine), not part of the treatment."""
    vac = re.compile(r"\bvaccines?\b", re.I)
    if names and not vac.search(names[0]):
        return [names[0]] + [n for n in names[1:] if not vac.search(n)]
    return names


_VERSUS = re.compile(r"\b(?:versus|vs\.?|compared (?:with|to))\s", re.I)


def versus(what: str, title: str) -> str:
    """Mark a comparator: "Risvutatug Rezetecan + Docetaxel" in "... Risvutatug Rezetecan
    Versus Docetaxel ..." is a head-to-head trial, not a combination, so it reads
    "Risvutatug Rezetecan vs Docetaxel". The title decides: a drug named only after
    its "versus" (or "compared with") is the comparator."""
    parts = what.split(" + ")
    m = _VERSUS.search(title or "")
    if len(parts) < 2 or not m:
        return what
    before, after = title[:m.start()].lower(), title[m.end():].lower()
    for k in range(1, len(parts)):
        seen = set(re.findall(r"[a-z0-9][a-z0-9-]{2,}", " ".join(parts[:k]).lower()))
        words = [w for w in re.findall(r"[a-z0-9][a-z0-9-]{2,}", parts[k].lower()) if w not in seen]   # "Insulin Glargine": glargine
        if words and words[0] in after and words[0] not in before:
            return " + ".join(parts[:k]) + " vs " + " + ".join(parts[k:])
    return what


def key_cond(cond: str) -> str:
    """Index-style "Depressive Disorder, Major" -> "Major Depressive Disorder"."""
    m = re.fullmatch(r"([^,()]+), ([^,()]+)", (cond or "").strip())
    if m and len(m.group(2).split()) <= 2:
        return f"{m.group(2)} {m.group(1)}"
    return (cond or "").strip()


def _ct(adv: str) -> tuple[int, list[dict]]:
    payload = get_json(CT_API, params={
        "filter.advanced": adv, "fields": CT_FIELDS, "pageSize": 100,
        "countTotal": "true", "sort": "EnrollmentCount:desc"})
    items = []
    for study in payload.get("studies", []):
        ps = study.get("protocolSection", {})
        ident = ps.get("identificationModule", {})
        nct = ident.get("nctId", "")
        enroll = ps.get("designModule", {}).get("enrollmentInfo", {}).get("count")
        conditions = ps.get("conditionsModule", {}).get("conditions", []) or []
        facts = [ps.get("sponsorCollaboratorsModule", {}).get("leadSponsor", {}).get("name", "")]
        if enroll:
            facts.append(f"{enroll:,} participants")
        if conditions:
            facts.append(", ".join(conditions[:2]))
        status = ps.get("statusModule", {})
        why = status.get("whyStopped")
        overall = (status.get("overallStatus") or "").replace("_", " ").capitalize()
        drugs = [i.get("name", "") for i in
                 ps.get("armsInterventionsModule", {}).get("interventions", []) or []]
        arms = ps.get("armsInterventionsModule", {}).get("armGroups", []) or []
        items.append({
            "title": ident.get("briefTitle", nct),
            "key": {"org": short_org(facts[0]),
                    "what": trial_what(drugs, ident.get("briefTitle", ""), arms) or ident.get("acronym", ""),
                    "cond": key_cond(conditions[0]) if conditions else "",
                    "acr": ident.get("acronym", "")},
            "url": f"https://clinicaltrials.gov/study/{nct}",
            "cite": nct,
            "facts": [f for f in facts if f],
            "note": f"{overall}: {why}" if why else overall,
        })
    return int(payload.get("totalCount") or len(items)), items


def collect_trials(start: date, end: date) -> dict:
    rng = f"RANGE[{start},{end}]"
    out = {}
    for key, adv in [
        ("new_trials", f"{INDUSTRY_P3} AND AREA[StudyFirstPostDate]{rng}"),
        ("results", f"{INDUSTRY_P3} AND AREA[ResultsFirstPostDate]{rng}"),
        # A stopped trial's record can be edited years later (a new sponsor, a fixed
        # typo) without the status changing; a status the sponsor last verified more
        # than six months ago didn't change this week.
        ("stopped", f"{INDUSTRY_P3} AND AREA[OverallStatus](TERMINATED OR SUSPENDED OR "
                    f"WITHDRAWN) AND AREA[LastUpdatePostDate]{rng} AND "
                    f"AREA[StatusVerifiedDate]RANGE[{start - timedelta(days=183)},MAX]"),
    ]:
        try:
            total, items = _ct(adv)
            for it in items:                 # the "stopped" note only matters there
                if key != "stopped":
                    it["note"] = ""
            out[key] = {"total": total, "items": items}
        except HTTPJSONError as exc:
            out[key] = {"error": str(exc)[:200]}
    return out


def daf_url(appno: str) -> str:
    """The application's page on Drugs@FDA, for readers (the API link is raw JSON)."""
    digits = re.sub(r"\D", "", appno or "")
    return (f"https://www.accessdata.fda.gov/scripts/cder/daf/index.cfm?event=overview.process&ApplNo={digits}"
            if digits else _appl_url(appno))


def daf_product(appno: str) -> tuple[str, str, str]:
    """(brand, active ingredient, dosage form) from the application's Drugs@FDA page,
    for an approval openFDA lists with no products yet (Seasons Biotechnology's Sehippy,
    Dec 2026, read "NDA218328"). Empty strings when the page can't be read."""
    try:
        page = _fetch_text(daf_url(appno), "Mozilla/5.0 (compatible; OpenBioNews)")
    except (urllib.error.URLError, OSError, ValueError):
        return "", "", ""
    m = re.search(r'<tr class="prodBoldText">\s*<td>([^<]+)</td>\s*<td>([^<]+)</td>\s*<td>[^<]*</td>\s*<td>([^<]+)</td>', page)
    return tuple(html.unescape(g).strip() for g in m.groups()) if m else ("", "", "")


def _sponsor_apps(sponsor: str) -> int:
    """How many applications a sponsor has in Drugs@FDA: a rough, public measure of how
    established it is (0 if the lookup fails; ordering only, never shown)."""
    if not sponsor:
        return 0
    try:
        q = urllib.parse.quote(f'sponsor_name:"{sponsor}"')
        meta = get_json(APPROVALS_API, raw_query=f"search={q}&limit=1", not_found_ok=True).get("meta") or {}
        return int((meta.get("results") or {}).get("total") or 0)
    except (HTTPJSONError, ValueError):
        return 0


# FDA's chemical classification of an original NDA (Drugs@FDA "TYPE n"): whether it
# is a new medicine or a new version of an existing one. BLAs carry no type.
APPROVAL_TYPES = {"TYPE 1": "new molecular entity", "TYPE 2": "new active ingredient",
                  "TYPE 3": "new dosage form", "TYPE 4": "new combination",
                  "TYPE 5": "new formulation or manufacturer", "TYPE 6": "new indication",
                  "TYPE 7": "previously marketed, unapproved", "TYPE 8": "OTC switch",
                  "TYPE 9": "new indication, not to be marketed", "TYPE 10": "new indication, marketed separately"}


# openFDA publishes approvals a few days late, so a week's brief misses those from its
# last days. Each brief also looks back this far and lists approvals that reached the
# records since (drop_repeats leaves out the ones an earlier issue already listed).
APPROVALS_LOOKBACK = timedelta(days=14)


def collect_approvals(start: date, end: date) -> dict:
    week8 = start.strftime("%Y%m%d")
    s8, e8 = (start - APPROVALS_LOOKBACK).strftime("%Y%m%d"), end.strftime("%Y%m%d")
    search = (f'submissions.submission_type:"ORIG"+AND+submissions.submission_status:"AP"'
              f"+AND+submissions.submission_status_date:[{s8}+TO+{e8}]")
    try:
        payload = get_json(APPROVALS_API, raw_query=f"search={search}&limit=1000",
                           not_found_ok=True)
    except HTTPJSONError as exc:
        return {"error": str(exc)[:200]}
    items, seen = [], set()
    for app in payload.get("results", []) or []:
        appno = app.get("application_number", "")
        if appno.startswith("ANDA") or appno in seen:
            continue
        # The search matches an application if ANY submission meets each clause, so
        # confirm the original approval itself falls in this week.
        orig = [s for s in app.get("submissions", []) or []
                if s.get("submission_type") == "ORIG" and s.get("submission_status") == "AP"
                and s8 <= s.get("submission_status_date", "") <= e8]
        if not orig:
            continue
        seen.add(appno)
        of = app.get("openfda", {}) or {}
        products = app.get("products", []) or [{}]
        brand = (of.get("brand_name") or [products[0].get("brand_name") or ""])[0]
        generic = (of.get("generic_name") or [""])[0]
        if not generic:
            generic = ", ".join(a.get("name", "") for a in products[0].get("active_ingredients", []) or [])
        if not brand and not generic:
            brand, generic, _form = daf_product(appno)
        sub = orig[0]
        late = sub["submission_status_date"] < week8
        # FDA's chemical types describe NDAs; on a BLA openFDA's code is often blank or
        # wrong (a biosimilar read as "new active ingredient"), so BLAs get no type.
        code = (sub.get("submission_class_code") or "").upper().split("/")[0]       # "TYPE 2/3": new active ingredient
        kind = "" if appno.startswith("BLA") else APPROVAL_TYPES.get(code, "")
        facts = [app.get("sponsor_name", "").title(),
                 generic.lower() if generic else "",
                 kind,
                 "priority review" if (sub.get("review_priority") or "").upper() == "PRIORITY" else "",
                 f"approved {sub['submission_status_date'][:4]}-{sub['submission_status_date'][4:6]}-"
                 f"{sub['submission_status_date'][6:]}"]
        # Title-case real brand names only (Drugs@FDA shouts them); with no brand, fall
        # back to the application number as-is, so "NDA217062" isn't mangled.
        title = (brand.title() if brand.isupper() else brand) if brand else appno
        items.append({"_sponsor": app.get("sponsor_name", ""),
                      "title": title, "key": {"org": short_org(app.get("sponsor_name", "").title()),
                                              "what": title, "cond": generic.lower() if generic else "",
                                              "extra": "priority review" if "priority review" in facts else "",
                                              "kind": kind},
                      "url": daf_url(appno),
                      # Drugs@FDA can take weeks to publish a new approval's page; the
                      # openFDA record this came from always exists.
                      "source_url": _appl_url(appno),
                      "cite": appno, "facts": [f for f in facts if f],
                      "note": "Approved before this week; reached FDA's records after the last issue." if late else "",
                      **({"late": True} if late else {})})
    # Priority reviews first, then new molecular entities; then established sponsors (more applications at FDA) ahead
    # of one-product companies, so a short list (a slide fits three) shows the names a
    # reader knows; then by name.
    for it in items:
        it["sponsor_apps"] = _sponsor_apps(it.pop("_sponsor", ""))
    items.sort(key=lambda i: ("priority review" not in i["facts"], i["key"]["kind"] != "new molecular entity",
                              -i["sponsor_apps"], i["title"]))
    return {"total": len(items), "items": items}


def collect_recalls(start: date, end: date) -> dict:
    s8, e8 = start.strftime("%Y%m%d"), end.strftime("%Y%m%d")
    search = f'classification:"Class+I"+AND+report_date:[{s8}+TO+{e8}]'
    try:
        payload = get_json(RECALLS_API, raw_query=f"search={search}&limit=100", not_found_ok=True)
    except HTTPJSONError as exc:
        return {"error": str(exc)[:200]}
    items = []
    for r in payload.get("results", []) or []:
        number = r.get("recall_number", "")
        product = r.get("product_description", "") or "Drug product"
        items.append({
            "title": product if len(product) <= 120 else product[:117] + "…",
            "url": f"{RECALLS_API}?search=recall_number:%22{urllib.parse.quote(number)}%22",
            "cite": number,
            "facts": [r.get("recalling_firm", ""), r.get("status", "")],
            "note": (r.get("reason_for_recall") or "")[:240],
        })
    return {"total": len(items), "items": items}


def collect_fda_notices(start: date, end: date) -> dict:
    params = [("per_page", "100"), ("order", "newest"),
              ("conditions[agencies][]", "food-and-drug-administration"),
              ("conditions[publication_date][gte]", str(start)),
              ("conditions[publication_date][lte]", str(end))]
    params += [("fields[]", f) for f in ("title", "type", "publication_date", "document_number", "html_url")]
    try:
        payload = get_json(f"{FEDREG_API}?{urllib.parse.urlencode(params)}")
    except HTTPJSONError as exc:
        return {"error": str(exc)[:200]}
    items = []
    for r in payload.get("results", []) or []:
        title = r.get("title", "")
        if title.startswith(FEDREG_SKIP):
            continue
        items.append({"title": title, "url": r.get("html_url", ""),
                      "cite": f"FR Doc. {r.get('document_number', '')}",
                      "facts": [r.get("type", ""), r.get("publication_date", "")], "note": ""})
    return {"total": len(items), "items": items}


def _sec_name(display: str) -> tuple[str, str]:
    """("Vertex Pharmaceuticals Inc", "VRTX") from EDGAR's "Vertex Pharmaceuticals Inc
    (VRTX)  (CIK 0000875320)"."""
    name = re.sub(r"\s*\(CIK\s*\d+\)\s*$", "", display or "").strip()
    m = re.search(r"\s*\(([A-Z0-9.\-, ]{1,24})\)\s*$", name)
    company, ticker = (name[: m.start()].strip(), m.group(1).split(",")[0].strip()) if m else (name, "")
    letters = [c for c in company if c.isalpha()]
    if letters and sum(c.isupper() for c in letters) > 0.6 * len(letters):   # "INSMED Inc"
        company = re.sub(r"[A-Z]{2,}", lambda w: w.group(0).capitalize(), company)
    return company, ticker


def _efts_page(params: dict, ua: str, tries: int = 3) -> dict:
    """One page of EDGAR full-text search, retried on server errors and rate limits
    (EDGAR's search answers a heavy query with a 500 now and then)."""
    for attempt in range(tries):
        try:
            return get_json(EFTS_API, params=params, headers={"User-Agent": ua}, timeout=30)
        except HTTPJSONError as exc:
            m = re.search(r"HTTP (\d{3})", str(exc))
            transient = (m and (m.group(1).startswith("5") or m.group(1) == "429")) or \
                "timed out" in str(exc).lower() or "could not reach" in str(exc)
            if not transient or attempt == tries - 1:
                raise
            time.sleep(3 * (attempt + 1))
    raise AssertionError("unreachable")


def _efts(params: dict, ua: str, max_pages: int = 10) -> list[dict]:
    """Every hit for an EDGAR full-text search, following its pages."""
    hits: list[dict] = []
    while len(hits) < max_pages * 100:
        page = _efts_page({**params, "from": len(hits) or None}, ua)
        batch = (page.get("hits") or {}).get("hits") or []
        hits += batch
        total = ((page.get("hits") or {}).get("total") or {}).get("value", 0)
        if not batch or len(hits) >= total:
            break
        time.sleep(0.2)                   # SEC asks for at most 10 requests a second
    return hits


def parse_sec_hits(hits: list[dict], kind: str, deal_types: dict | None = None) -> list[dict]:
    """Brief items from EDGAR hits: biopharma filers only, one item per filing (EDGAR
    returns a hit per document, exhibits included). ``kind`` is "deal" (8-K) or "ipo";
    ``deal_types`` maps an accession number to its type ("M&A", "licensing", "financing")."""
    deal_types = deal_types or {}
    if hits and not any("sics" in (h.get("_source") or {}) for h in hits):
        raise HTTPJSONError("EDGAR results no longer carry industry codes (sics)")
    out, seen = [], set()
    for h in hits:
        src = h.get("_source") or {}
        accn = (h.get("_id") or "").partition(":")[0] or src.get("adsh", "")
        form = src.get("root_form") or src.get("form") or ""
        if not accn or accn in seen or not BIOPHARMA_SICS & set(map(str, src.get("sics") or [])):
            continue
        taken_over = False
        if kind == "deal":
            if form != "8-K":
                continue
            items = [i for i in (src.get("items") or []) if i in SEC_ITEMS]
            if not items:
                continue
            dtype = deal_types.get(accn, "")
            noun = next((n for t, n, _ in DEAL_TYPES if t == dtype), "material agreement")
            words = {"1.01": f"signed a {noun}" if dtype else SEC_ITEMS["1.01"],
                     "1.02": (f"ended a {noun}" if dtype and "1.01" not in items else
                              "ended an agreement" if "1.01" in items else SEC_ITEMS["1.02"]),
                     "2.01": SEC_ITEMS["2.01"]}
            what = "; ".join(words[i] for i in items)
            detail = "8-K Item " + ", ".join(items)
            # A completed deal (2.01) that also delists the filer (3.01) means the filer
            # was the one bought. A change in shell status (5.06) marks a reverse merger;
            # a change in control (5.01) alone, a merger that changed control.
            raw = set(src.get("items") or [])
            if "2.01" in items and raw & {"3.01", "5.06", "5.01"}:
                taken_over = True
                # 5.06 first: a SPAC or shell merger also delists the old shell (3.01), but the
                # filer went public, it wasn't bought (Talawar Tx and JATT II, Dec 2026).
                what = ("completed a reverse merger" if "5.06" in raw else
                        "was acquired (completed merger)" if "3.01" in raw else "completed a merger; control changed")
                dtype = "M&A"
                detail = "8-K Item " + ", ".join(sorted(set(items) | (raw & {"3.01", "5.01", "5.06"})))
        else:
            if form not in ("S-1", "F-1"):
                continue
            what, detail = f"filed to go public ({form})", form
        company, ticker = _sec_name((src.get("display_names") or [""])[0])
        if NOT_BIOPHARMA.search(company):
            continue
        seen.add(accn)
        cik = str(int((src.get("ciks") or ["0"])[0] or 0))
        url = (f"https://www.sec.gov/Archives/edgar/data/{cik}/{accn.replace('-', '')}/{accn}-index.htm"
               if cik != "0" else f"https://efts.sec.gov/LATEST/search-index?q=%22{accn}%22")
        filed = src.get("file_date", "")
        dtype = ("M&A" if taken_over else deal_types.get(accn, "")) if kind == "deal" else "IPO"
        out.append({"cik": cik, "title": f"{company}: {what}",
                    "key": {"org": short_org(company), "what": what[0].upper() + what[1:], "acr": ticker,
                            "extra": dtype},
                    "url": url, "cite": accn,
                    "facts": [f for f in (company, detail, f"filed {filed}" if filed else "") if f],
                    "note": ""})
    return out


def _text(page: str) -> str:
    """A filing page as plain text."""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", page)))


# The buyer, as the merger 8-K defines it: "..., Merck KGaA, Darmstadt, Germany, a German
# corporation (“Parent”)". The name runs from the previous parenthesis (the end of
# another definition) to ", a/an <kind of entity> (“Parent”)", and may contain commas.
DEAL_PARENT = re.compile(r"\)\s*,?\s*([^()]{2,120}?),\s+an?\s+[^()]{3,90}?\(\s*(?:the\s*)?[“\"]\s*Parent\s*[”\"]")
DEAL_VALUE = re.compile(r"(?:enterprise valu(?:e|ation)|\bEV\b|equity value|transaction value|"
                        r"aggregate (?:purchase price|consideration)|valued at)"
                        r"[^.$€]{0,40}?(?:US)?\$\s?([\d.,]+)\s*(billion|million)", re.I)
DEAL_HEAD = re.compile(r"(?:US)?\$\s?([\d.,]+)\s*(billion|million)\s+acquisition", re.I)
DEAL_PER_SHARE = re.compile(r"right to receive (?:\([A-Za-z]\)\s*)?\$\s?([\d.,]+)\s+(?:per share\s+)?in cash|"
                            r"at a price of \$\s?([\d.,]+) per [Ss]hare,? net to the (?:seller|holder) in cash", re.I)
# A closing 8-K points back to the one that announced the deal: "Exhibit 2.1 to the
# Company's Current Report on Form 8-K filed on April 27, 2026".
DEAL_SIGNED_8K = re.compile(r"Form 8-K filed (?:with the SEC )?on ([A-Z][a-z]+ \d{1,2}, \d{4})")


def deal_terms(texts: list[str]) -> dict:
    """The buyer, deal value and price per share, as the filing states them, from the
    text of a completed-merger 8-K and its press release. Keys present only when found."""
    out = {}
    for t in texts:
        if "by" not in out and (m := DEAL_PARENT.search(t)):
            name = re.split(r"\b(?:with|among|between|by)\s+", m.group(1))[-1]   # "dated as of Nov 16, 2026, with Rosemont ..."
            out["by"] = _buyer(re.sub(r",?\s+(?:Inc|LLC|Ltd|Limited|Corp|Corporation|plc|N\.V|B\.V|S\.A|SE|AG|GmbH)\.?$",
                                      "", name.strip()))
        if "value" not in out and (m := DEAL_VALUE.search(t) or DEAL_HEAD.search(t)):
            n = float(m.group(1).replace(",", ""))     # as stated: "US$ 11.75 billion" stays $11.75B
            out["value"] = f"${n:g}{'B' if m.group(2).lower() == 'billion' else 'M'}"
        if "per_share" not in out and (m := DEAL_PER_SHARE.search(t)):
            out["per_share"] = f"${float((m.group(1) or m.group(2)).replace(',', '')):.2f} per share in cash"
    return out


def _fetch_text(url: str, ua: str, tries: int = 3) -> str:
    """A page from SEC. A dropped connection is retried: one lost read cost a week's
    lead story its buyer and deal value (Dec 2026)."""
    req = urllib.request.Request(url, headers={"User-Agent": ua})
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8", "ignore")
        except urllib.error.HTTPError as exc:
            if exc.code not in (429, 500, 502, 503, 504) or attempt == tries - 1:
                raise
        except (urllib.error.URLError, OSError):
            if attempt == tries - 1:
                raise
        time.sleep(2 * (attempt + 1))
    raise OSError(f"no response from {url}")


def filing_docs(index: str) -> list[str]:
    """The documents of an EDGAR filing, from its index page: the main form first (SEC
    links it through the inline-XBRL viewer, /ix?doc=...), then the exhibits."""
    main = re.findall(r'href="/ix\?doc=(/Archives/edgar/data/[^"]+?\.htm)"', index)
    rest = [d for d in re.findall(r'href="(/Archives/edgar/data/[^"]+?\.htm)"', index)
            if not d.endswith("-index.htm")]
    out = []
    for d in main + rest:
        if d not in out:
            out.append(d)
    return out


def deal_nature(text: str) -> str:
    """What an 8-K's Item 1.01 is really about, from its opening: "settlement" or
    "amendment", or "" for a new agreement. The phrase search that finds deal filings
    also matches filings that merely mention an old merger or license agreement."""
    i = text.find("Item 1.01")
    head = text[i:i + 600] if i >= 0 else text[:600]
    if re.search(r"\bsettlement\b|\bsettle(?:d|s)?\b", head, re.I):
        return "settlement"
    if re.search(r"\bamend(?:ed|ing|ment)\b|side letter|\bwaiver\b|earn-?out", head, re.I):
        return "amendment"
    return ""


_VOUCHER = re.compile(r"priority review voucher", re.I)
_MONEY = re.compile(r"\$\s?([\d.,]+)\s*(million|billion)", re.I)
_ACQUIREE = re.compile(r"Merger Sub(?: I)?[”\"]?\s*\)?\s*(will merge|shall merge|merged) with and into "
                       r"([A-Z][^,(“\"]{1,80}?)\s*(?:,|\(|\bwith\b)")


# A completed tender offer: ANI's "public cash offer ... to acquire all outstanding
# shares ... of Egetis Therapeutics AB (publ)" (Dec 2026).
_OFFER = re.compile(r"\b(?:tender|exchange|public|cash)\s+(?:cash\s+)?offer\b[^.]{0,80}?\bto acquire all\b[^.]{0,160}?\bof\s+"
                    r"([A-Z][^(“\"]{1,60}?)\s*\(", re.I)


def deal_kind(text: str, company: str) -> tuple[str, str]:
    """What a deal 8-K's Item 1.01 does when the phrase search can't tell: ("voucher",
    "sold a priority review voucher for $210M") for Arrowhead's sale of its PRV, or
    ("acquire", "agreed to acquire Neurelis") when the filer's merger sub merges into
    another company (Harmony). ("", "") otherwise."""
    i = min((j for j in (text.find("Item 1.01"), text.find("Item 2.01")) if j >= 0), default=0)
    head = text[i:i + 3000]
    if _VOUCHER.search(head[:800]):
        verb = "sold" if re.search(r"\bsell\b|\bsale\b", head[:800], re.I) else "bought"
        m = _MONEY.search(head)
        price = f" for ${float(m.group(1).replace(',', '')):g}{'B' if m.group(2).lower() == 'billion' else 'M'}" if m else ""
        return "voucher", f"{verb} a priority review voucher{price}"
    m = _OFFER.search(head)
    if m and company and not m.group(1).lower().startswith(company.lower()):
        # The defined short name ("Egetis") when the filing gives one: its text can split
        # words ("Eg etis Therapeutics AB").
        term = re.match(r"(?:\([^)]*\)\s*)*\(\s*[“\"]([^”\"]{2,40})[”\"]\s*\)", head[m.end() - 1:])
        return "acquire", f"acquired {term.group(1) if term else short_org(m.group(1))}"
    m = _ACQUIREE.search(head)
    if m:
        target = m.group(2).strip()
        if company and not target.lower().startswith(company.lower()) and target.lower() not in ("the company", "company"):
            return "acquire", (f"acquired {target}" if m.group(1) == "merged" else f"agreed to acquire {target}")
    return "", ""


_OPENING_TYPES = [
    ("M&A", r"agreement and plan of merger|merger agreement|asset purchase agreement|share purchase agreement|"
            r"business combination agreement|scheme of arrangement"),
    ("licensing", r"licen[cs]e agreement|collaboration agreement|collaboration and licen[cs]e|licen[cs]e and collaboration"),
    ("financing", r"underwriting agreement|securities purchase agreement|(?:standby )?(?:equity|stock) purchase agreement|"
                  r"sales agreement|equity distribution agreement|placement agency agreement|loan agreement|"
                  r"credit agreement|loan and security agreement|royalty purchase agreement|"
                  r"(?:convertible |unsecured |secured )?promissory notes?\b|convertible notes?\b|note purchase agreement"),
]


def opening_type(text: str) -> str:
    """The kind of agreement Item 1.01 opens with, the earliest named: Eledon's 8-K
    opens with an underwriting agreement (financing) though its exhibits mention a
    license; "" when the opening names none of them."""
    i = text.find("Item 1.01")
    head = text[i:i + 700] if i >= 0 else ""
    found = [(m.start(), kind) for kind, pat in _OPENING_TYPES for m in [re.search(pat, head, re.I)] if m]
    return min(found)[1] if found else ""


_PARTNER = re.compile(r"\bwith\s+([A-Z](?:[^()“”\"]|\([^()“”\"]{1,20}\)){2,120}?)\s*\([^()“”\"]{0,20}[“\"]")
_UPFRONT = re.compile(r"\$\s?([\d.,]+)\s*(million|billion)[^.;]{0,60}?\bup-?front\b|"
                      r"\bup-?front (?:cash )?payments? of \$\s?([\d.,]+)\s*(million|billion)", re.I)


def licensing_terms(text: str) -> str:
    """A licensing deal's partner and upfront payment, from Item 1.01: "licensing with
    Soufflé Therapeutics, $500M upfront" (Amgen). "" when the partner isn't named."""
    i = text.find("Item 1.01")
    if i < 0:
        return ""
    m = _PARTNER.search(text[i:i + 700])
    if not m:
        return ""
    partner = re.split(r"\s+and\s+(?=[A-Z])", m.group(1))[0]               # "Innovent Biologics (Suzhou) Co., Ltd. and ..."
    partner = short_org(re.sub(r"\s*\([^)]*\)", "", partner))
    out = f"licensing with {partner}"
    u = _UPFRONT.search(text[i:i + 8000])
    if u:
        amount, unit = (u.group(1), u.group(2)) if u.group(1) else (u.group(3), u.group(4))
        usd = float(amount.replace(",", "")) * (1e9 if unit.lower() == "billion" else 1e6)
        out += f", ${usd / 1e9:g}B upfront" if usd >= 1e9 else f", ${usd / 1e6:.3g}M upfront"
    return out


def credit_amendment(text: str) -> bool:
    """Item 1.01 amends a credit or loan agreement (ANI's, to allow an acquisition)."""
    i = text.find("Item 1.01")
    return bool(re.search(r"amend\w*[^.]{0,80}\b(?:credit|loan|financing) agreement", text[i:i + 600] if i >= 0 else "", re.I))


def refine_deal(item: dict, ua: str) -> None:
    """Read a deal filing's 8-K and relabel it when Item 1.01 is a settlement or an
    amendment of an earlier agreement rather than a new deal. Leaves it as is when the
    filing can't be read."""
    try:
        doc = next(iter(filing_docs(_fetch_text(item["url"], ua))), "")
        if not doc:
            return
        time.sleep(0.2)
        text = _text(_fetch_text("https://www.sec.gov" + doc, ua))
        nature = deal_nature(text)
    except Exception:  # noqa: BLE001 - keep the phrase-search label
        return
    k = item["key"]
    if not nature:
        kind, label = deal_kind(text, _org1(item))
        if kind == "voucher":
            k["what"], k["extra"] = label, ""
        elif kind == "acquire":
            k["what"], k["extra"] = label, "M&A"
        if kind:
            item["title"] = f"{item['facts'][0]}: {label}"
            return
        opening = opening_type(text)
        if opening and opening != k.get("extra"):        # Eledon's offering, TransCode's notes
            k["what"] = k["extra"] = opening
            item["title"] = f"{item['facts'][0]}: signed a {dict((t, n) for t, n, _ in DEAL_TYPES)[opening]}"
        if opening == "licensing" == k.get("extra"):      # only when Item 1.01 opens with the deal
            terms = licensing_terms(text)
            if terms:
                k["what"] = terms
                item["title"] = f"{item['facts'][0]}: {terms}"
        return
    noun = {"M&A": "M&A", "licensing": "licensing", "financing": "financing"}.get(k.get("extra", ""), "material")
    if nature == "amendment" and credit_amendment(text):
        k["what"], k["extra"] = "amended its credit agreement", "financing"
    elif nature == "settlement":
        k["what"], k["extra"] = "settlement agreement", ""
    elif nature == "amendment":
        k["what"] = f"amended {'an' if noun[0] in 'AEIOUaeiouM' else 'a'} {noun} agreement"   # "an M&A'
    else:
        return
    item["title"] = f"{item['facts'][0]}: {k['what']}"


_OUTSIDE = re.compile(r"\b(?:cannabis|marijuana|hemp|dispensar(?:y|ies)|mining)\b", re.I)


def completed_deal(item: dict, ua: str) -> None:
    """Item 2.01 on its own says only "completed an acquisition or sale": read which
    (Scholar Rock sold its priority review voucher to BioNTech; Jupiter acquired Vibes),
    and mark deals outside biopharma (Vireo Growth's cannabis merger) to drop."""
    try:
        docs = filing_docs(_fetch_text(item["url"], ua))
        text, release = "", ""
        if docs:
            time.sleep(0.2)
            text = _text(_fetch_text("https://www.sec.gov" + docs[0], ua))
        pr = next((d for d in docs[1:] if re.search(r"ex-?99", d, re.I)), "")
        if pr:
            time.sleep(0.2)
            release = _text(_fetch_text("https://www.sec.gov" + pr, ua))
    except Exception:  # noqa: BLE001
        return
    if len(_OUTSIDE.findall(text + " " + release)) >= 2:      # "a leading vertically integrated cannabis company"
        item["drop"] = True
        return
    kind, label = deal_kind(text, _org1(item))
    if kind:
        item["key"]["what"], item["key"]["extra"] = label, ("M&A" if kind == "acquire" else "")
        item["title"] = f"{item['facts'][0]}: {label}"


def spac_merger(item: dict, ua: str) -> None:
    """A reverse merger with a blank-check company (Talawar Tx and JATT II Acquisition
    Corp.) reads "went public via a SPAC merger"."""
    try:
        doc = next(iter(filing_docs(_fetch_text(item["url"], ua))), "")
        time.sleep(0.2)
        text = _text(_fetch_text("https://www.sec.gov" + doc, ua))[:20000] if doc else ""
    except Exception:  # noqa: BLE001
        return
    if "5.06" in item["facts"][1] and re.search(
            r"Business Combination Agreement|Acquisition Corp\.?\b|special purpose acquisition", text[:6000], re.I):
        item["key"]["what"] = "went public via a SPAC merger"
        item["title"] = f"{item['facts'][0]}: went public via a SPAC merger"
        return
    renamed = reverse_merger(text)
    if renamed:
        item["key"]["what"] = f"reverse merger; now {renamed}"
        item["title"] = f"{item['facts'][0]}: completed a reverse merger, renamed {renamed}"


def reverse_merger(text: str) -> str:
    """A public company that merges with a private one and takes its name (Fulcrum
    Therapeutics became Slate Medicines, Dec 2026): the new name, else ""."""
    m = re.search(r"changed its name to\s*[“\"]([^”\"]{2,80})[”\"]", text)
    if not (m and re.search(r"\bmerge[sd]? with and into\b|business combination", text, re.I)):
        return ""
    return short_org(m.group(1))


def already_public(item: dict, ua: str) -> bool | None:
    """Whether an S-1/F-1 filer is already a public company (it trades on an exchange
    or has filed annual or quarterly reports): then its registration is for a follow-on
    offering, not an IPO. None when SEC's records can't be read."""
    m = re.search(r"/edgar/data/(\d+)/", item.get("url", ""))
    if not m:
        return None
    try:
        data = json.loads(_fetch_text(f"https://data.sec.gov/submissions/CIK{int(m.group(1)):010d}.json", ua))
    except Exception:  # noqa: BLE001
        return None
    forms = (data.get("filings", {}).get("recent", {}) or {}).get("form", [])
    return bool(data.get("exchanges")) or any(f in ("10-K", "20-F", "10-Q", "40-F") for f in forms)


def acquisition_terms(item: dict, ua: str) -> dict:
    """For a filer that was acquired: read its 8-K and press-release exhibit for the
    deal's terms. {} when they can't be read or found (the item is still listed)."""
    try:
        docs = filing_docs(_fetch_text(item["url"], ua))[:4]           # the 8-K, then exhibits
        texts = []
        for d in docs:
            time.sleep(0.2)                                              # SEC's fair-access limit
            texts.append(_text(_fetch_text("https://www.sec.gov" + d, ua)))
        terms = deal_terms(texts)
        if "value" not in terms:      # the closing release may not restate it; the signing one does
            terms = {**deal_terms(_signing_texts(item, texts, ua)), **terms}
        return terms
    except Exception:  # noqa: BLE001 - the terms are extra; the record stands without them
        return {}


def signed_terms(item: dict, ua: str) -> dict:
    """For a company that signed a merger agreement: the buyer and price when the filer
    is the one being bought (Insmed's 8-K names Sanofi as "Parent" and $175.00 a share
    in cash). {} when the filer is the buyer or the terms can't be read. Kept apart
    from ``deal``, which is for acquisitions that have closed."""
    terms = acquisition_terms(item, ua)
    org = _org1(item)
    if not terms.get("by") or (org and terms["by"].lower().startswith(org)):
        return {}
    return {k: v for k, v in terms.items() if k in ("by", "per_share", "value")}


def _signing_texts(item: dict, texts: list[str], ua: str) -> list[str]:
    """The text of the 8-K (and its press release) that announced a merger, found from
    the date the closing 8-K cites for it. [] when it can't be found."""
    m = next((m for t in texts for m in [DEAL_SIGNED_8K.search(t)] if m), None)
    cik = re.search(r"/edgar/data/(\d+)/", item.get("url", ""))
    if not (m and cik):
        return []
    filed = datetime.strptime(m.group(1), "%B %d, %Y").date().isoformat()
    time.sleep(0.2)
    recent = json.loads(_fetch_text(f"https://data.sec.gov/submissions/CIK{int(cik.group(1)):010d}.json",
                                    ua))["filings"]["recent"]
    acc = next((a for f, d, a, it in zip(recent["form"], recent["filingDate"], recent["accessionNumber"],
                                         recent["items"]) if f == "8-K" and d == filed and "1.01" in it), "")
    if not acc:
        return []
    time.sleep(0.2)
    index = _fetch_text(f"https://www.sec.gov/Archives/edgar/data/{int(cik.group(1))}/"
                        f"{acc.replace('-', '')}/{acc}-index.htm", ua)
    out = []
    for d in filing_docs(index)[:4]:
        time.sleep(0.2)
        out.append(_text(_fetch_text("https://www.sec.gov" + d, ua)))
    return out


def _public_float(cik: str, ua: str) -> float:
    """A company's latest public float in USD, from its XBRL cover-page data: a public
    measure of size, used only to order the list (0 when unknown, e.g. a new filer)."""
    if not cik or cik == "0":
        return 0.0
    try:
        data = get_json(FLOAT_API.format(cik=cik.zfill(10)), headers={"User-Agent": ua},
                        timeout=30, not_found_ok=True)
    except HTTPJSONError:
        return 0.0
    finally:
        time.sleep(0.15)                  # SEC asks for at most 10 requests a second
    facts = [f for unit in (data.get("units") or {}).values() for f in unit if f.get("val")]
    if not facts:
        return 0.0
    return float(max(facts, key=lambda f: f.get("end", ""))["val"])


def money(usd: float) -> str:
    """$21.1B, $0.69B, $45M."""
    if usd >= 1e9:
        return f"${usd / 1e9:.1f}B"
    if usd >= 1e8:
        return f"${usd / 1e9:.2f}B"
    return f"${usd / 1e6:.0f}M"


def sec_label(item: dict) -> str:
    """What a filing is, in a few words: "M&A", "was acquired", "completed a reverse
    merger", "completed an acquisition or sale" (Item 2.01 covers both), "licensing",
    "financing", "IPO filing, S-1", "material agreement" or "ended an agreement"."""
    k, facts = item.get("key") or {}, item.get("facts") or []
    form = facts[1] if len(facts) > 1 else ""
    if (k.get("what") or "").startswith("registered an offering"):
        return k["what"]
    if (k.get("what") or "").startswith(("sold a priority", "bought a priority", "agreed to acquire", "acquired ",
                                         "went public", "amended its credit", "reverse merger")):
        return k["what"]        # read from the filing itself, more exact than the item numbers
    if not form.startswith("8-K"):
        return f"IPO filing, {form}" if form else "IPO filing"
    nums = re.findall(r"\d\.\d\d", form)
    if "2.01" in nums and "5.06" in nums:
        return k["what"] if (k.get("what") or "").startswith("went public") else "completed a reverse merger"
    if "2.01" in nums and "3.01" in nums:
        return "was acquired"
    if "2.01" in nums and "5.01" in nums:
        return "merger, control changed"
    if "2.01" in nums and "1.01" not in nums:
        return "completed an acquisition or sale"
    if (k.get("what") or "").startswith(("amended", "settlement", "sold a priority", "bought a priority",
                                         "agreed to acquire", "acquired ", "licensing with")):
        return k["what"]
    if k.get("extra") in ("M&A", "licensing", "financing"):
        return f"ended a {k['extra']} agreement" if nums == ["1.02"] else k["extra"]    # Aquestive's film license
    return "ended an agreement" if nums == ["1.02"] else "material agreement"


def sec_key(item: dict) -> dict:
    """The short form used in lists, slides and the newsletter: what = the label,
    cond = the company's public float, e.g. Insmed · M&A · $21.1B float."""
    k = item["key"]
    k["what"] = sec_label(item)
    k["cond"] = f"{money(item['size'])} float" if item.get("size") else ""
    return item


def sec_line(item: dict) -> str:
    """"Insmed (M&A, $21.1B float)"; for a company that was bought, the deal instead:
    "Bio-Techne (acquired by Merck KGaA, Darmstadt, Germany, $11.3B deal)"."""
    k = item.get("key") or {}
    d = item.get("deal") or item.get("terms") or {}
    if d.get("by"):
        how = "acquired by" if item.get("deal") else "to be acquired by"
        inner = ", ".join(x for x in (f"{how} {d['by']}", d.get("value") and f"{d['value']} deal") if x)
        return f"{k.get('org') or item['facts'][0]} ({inner})"
    inner = ", ".join(x for x in (k.get("what") or sec_label(item), k.get("cond")) if x)
    return f"{k.get('org') or item['facts'][0]} ({inner})"


def collect_sec(start: date, end: date) -> dict:
    """The week's biopharma deals (8-K Items 1.01, 1.02, 2.01) and IPO registrations
    (S-1, F-1) from EDGAR full-text search. SEC requires a contact email in the
    User-Agent: OPENBIONEWS_EDGAR_UA (the weekly workflow sets it from a secret)."""
    ua = os.environ.get("OPENBIONEWS_EDGAR_UA", "")
    if "@" not in ua:
        return {"error": "SEC needs a contact email: set OPENBIONEWS_EDGAR_UA"}
    week = {"dateRange": "custom", "startdt": str(start), "enddt": str(end)}
    # Each search on its own, so one failing (EDGAR sometimes answers a 500) leaves
    # the others' filings in the brief, with a note saying what's missing.
    searches = [("deal", "8-K", '"material definitive agreement"', "deal filings"),
                ("deal", "8-K", '"completion of acquisition"', "acquisition filings"),
                ("ipo", "S-1", '"initial public offering"', "S-1 IPO filings"),
                ("ipo", "F-1", '"initial public offering"', "F-1 IPO filings")]
    hits: dict[str, list] = {"deal": [], "ipo": []}
    failed, last_error = [], ""
    for kind, form, phrase, label in searches:
        try:
            hits[kind] += _efts({"q": phrase, "forms": form, **week}, ua)
        except HTTPJSONError as exc:
            failed.append(label)
            last_error = str(exc)[:200]
    if len(failed) == len(searches):
        return {"error": last_error}
    # What each 8-K is about, from the wording in its documents: one search per phrase,
    # first type wins. A failed search only leaves those filings unlabelled.
    deal_types: dict[str, str] = {}
    if hits["deal"]:
        for dtype, _, phrases in DEAL_TYPES:
            for phrase in phrases:
                try:
                    found = _efts({"q": phrase, "forms": "8-K", **week}, ua, max_pages=5)
                except HTTPJSONError:
                    continue
                for h in found:
                    deal_types.setdefault((h.get("_id") or "").partition(":")[0], dtype)
    items = parse_sec_hits(hits["deal"], "deal", deal_types)
    seen = {i["cite"] for i in items}
    items += [i for i in parse_sec_hits(hits["ipo"], "ipo") if i["cite"] not in seen]
    # Deals (M&A and licensing) first, then IPOs, other agreements and financings; within
    # each, larger companies first (public float, as filed with the SEC), then newest.
    for it in items:
        it["size"] = _public_float(it.pop("cik", ""), ua)
        if it["key"].get("extra") == "IPO" and already_public(it, ua):
            form = it["facts"][1] if len(it["facts"]) > 1 else ""
            it["key"]["what"], it["key"]["extra"] = f"registered an offering ({form})", "financing"
            it["title"] = f"{it['facts'][0]}: registered a follow-on offering ({form})"
        if it["key"].get("extra") in ("M&A", "licensing") and "2.01" not in it["facts"][1]:
            refine_deal(it, ua)
        if "2.01" in it["facts"][1] and re.search(r"5\.0[16]", it["facts"][1]):
            spac_merger(it, ua)         # a SPAC merger, or a reverse merger under the private company's name
        elif "2.01" in it["facts"][1] and not re.search(r"3\.01|5\.01|5\.06", it["facts"][1]):
            completed_deal(it, ua)
        if (it["key"].get("what") or "").lower().startswith("was acquired"):
            terms = acquisition_terms(it, ua)      # the buyer and the deal's value, as filed
            if terms:
                it["deal"] = terms
        elif it["key"].get("extra") == "M&A" and it["size"] >= 1e9 and "2.01" not in it["facts"][1]:
            agreed = signed_terms(it, ua)          # Insmed: to be acquired by Sanofi, $175.00 a share
            if agreed:
                it["terms"] = agreed
        sec_key(it)
    items = [it for it in items if not it.pop("drop", False)]          # e.g. a cannabis merger
    rank = {"M&A": 0, "licensing": 0, "IPO": 1, "": 2, "financing": 3}   # deals together, by size
    items.sort(key=lambda i: next((f for f in i["facts"] if f.startswith("filed ")), ""), reverse=True)
    items.sort(key=lambda i: (rank.get(i["key"].get("extra", ""), 3), -i["size"]))
    if failed:
        return {"total": len(items), "items": items,
                "note": f"SEC's search didn't answer for {', '.join(failed)}; those may be missing."}
    return {"total": len(items), "items": items}


def drop_repeats(brief: dict, earlier: list[dict]) -> dict:
    """Leave out records an earlier week already published in the same section, so no
    item appears in two issues. Only "stopped" can really repeat (it goes by the record's
    last update, which can change again a week later); the other sections go by dates
    that fall in one week. Each section notes how many it left out."""
    for key, sec in brief["sections"].items():
        if "items" not in sec:
            continue
        seen = {i["cite"] for b in earlier for i in (b.get("sections", {}).get(key, {}).get("items") or [])}
        keep = [i for i in sec["items"] if i["cite"] not in seen]
        dropped = len(sec["items"]) - len(keep)
        if dropped:
            sec["items"], sec["total"] = keep, sec["total"] - dropped
            sec["repeats_left_out"] = dropped
    return brief


# Sections whose records can continue a story from an earlier issue.
THREADS = ("new_trials", "results", "stopped", "approvals", "sec")


def _drug(item: dict) -> str:
    """The lead drug of a record ("Pelacarsen + Inclisiran" -> "Pelacarsen")."""
    return re.split(r" \+ | vs ", (item.get("key") or {}).get("what") or "")[0].strip()


# Words in a drug field that aren't the drug's name.
_DRUG_NOISE = {"placebo", "injection", "tablet", "tablets", "inhalation", "powder", "vaccine", "standard",
               "therapy", "treatment", "combination", "subcutaneous", "intravenous", "solution", "capsule",
               "capsules", "matching", "control", "chemotherapy", "background", "inhibitor", "inhibitors",
               # salts and vehicles: "pudexacianinium chloride" is not "phenylephrine ... chloride"
               "chloride", "hydrochloride", "sodium", "potassium", "calcium", "magnesium", "acetate",
               "sulfate", "phosphate", "citrate", "maleate", "mesylate", "tartrate", "succinate",
               "bromide", "fumarate", "besylate", "dextrose", "saline", "water", "extended", "release"}


def _lead_names(key: str, item: dict) -> set:
    """The lead drug's name words: "Risvutatug Rezetecan + Docetaxel" -> {risvutatug,
    rezetecan}; for an approval, its generic name ("venglustat", "denosumab-bcfi")."""
    k = item.get("key") or {}
    text = k.get("cond", "") if key == "approvals" else _drug(item)
    return {w for w in re.findall(r"[a-z][a-z0-9]{5,}", text.lower()) if w not in _DRUG_NOISE}


_AMBIGUOUS = {"merck"}       # first words that name more than one company


def _org1(item: dict) -> str:
    return (re.findall(r"[a-z0-9]+", ((item.get("key") or {}).get("org") or "").lower()) or [""])[0]


def _same_drug(key: str, it: dict, key2: str, other: dict) -> bool:
    """Whether two records are about the same drug. Names can differ between records
    ("Ris-Rez" in one, "Risvutatug Rezetecan" in another), so a lead drug that one
    record names in full and the other only in its title counts, for the same company."""
    a, b = _lead_names(key, it), _lead_names(key2, other)
    if a & b:
        return True
    if _org1(it) and _org1(it) == _org1(other):
        return bool((a and all(w in (other.get("title") or "").lower() for w in a))
                    or (b and all(w in (it.get("title") or "").lower() for w in b)))
    return False


def _thread(key: str, item: dict) -> tuple | None:
    """What makes two records the same story: the company for SEC filings, the company
    and lead drug otherwise. None when the record has no usable names."""
    org = ((item.get("key") or {}).get("org") or "").strip().lower()
    if not org:
        return None
    if key == "sec":
        return ("sec", org)
    drug = _drug(item).lower()
    return (key, org, drug) if drug else None


def mark_context(brief: dict, earlier: list[dict]) -> dict:
    """Note, on each record, how it connects to the rest of the brief:

    * ``thread``: the same company and drug (the same company, for SEC filings) in the
      same section of an earlier issue or earlier in this one, e.g. a third pelacarsen
      trial stopped in two weeks. {"n": how many so far including this one, "since": the first week's start}.
    * ``also``: the same trial in another section this week (it posted results and was
      stopped in the same week).

    Records are never dropped here; drop_repeats handles exact repeats."""
    weeks = sorted(earlier, key=lambda b: b["end"])
    secs = brief["sections"]

    def same_story(key, a, b):
        ta, tb = _thread(key, a), _thread(key, b)
        if ta is None or tb is None:
            return False
        return ta == tb or (key != "sec" and ta[1] == tb[1] and _same_drug(key, a, key, b))

    for key in THREADS:
        items = secs.get(key, {}).get("items") or []
        for pos, it in enumerate(items):
            if _thread(key, it) is None:
                continue
            before = [(b["start"], i.get("cite")) for b in weeks
                      for i in (b.get("sections", {}).get(key, {}).get("items") or []) if same_story(key, it, i)]
            n = len(before) + sum(1 for i in items[:pos] if same_story(key, it, i)) + 1
            if n > 1:      # an earlier issue, or earlier in this week (Amgen's two MariTide trials)
                it["thread"] = ({"n": n, "since": before[0][0]} if before
                                else {"n": n, "since": brief["start"], "this_week": True})
            else:
                it.pop("thread", None)
    # Links to other sections of earlier issues: the same drug approved, registered,
    # reported or stopped before (Sanofi's venglustat approved as Infilbray, then its
    # Phase 3 results), or a sponsor that filed a merger agreement (Insmed).
    drugs = ("new_trials", "results", "stopped", "approvals")
    for key in drugs:
        for it in secs.get(key, {}).get("items") or []:
            rel, seen = [], set()
            for b in reversed(weeks):                      # newest first
                bsecs = b.get("sections", {})
                for k2 in drugs:
                    if k2 == key:
                        continue
                    for j in bsecs.get(k2, {}).get("items") or []:
                        if (j.get("cite"), k2) in seen or not _same_drug(key, it, k2, j):
                            continue
                        if "approvals" not in (key, k2) and _org1(it) != _org1(j):
                            continue
                        seen.add((j.get("cite"), k2))
                        r = {"kind": k2, "week": b["start"], "cite": j.get("cite")}
                        if k2 == "approvals":
                            r["brand"] = (j.get("key") or {}).get("what") or j.get("title", "")
                            r["date"] = next((f[9:] for f in j.get("facts", []) if f.startswith("approved ")), "")
                        rel.append(r)
                for j in bsecs.get("sec", {}).get("items") or []:
                    if ((j.get("key") or {}).get("extra") == "M&A" and _org1(it) and _org1(it) == _org1(j)
                            and _org1(it) not in _AMBIGUOUS
                            and (j.get("cite"), "sec") not in seen):
                        seen.add((j.get("cite"), "sec"))
                        rel.append({"kind": "sec", "week": b["start"], "cite": j.get("cite"),
                                    "label": j.get("title", "").split(": ", 1)[-1],
                                    "date": next((f[6:] for f in j.get("facts", []) if f.startswith("filed ")), ""),
                                    "org": (j.get("key") or {}).get("org", ""),
                                    **({"terms": j["terms"]} if j.get("terms") else {})})
            if rel:
                it["related"] = rel[:2]
            else:
                it.pop("related", None)
    # A deal links back to what the bought company and the buyer did in earlier issues:
    # Rhythm's bivamelagon Phase 3 (week of Dec 7) before AstraZeneca agreed to buy it;
    # Rosemont's Arayhu approval before it closed on Aytu.
    for it in secs.get("sec", {}).get("items") or []:
        d = it.get("deal") or it.get("terms") or {}
        if (it.get("key") or {}).get("extra") != "M&A" and not d:
            continue
        who = [("target", _org1(it), (it.get("key") or {}).get("org", ""))]
        if d.get("by"):
            buyer = (re.findall(r"[a-z0-9]+", d["by"].lower()) or [""])[0]
            who.append(("buyer", buyer, d["by"]))
        rel, seen = [], set()
        for role, org, name in who:
            # "merck" is two companies (Merck KGaA bought Bio-Techne; Merck & Co. runs trials).
            if not org or org in _AMBIGUOUS:
                continue
            for b in reversed(weeks):
                # A big buyer's trials are its everyday business; its approvals are news
                # (Rosemont's Arayhu before it closed on Aytu).
                for k2 in (("approvals",) if role == "buyer" else drugs):
                    for j in b.get("sections", {}).get(k2, {}).get("items") or []:
                        if _org1(j) != org or (j.get("cite"), k2) in seen:
                            continue
                        seen.add((j.get("cite"), k2))
                        r = {"kind": k2, "week": b["start"], "cite": j.get("cite"), "role": role, "org": name,
                             "drug": (j.get("key") or {}).get("cond", "") if k2 == "approvals" else _drug(j)}
                        if k2 == "approvals":
                            r["brand"] = (j.get("key") or {}).get("what") or j.get("title", "")
                            r["date"] = next((f[9:] for f in j.get("facts", []) if f.startswith("approved ")), "")
                        rel.append(r)
        if rel:
            it["related"] = rel[:2]
        else:
            it.pop("related", None)
    where: dict = {}
    for key in ("new_trials", "results", "stopped"):
        for it in secs.get(key, {}).get("items") or []:
            where.setdefault(it.get("cite") or it.get("url"), []).append(key)
    for key in ("new_trials", "results", "stopped"):
        for it in secs.get(key, {}).get("items") or []:
            other = [k for k in where[it.get("cite") or it.get("url")] if k != key]
            if other:
                it["also"] = other
            else:
                it.pop("also", None)
    return brief


def distinct_overlap(brief: dict) -> int:
    """Trials counted in two sections this week (results and stopped, say)."""
    secs = with_all_sections(brief)["sections"]
    total = sum(secs[k].get("total", 0) for k in ("new_trials", "results", "stopped", "approvals", "recalls", "sec")
                if "error" not in secs[k])
    return total - distinct_records(brief)


def distinct_records(brief: dict) -> int:
    """The week's records counted once each: the six counts' sum, less the trials that
    appear in two sections in the same week."""
    secs = with_all_sections(brief)["sections"]
    total = sum(secs[k].get("total", 0) for k in ("new_trials", "results", "stopped", "approvals", "recalls", "sec")
                if "error" not in secs[k])
    seen, twice = set(), 0
    for k in ("new_trials", "results", "stopped"):
        for it in ([] if "error" in secs[k] else secs[k].get("items") or []):
            rid = it.get("cite") or it.get("url")
            twice += rid in seen
            seen.add(rid)
    return total - twice


def _ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _a(word: str) -> str:
    """"a" or "an" before a drug name: "an ulviprubart trial"."""
    return "an" if word[:1].lower() in "aeiou" else "a"


def _agreed(r: dict) -> str:
    """"agreed to be acquired by Sanofi for $175 a share", or the filing's own label."""
    t = r.get("terms") or {}
    if not t.get("by"):
        return r["label"]
    price = re.sub(r"\.00\b", "", re.sub(r"\s*per share in cash$", " a share", t.get("per_share") or ""))
    return f"agreed to be acquired by {_buyer(t['by'])}" + (f" for {price}" if price else "")


def context_notes(key: str, item: dict) -> list[str]:
    """Plain-language notes for a record's links to other records, e.g.
    ["3rd pelacarsen trial stopped since Nov 23", "also posted results this week"]."""
    out = []
    th = item.get("thread")
    if th:
        d = date.fromisoformat(th["since"])
        since = "this week" if th.get("this_week") else f"since {d:%b} {d.day}"
        drug = _drug(item)
        drug = drug if not drug.istitle() or " " in drug or "-" in drug or any(c.isdigit() for c in drug) else drug.lower()
        org = (item.get("key") or {}).get("org", "")
        out.append({"new_trials": f"{_ordinal(th['n'])} new {drug} Phase 3 {since}",
                    "results": f"{_ordinal(th['n'])} {drug} Phase 3 result {since}",
                    "stopped": f"{_ordinal(th['n'])} {drug} trial stopped {since}",
                    "approvals": f"{_ordinal(th['n'])} approval for {org} {since}",
                    "sec": f"{_ordinal(th['n'])} filing from {org} {since}"}[key])
    for other in item.get("also") or []:
        out.append({"new_trials": "also new this week", "results": "also posted results this week",
                    "stopped": "also stopped this week"}[other])
    name = _drug(item) if key != "approvals" else (item.get("key") or {}).get("cond", "")
    name = name.lower() if name.istitle() and " " not in name else name
    for r in item.get("related") or []:
        md = lambda iso: f"{date.fromisoformat(iso):%b} {date.fromisoformat(iso).day}"  # noqa: E731
        if r.get("role"):        # a deal's back-link: what the bought company or the buyer did before
            drug = r.get("drug") or ""
            drug = drug.lower() if drug.istitle() and " " not in drug else drug
            if r["kind"] == "approvals":
                out.append(f"{r['org']} won FDA approval for {r.get('brand', drug)}"
                           + (f" on {md(r['date'])}" if r.get("date") else ""))
            elif r["kind"] == "new_trials":
                out.append(f"{r['org']} registered a new {drug} Phase 3 week of {md(r['week'])}")
            elif r["kind"] == "results":
                out.append(f"{r['org']} posted {drug} Phase 3 results week of {md(r['week'])}")
            else:
                out.append(f"{r['org']} stopped {_a(drug)} {drug} trial week of {md(r['week'])}")
            continue
        if r["kind"] == "approvals":
            out.append(f"{name} approved as {r['brand']} on {md(r['date'])}" if r.get("date")
                       else f"{name} approved as {r['brand']}")
        elif r["kind"] == "sec":
            out.append(f"{r['org']} {_agreed(r)} (SEC filing, {md(r['date'])})" if r.get("date")
                       else f"{r['org']} {_agreed(r)} (SEC filing)")
        else:
            out.append({"new_trials": f"a new {name} Phase 3 listed week of {md(r['week'])}",
                        "results": f"{name} Phase 3 results posted week of {md(r['week'])}",
                        "stopped": f"{_a(name)} {name} trial stopped week of {md(r['week'])}"}[r["kind"]])
    return out


def collect(start: date, end: date) -> dict:
    sections = collect_trials(start, end)
    sections["approvals"] = collect_approvals(start, end)
    sections["sec"] = collect_sec(start, end)
    sections["recalls"] = collect_recalls(start, end)
    sections["fda_notices"] = collect_fda_notices(start, end)
    for sec in sections.values():
        if "items" in sec:
            sec["items"] = sec["items"][:MAX_ITEMS]
    return {"start": str(start), "end": str(end),
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "sections": sections}


# --------------------------------------------------------------------------- #
# Render
# --------------------------------------------------------------------------- #
# How each section's count reads in the summary chips, index and feed (one, many).
STAT_LABELS = {
    "new_trials": ("new Phase 3 trial", "new Phase 3 trials"),
    "results": ("Phase 3 trial with results", "Phase 3 trials with results"),
    "stopped": ("Phase 3 trial stopped", "Phase 3 trials stopped"),
    "approvals": ("FDA approval", "FDA approvals"),
    "sec": ("SEC deal or IPO filing", "SEC deals and IPO filings"),
    "recalls": ("Class I recall", "Class I recalls"),
    "fda_notices": ("FDA notice", "FDA notices"),
}


NOT_YET = "not part of the brief yet"


def with_all_sections(brief: dict) -> dict:
    """Weeks built before a section existed show it as "not part of the brief yet"
    rather than failing or reading as zero."""
    for key, _, _ in SECTIONS:
        brief["sections"].setdefault(key, {"error": NOT_YET})
    return brief


def stat(sections: dict, key: str, html_bold: bool = False) -> str:
    sec = sections.get(key) or {"error": NOT_YET}
    one, many = STAT_LABELS[key]
    if sec.get("error") == NOT_YET:
        return ""
    if "error" in sec:
        return f"{many}: unavailable"
    n = sec.get("total", 0)
    num = f"<b>{n}</b>" if html_bold else str(n)
    return f"{num} {html.escape(one if n == 1 else many) if html_bold else (one if n == 1 else many)}"


def week_label(brief: dict) -> str:
    s, e = date.fromisoformat(brief["start"]), date.fromisoformat(brief["end"])
    left = f"{s:%b} {s.day}" if s.year == e.year else f"{s:%b} {s.day}, {s.year}"
    right = f"{e.day}" if s.month == e.month else f"{e:%b} {e.day}"
    return f"{left}–{right}, {e.year}"


CSS = """
:root{--bg:#eeebe6;--panel:#f7f5f1;--ink:#29242d;--muted:#4f4655;--line:#d3cbd8;--accent:#65466f;
--rule:#c45335;--grid:rgba(101,70,111,.05)}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#1e1a22;--panel:#29232e;
--ink:#f4f1e8;--muted:#c9bfd0;--line:#43394a;--accent:#cfb2dc;--grid:rgba(244,241,232,.035)}}
*{box-sizing:border-box}
body{margin:0;background-color:var(--bg);color:var(--ink);font:16px/1.5 "IBM Plex Sans",-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif}
body::before{content:"";position:fixed;inset:0;z-index:-1;pointer-events:none;
background-image:linear-gradient(var(--grid) 1px,transparent 1px),linear-gradient(90deg,var(--grid) 1px,transparent 1px);
background-size:24px 24px}
h1,h2{font-family:Jost,"IBM Plex Sans",sans-serif}
main{max-width:820px;margin:0 auto;padding:24px 16px 48px}
a{color:var(--accent)}
.brand{font:700 1.15rem Jost,"IBM Plex Sans",sans-serif;text-decoration:none;color:var(--ink);
display:inline-flex;align-items:center;gap:.45rem;letter-spacing:-.01em}
.brand img{width:1.7rem;height:1.7rem}
h1{font-size:1.6rem;margin:.6rem 0 .2rem}
.sub{color:var(--muted);margin:0 0 1.2rem;font-size:.92rem}
.stats{display:flex;flex-wrap:wrap;gap:.5rem;margin:0 0 1.4rem;padding:0;list-style:none}
.stats li{background:var(--panel);border:1px solid var(--line);border-radius:3px;padding:.35rem .7rem;font-size:.85rem}
.stats b{font-size:1rem}
section{background:var(--panel);border:1px solid var(--line);border-left:3px solid var(--rule);border-radius:3px;padding:.9rem 1rem;margin:0 0 1rem}
h2{font-size:1.15rem;margin:0 0 .15rem}
.what{color:var(--muted);font-size:.85rem;margin:0 0 .6rem}
ol{margin:0;padding-left:1.3rem}
li{margin:.45rem 0}
ol a{text-decoration:none}
ol a:hover{text-decoration:underline}
.facts{color:var(--muted);font-size:.85rem}
.note{font-size:.85rem;margin-top:.1rem}
.ctx{font-size:.8rem;margin-top:.1rem;color:var(--accent);font-weight:600}
.empty,.err{color:var(--muted);font-size:.9rem;margin:0}
.err{color:#a83f29}
footer{color:var(--muted);font-size:.82rem;margin-top:1.6rem}
.weeks li{margin:.5rem 0}
"""


def _page(title: str, body: str, description: str, url: str = "", image: str = "") -> str:
    """``url`` is the page's own address (canonical, og:url); ``image`` its share card,
    defaulting to the site-wide one."""
    image = image or f"{SITE}og.png"
    canon = (f'<link rel="canonical" href="{html.escape(url)}">'
             f'<meta property="og:url" content="{html.escape(url)}">') if url else ""
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{html.escape(title)}</title>"
            f'<meta name="description" content="{html.escape(description)}">'
            f"{canon}"
            f'<meta property="og:type" content="article"><meta property="og:site_name" content="OpenBioNews">'
            f'<meta property="og:title" content="{html.escape(title)}">'
            f'<meta property="og:description" content="{html.escape(description)}">'
            f'<meta property="og:image" content="{html.escape(image)}">'
            '<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">'
            '<meta name="twitter:card" content="summary_large_image">'
            f'<link rel="alternate" type="application/rss+xml" title="OpenBioNews weekly brief" href="feed.xml">'
            f'<link rel="icon" href="{SITE}brand/favicon.svg" type="image/svg+xml">'
            '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
            '<link href="https://fonts.googleapis.com/css2?family=Jost:wght@500;600;700'
            '&family=IBM+Plex+Sans:wght@400;500;600&display=swap" rel="stylesheet">'
            f"<style>{CSS}</style></head><body><main>{body}</main></body></html>\n")


def _week_body(brief: dict) -> list[str]:
    """The week's count chips, its sections and the footer, shared by the week's own
    page and the brief's front page."""
    secs = brief["sections"]
    stats = "".join(f"<li>{x}</li>" for x in (stat(secs, k, html_bold=True) for k, _, _ in SECTIONS) if x)
    parts = [f'<ul class="stats">{stats}</ul>']
    for key, name, what in SECTIONS:
        sec = secs[key]
        parts.append(f'<section id="{key}"><h2>{html.escape(name)}</h2><p class="what">{html.escape(what)}</p>')
        if sec.get("error") == NOT_YET:
            parts.append('<p class="empty">Not part of the brief yet that week.</p>')
        elif "error" in sec:
            parts.append('<p class="err">This source couldn\'t be reached when the brief was built, '
                         "so this section is missing, not empty.</p>")
        elif not sec["items"]:
            parts.append('<p class="empty">None this week.</p>')
        else:
            parts.append("<ol>")
            for it in sec["items"]:
                facts = " · ".join(html.escape(f) for f in it["facts"])
                note = f'<div class="note">{html.escape(it["note"])}</div>' if it.get("note") else ""
                d = it.get("deal") or it.get("terms") or {}
                if d.get("by"):
                    lead = f"Acquired by {d['by']}" if it.get("deal") else f"To be acquired by {d['by']}"
                    terms = " · ".join(x for x in (lead, d.get("value") and f"{d['value']} deal",
                                                   d.get("per_share")) if x)
                    note += f'<div class="note">{html.escape(terms)} (from the filing)</div>'
                ctx = context_notes(key, it)
                if ctx:
                    note += f'<div class="ctx">{html.escape(" · ".join(ctx))}</div>'
                parts.append(f'<li><a href="{html.escape(it["url"])}">{html.escape(it["title"])}</a>'
                             f'<div class="facts">{facts} · {cite_html(it)}</div>{note}</li>')
            parts.append("</ol>")
            if sec["total"] > len(sec["items"]):
                parts.append(f'<p class="what">Showing {len(sec["items"])} of {sec["total"]}.</p>')
        if sec.get("note"):
            parts.append(f'<p class="err">{html.escape(sec["note"])}</p>')
        parts.append("</section>")
    return parts


def cite_html(item: dict) -> str:
    """The record's ID; linked to its source record when that differs from the main link
    (approvals: the openFDA record, there before Drugs@FDA publishes its page)."""
    cite = html.escape(item["cite"])
    if item.get("source_url"):
        return f'<a href="{html.escape(item["source_url"])}" title="openFDA record">{cite}</a>'
    return cite


def subscribe_text() -> str:
    """The one-line ask for a subscription, used in the post, the edition and the pages."""
    return ("New issue every Monday. Subscribe to the newsletter to get it in your inbox"
            + (f": {NEWSLETTER}" if NEWSLETTER else "."))


def _subscribe_link() -> str:
    return (f' · <a href="{html.escape(NEWSLETTER)}">Get it every Monday on LinkedIn</a>'
            if NEWSLETTER else "")


def _footer(brief: dict) -> str:
    return (f"<footer>Built automatically from ClinicalTrials.gov, openFDA, the Federal "
            f"Register and SEC EDGAR on {html.escape(brief['generated_at'][:10])}. Nothing here is "
            f"editorialised; check the linked record before relying on an item. Not investment "
            f'or medical advice. · <a href="{SITE}">OpenBioNews</a> (free, open source){_subscribe_link()}</footer>')


def _description(brief: dict) -> str:
    return (f"{week_label(brief)}: " + ", ".join(stat(brief["sections"], k) for k, _, _ in SECTIONS[:4])
            + ". Every item linked to its official record.")


def render_week(brief: dict, card: bool = False) -> str:
    """``card``: the week has its own share image in cards/ (tools/brief_card.py)."""
    label = week_label(brief)
    parts = [f'<a class="brand" href="{SITE}"><img src="{SITE}brand/favicon.svg" alt="">OpenBioNews</a>',
             "<h1>This week in biopharma records</h1>",
             f'<p class="sub">{html.escape(label)} · every item links to its official record · '
             f'<a href="./">latest and all weeks</a> · <a href="feed.xml">RSS</a></p>',
             *_week_body(brief), _footer(brief)]
    return _page(f"This week in biopharma records: {label}", "".join(parts), _description(brief),
                 url=f"{SITE}brief/{brief['end']}.html",
                 image=f"{SITE}brief/cards/{brief['end']}.png" if card else "")


def render_index(briefs: list[dict], card: bool = False, years: tuple = ()) -> str:
    """The brief's front page: the latest week in full, then every week. ``card``: the
    latest week has a share image. ``years``: years with a review page (tools/year_review.py)."""
    rows = "".join(
        f'<li><a href="{b["end"]}.html">{html.escape(week_label(b))}</a>'
        f'<div class="facts">' + html.escape(" · ".join(x for x in (stat(b["sections"], k) for k, _, _ in SECTIONS) if x))
        + "</div></li>"
        for b in briefs)
    intro = ("New industry Phase 3 trials, Phase 3 results, stopped trials (with the stated reason), "
             "original FDA approvals, Class I recalls and FDA notices, every item linked to its "
             "official record. Published every Monday.")
    if not briefs:
        body = (f'<a class="brand" href="{SITE}"><img src="{SITE}brand/favicon.svg" alt="">OpenBioNews</a><h1>This week in biopharma records</h1>'
                f'<p class="sub">{intro} <a href="feed.xml">RSS</a></p>')
        return _page("This week in biopharma records | OpenBioNews", body, intro, url=f"{SITE}brief/")
    latest = briefs[0]
    parts = [f'<a class="brand" href="{SITE}"><img src="{SITE}brand/favicon.svg" alt="">OpenBioNews</a>',
             "<h1>This week in biopharma records</h1>",
             f'<p class="sub"><b>{html.escape(week_label(latest))}</b> · {intro} '
             f'<a href="feed.xml">RSS</a> · <a href="{latest["end"]}.html">link to this week</a>'
             + "".join(f' · <a href="{y}.html">{y} in review</a>' for y in sorted(years, reverse=True)) + "</p>",
             *_week_body(latest),
             f'<section id="weeks"><h2>All weeks</h2><ol class="weeks">{rows}</ol></section>',
             _footer(latest)]
    return _page("This week in biopharma records | OpenBioNews", "".join(parts), _description(latest),
                 url=f"{SITE}brief/",
                 image=f"{SITE}brief/cards/{latest['end']}.png" if card else "")


def render_feed(briefs: list[dict], cards: dict | None = None) -> str:
    """RSS, newest first. Each item's description is the week's post text (the same as
    the LinkedIn draft), so an RSS-to-social tool can post it as is. ``cards`` maps a
    week's end date to the byte size of its portrait share image, attached as the
    item's enclosure."""
    cards = cards or {}

    def esc(s):
        return html.escape(s, quote=False)
    items = []
    for b in briefs[:20]:
        when = datetime.fromisoformat(b["generated_at"].replace("Z", "+00:00"))
        link = f"{SITE}brief/{b['end']}.html"
        image = (f'<enclosure url="{SITE}brief/cards/{b["end"]}-post.png" type="image/png" length="{cards[b["end"]]}"/>'
                 if b["end"] in cards else "")
        items.append(f"<item><title>{esc('This week in biopharma records: ' + week_label(b))}</title>"
                     f"<link>{link}</link><guid isPermaLink=\"true\">{link}</guid>"
                     f"<pubDate>{format_datetime(when)}</pubDate>"
                     f"<description>{esc(render_linkedin(b))}</description>{image}</item>")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0"><channel>'
            "<title>OpenBioNews weekly brief</title>"
            f"<link>{SITE}brief/</link>"
            "<description>This week in biopharma records, fully cited.</description>"
            + "".join(items) + "</channel></rss>\n")


def key_line(item: dict) -> str:
    """"Janssen: Aticaprant · Major Depressive Disorder (VENTURA-7)", falling back to
    the sponsor and a shortened title when a record has no usable key words."""
    k = item.get("key") or {}
    if "size" in item:                    # an SEC filing
        return sec_line(item)
    if not k.get("what"):
        return f"{item['facts'][0]}: {_short(item['title'])}"
    line = f"{k['org']}: {k['what']}" if k.get("org") else k["what"]
    if k.get("cond"):
        line += f" · {k['cond']}"
    if k.get("acr") and k["acr"] != k["what"]:
        line += f" ({k['acr']})"
    return line


def _short(text: str, n: int = 80) -> str:
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def _n(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"


def render_linkedin(brief: dict) -> str:
    """A plain-text draft to review and edit before posting. Facts only, no claims."""
    secs, label = brief["sections"], week_label(brief)

    def ok(key):
        return "error" not in secs.get(key, {"error": NOT_YET})

    def examples(key, n=2):
        return "".join(f"\n   – {key_line(i)}" + (f" ({'; '.join(context_notes(key, i))})" if context_notes(key, i) else "")
                       for i in secs[key]["items"][:n])

    dup = distinct_overlap(brief)
    lines = [f"This week in biopharma records ({label}): {distinct_records(brief)} records, each linked "
             "to its official source" + (f" ({_n(dup, 'trial is', 'trials are')} in two lists below, counted once)"
                                         if dup else ""), ""]
    if ok("new_trials"):
        t = secs["new_trials"]
        lines.append(f"• {_n(t['total'], 'new industry Phase 3 trial', 'new industry Phase 3 trials')}"
                     + (f", largest first:{examples('new_trials')}" if t["items"] else ""))
    if ok("results"):
        lines.append(f"• {_n(secs['results']['total'], 'industry Phase 3 trial', 'industry Phase 3 trials')}"
                     f" posted results{examples('results')}")
    if ok("stopped"):
        lines.append(f"• {_n(secs['stopped']['total'], 'industry Phase 3 trial', 'industry Phase 3 trials')}"
                     f" marked terminated, suspended or withdrawn{examples('stopped')}")
    if ok("approvals"):
        a = secs["approvals"]
        prio = [i for i in a["items"] if "priority review" in i["facts"]]
        named = "".join(f"\n   – {i['title']} ({i['facts'][1]}, {i['facts'][0]})" if len(i["facts"]) > 2
                        else f"\n   – {i['title']} ({i['facts'][0]})" for i in prio)
        late = sum(1 for i in a["items"] if i.get("late"))
        lines.append(f"• {_n(a['total'], 'original FDA approval', 'original FDA approvals')} (NDA/BLA)"
                     + ((", all from earlier weeks, newly in FDA's records" if late == a["total"]
                         else f", {late} of them from earlier weeks, newly in FDA's records") if late else "")
                     + (f", {len(prio)} with priority review:{named}" if prio else ""))
    if ok("sec"):
        lines.append(f"• {_n(secs['sec']['total'], 'biopharma SEC filing', 'biopharma SEC filings')}"
                     f" on deals or IPOs{examples('sec')}")
    if ok("recalls"):
        lines.append(f"• {_n(secs['recalls']['total'], 'Class I drug recall', 'Class I drug recalls')}")
    lines += ["", f"Every item links to its official record: {SITE}brief/{brief['end']}.html", "",
              subscribe_text(), "",
              "Built automatically from ClinicalTrials.gov, openFDA, the Federal Register and SEC EDGAR "
              "with OpenBioNews (free, open source). Check the record before relying on an item.",
              "", "#biotech #pharma #clinicaltrials #FDA #competitiveintelligence"]
    return "\n".join(lines)


def edition_titles(brief: dict) -> list[str]:
    """Title options for the newsletter edition: the week's numbers first, then one led
    by the largest new Phase 3 trial, then the plain series title. Facts only."""
    secs, label = brief["sections"], week_label(brief)
    short = label.rsplit(",", 1)[0]                        # "Nov 16–22"
    out = []
    parts = []
    for key, one, many in (("new_trials", "new Phase 3 trial", "new Phase 3 trials"),
                           ("stopped", "stopped", "stopped"),
                           ("approvals", "FDA approval", "FDA approvals")):
        sec = secs[key]
        if "error" not in sec and sec.get("total"):
            parts.append(f"{sec['total']} {one if sec['total'] == 1 else many}")
    if parts:
        out.append(f"{', '.join(parts)}: the week of {short}")
    new = secs["new_trials"]
    if "error" not in new and new.get("items"):
        top = new["items"][0]
        k = top.get("key") or {}
        n = next((f.split()[0] for f in top.get("facts", []) if f.endswith("participants")), "")
        if k.get("org") and n:
            cond = k.get("cond", "")
            if cond and not any(w.isupper() and len(w) > 1 for w in cond.split()):
                cond = cond.lower()                        # "myocardial infarction", but "COPD"
            what = f"{cond} trial" if cond else "Phase 3 trial"
            more = new["total"] - 1
            tail = f", and {more} more new Phase 3s" if more > 0 else ""
            out.append(f"{k['org']} starts a {n}-patient {what}{tail}: {short}")
    out.append(f"This week in biopharma records: {label}")
    return out


def highlights(brief: dict) -> list[tuple[str, str]]:
    """The week's standout records, for the top of the newsletter (what an email reader
    sees first): (text, url) for the largest new Phase 3 trial, the first partnering
    or M&A filing, the first priority-review approval and the largest stopped trial.
    Facts only, from the week's data."""
    secs = with_all_sections(brief)["sections"]

    def items(key):
        return [] if "error" in secs[key] else secs[key].get("items", [])

    def n(it):
        return next((f for f in it.get("facts", []) if f.endswith("participants")), "")

    out = []
    if items("new_trials"):
        it = items("new_trials")[0]
        out.append((f"Largest new Phase 3: {key_line(it)}" + (f", {n(it)}" if n(it) else ""), it["url"]))
    deal = next((i for i in items("sec") if (i.get("key") or {}).get("extra") in ("M&A", "licensing")), None)
    if deal:
        out.append((f"Deal: {sec_line(deal)}", deal["url"]))
    prio = next((i for i in items("approvals") if "priority review" in i.get("facts", [])), None)
    if prio:
        out.append((f"Approved (priority review): {key_line(prio)}", prio["url"]))
    if items("stopped"):
        it = items("stopped")[0]
        why = (it.get("note") or "").split(":", 1)[-1].strip()
        if len(why) > 80:                              # cut at a word, not mid-word
            why = why[:80].rsplit(" ", 1)[0].rstrip(",;") + "…"
        out.append((f"Stopped: {key_line(it)}" + (f" ({why})" if why else ""), it["url"]))
    return out


_NO_REASON = re.compile(r"^(?:|terminated|withdrawn|suspended|n/?a|none|other|"
                        r"no longer looking for participants)\.?$", re.I)


def _md(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d:%b} {d.day}"


def _buyer(name: str) -> str:
    """"Sun Pharmaceutical Holdings USA" -> "Sun Pharmaceutical": the acquiring vehicle's
    holding-company words, not the buyer readers know."""
    return re.sub(r",?\s+(?:Finance\s+(?:and|&)\s+)?Holdings(?:\s+(?:USA|US|America|Inc\.?))?$", "", name or "").strip()


def share_highlights(brief: dict) -> list[str]:
    """A few facts for the short post that shares a newsletter edition, in the order a
    reader cares about: the week's biggest acquisition, its biggest licensing deal with
    an upfront payment, a new medicine approved, the largest stopped trial (saying so
    when the record gives no reason), and the strongest follow-up from an earlier issue.
    Facts only; the author adds the asides."""
    secs = with_all_sections(brief)["sections"]
    items = lambda k: [] if "error" in secs[k] else secs[k].get("items") or []  # noqa: E731
    out = []
    # The week's biggest deal, closed or signed (AstraZeneca agreeing to buy Rhythm
    # outranks Rosemont closing on Aytu), by the size of the company bought.
    deals = sorted((i for i in items("sec") if (i.get("deal") or i.get("terms") or {}).get("by")),
                   key=lambda i: -(i.get("size") or 0))
    if deals:
        closed = bool(deals[0].get("deal"))
        d, org = (deals[0].get("deal") or deals[0]["terms"]), (deals[0].get("key") or {}).get("org") or deals[0]["facts"][0]
        price = re.sub(r"\.00\b", "", re.sub(r"\s*per share in cash$", " a share", d.get("per_share") or ""))
        value = f" ({d['value']} deal)." if d.get("value") else "."
        if closed:
            out.append(f"{_buyer(d['by'])} paid {price} for {org}{value}" if price
                       else f"{_buyer(d['by'])} completed its {d.get('value', '')} acquisition of {org}.".replace("  ", " "))
        else:
            out.append(f"{_buyer(d['by'])} agreed to buy {org}" + (f" for {price}" if price else "") + value)
    # The biggest licensing deal with a stated upfront payment, by the licensee's size
    # (Amgen and Soufflé, $500M upfront, Dec 2026).
    lic = sorted((i for i in items("sec") if re.match(r"licensing with .+, \$[\d.]+[MB] upfront$", (i.get("key") or {}).get("what") or "")),
                 key=lambda i: -(i.get("size") or 0))
    if lic:
        m = re.match(r"licensing with (.+), (\$[\d.]+[MB]) upfront$", lic[0]["key"]["what"])
        org = (lic[0].get("key") or {}).get("org") or lic[0]["facts"][0]
        out.append(f"{org} signed a licensing deal with {m.group(1)}, {m.group(2)} upfront.")
    # A new medicine approved: the first new molecular entity (priority reviews sort
    # first), saying so when it reached FDA's records after the last issue (Glemway).
    nme = next((i for i in items("approvals") if (i.get("key") or {}).get("kind") == "new molecular entity"), None)
    if nme:
        k = nme.get("key") or {}
        org = k.get("org") or nme["facts"][0]
        when = next((f[9:] for f in nme.get("facts", []) if f.startswith("approved ")), "")
        generic = f" ({k['cond']})" if k.get("cond") else ""
        on = f" on {_md(when)}" if when else ""
        out.append(f"FDA approved {org}{chr(39) if org.endswith('s') else chr(39) + 's'} {k.get('what') or nme['title']}{generic}{on}."
                   + (" It reached FDA's records after last week's issue." if nme.get("late") else ""))
    stopped = items("stopped")
    if stopped:
        it = stopped[0]                                   # largest by enrolment
        org = (it.get("key") or {}).get("org") or it["facts"][0]
        n = next((f.split()[0] for f in it["facts"] if f.endswith(" participants")), "")
        size = f"{n}-patient " if n else ""
        why = (it.get("note") or "").split(":", 1)[1].strip() if ":" in (it.get("note") or "") else ""
        status = (it.get("note") or "").split(":", 1)[0].strip().lower() or "stopped"
        verb = {"terminated": "ended", "withdrawn": "withdrew", "suspended": "paused"}.get(status, "stopped")
        lead = _drug(it)
        lead = (lead.lower() if lead.istitle() else lead) if lead and len(lead) <= 30 else ""
        what = f"its {size}{lead} trial" if lead else f"a {size}trial"
        if _NO_REASON.match(why):
            out.append(f"{org} {verb} {what} and gave no reason.")
        else:
            import brief_slides as bs                      # noqa: PLC0415 - brief_slides imports this module
            out.append(f"{org} {verb} {what} ({bs.short_reason(it['note'])}).")
    follow = None
    for rank in ("sec", "approvals", "thread"):
        for key in ("new_trials", "results", "stopped", "approvals"):
            for it in items(key):
                rel = [r for r in it.get("related") or [] if r["kind"] == rank]
                th = it.get("thread")
                if rel or (rank == "thread" and th and not th.get("this_week")):
                    follow = (key, it, rel[0] if rel else None)
                    break
            if follow:
                break
        if follow:
            break
    if follow:
        key, it, r = follow
        org = (it.get("key") or {}).get("org", "")
        drug = _drug(it) or (it.get("key") or {}).get("cond", "")
        words = [w for w in drug.split() if w.lower() not in _DRUG_NOISE]
        drug = " ".join(w.lower() if w.isalpha() and w.istitle() else w for w in words) or drug
        ext = re.search(r"\bextension\b|\bOLE\b|roll-?over|\blong-term\b.*\bpreviously (?:completed|participated|enrolled)\b|"
                        r"\bwho (?:have )?(?:previously )?completed (?:a|an|the)\b", it.get("title", ""), re.I)   # Sanofi's venglustat LTE
        did = {"new_trials": (f"registered a long-term extension of its {drug} Phase 3" if ext
                              else f"registered a new {drug} Phase 3"),
               "results": f"posted Phase 3 results for {drug}",
               "stopped": f"stopped a {drug} trial", "approvals": f"won FDA approval for {it.get('title', '')}"}[key]
        if r and r["kind"] == "sec":
            when = f" (SEC filing, {_md(r['date'])})" if r.get("date") else ""
            out.append(f"{org}, which {_agreed(r)}{when}, {did}.")
        elif r and r["kind"] == "approvals":
            when = f" on {_md(r['date'])}" if r.get("date") else ""
            out.append(f"{org} {did}, after its approval as {r['brand']}{when}.")
        else:
            same = [i for i in items(key) if i.get("thread") and (i.get("key") or {}).get("org") == org
                    and _drug(i) == _drug(it)]
            if key == "new_trials" and len(same) > 1:
                last = max(i["thread"]["n"] for i in same)
                out.append(f"{org} registered {len(same)} more {drug} Phase 3s: {last} since {_md(it['thread']['since'])}.")
            else:
                out.append(f"{org} {did}: its {_ordinal(it['thread']['n'])} since {_md(it['thread']['since'])}.")
    return out


def render_share(brief: dict, issue: int | None = None) -> str:
    """The short post that shares a newsletter edition on LinkedIn: the issue, three
    facts with room for the author's asides, and where the records are."""
    head = f"New issue #{issue} is here:" if issue else "New issue is here:"
    lines = [head, ""]
    highs = share_highlights(brief)
    for h in highs:
        lines += [h, ""]
    lines += [f"All {distinct_records(brief)} records, each linked to its source.", "", share_hashtags(highs)]
    return "\n".join(lines)


def share_hashtags(highs: list[str]) -> str:
    """Five hashtags for the share post, from what its lines are about: the two broad
    ones, then deals, FDA, trials, and the area of a named obesity or RNA story."""
    text = " ".join(highs).lower()
    tags = ["#biotech", "#pharma"]
    if re.search(r"\b(?:agreed to buy|paid|acquisition of)\b", text):
        tags.append("#mergersandacquisitions")
    if "licensing deal" in text:
        tags.append("#licensing")
    if "fda approved" in text:
        tags.append("#FDA")
    for pat, tag in ((r"semaglutide|tirzepatide|obesity|glp-1|cagrilintide", "#obesity"),
                     (r"\bsirna\b|\brna\b", "#RNA")):
        if re.search(pat, text):
            tags.append(tag)
    if re.search(r"\btrial\b|phase 3", text):
        tags.append("#clinicaltrials")
    return " ".join(tags[:5])


def render_edition(brief: dict, per_section: int = 3, issue: int | None = None) -> str:
    """The week as a LinkedIn newsletter edition: a page with the article (title,
    the week in numbers, the top records per section with links, and where to read
    the rest) and a button that copies it with its formatting, ready to paste into
    LinkedIn's article editor. Not indexed; it's a working page for the author."""
    secs, label = brief["sections"], week_label(brief)
    esc = html.escape
    page_url = f"{SITE}brief/{brief['end']}.html"
    nums = "".join(f"<li>{x}</li>" for x in (stat(secs, k, html_bold=True) for k, _, _ in SECTIONS) if x)
    tops = "".join(f'<li><a href="{esc(u)}">{esc(t)}</a></li>' for t, u in highlights(brief))
    art = ([f"<h2>This week's highlights</h2><ul>{tops}</ul>"] if tops else []) + [
           f"<p>The week of {esc(label)} in official records: what was registered, reported, "
           f"stopped, approved and recalled. Every item links to the record itself.</p>",
           f"<h2>The week in numbers</h2><ul>{nums}</ul>"]
    for key, name, what in SECTIONS:
        sec = secs[key]
        if key == "fda_notices" or "error" in sec or not sec["items"]:
            continue
        art.append(f"<h2>{esc(name)}</h2>")
        rows = []
        for it in sec["items"][:per_section]:
            head = key_line(it).lower()     # the bold line already names company, drug, condition
            facts = " · ".join(esc(f) for f in it["facts"][1:] if f.lower() not in head)
            facts = f"{facts} · {cite_html(it)}" if facts else cite_html(it)
            note = f"<br><em>{esc(_short(it['note'], 220))}</em>" if it.get("note") else ""
            rows.append(f'<li><a href="{esc(it["url"])}"><strong>{esc(key_line(it))}</strong></a>'
                        f"<br>{facts}{note}</li>")
        more = (f'<p>Plus {sec["total"] - per_section} more in <a href="{page_url}#{key}">the full brief</a>.</p>'
                if sec["total"] > per_section else "")
        art.append(f"<ul>{''.join(rows)}</ul>{more}")
    notices = 0 if "error" in secs.get("fda_notices", {"error": 1}) else secs["fda_notices"].get("total", 0)
    art.append(f'<h2>Read the full week</h2><p>All {distinct_records(brief)} records'
               + (f', plus {_n(notices, "FDA notice", "FDA notices")} from the Federal Register,' if notices else "")
               + f' with their sources: <a href="{page_url}">{page_url}</a></p>'
               f'<p>Built automatically from ClinicalTrials.gov, openFDA, the Federal Register and SEC EDGAR with '
               f'<a href="{SITE}">OpenBioNews</a>, free and open source. It also works inside AI '
               f'assistants (MCP), so they cite these records instead of guessing. Nothing here is '
               f'made up; check the linked record before relying on an item. Not investment '
               f'or medical advice.</p>')
    sub = (f'<a href="{esc(NEWSLETTER)}">subscribe to the newsletter</a>' if NEWSLETTER
           else "subscribe to the newsletter")
    art.insert(len(art) - 1, f"<h2>Get it every Monday</h2><p>A new issue every Monday, records "
                             f"only, each linked to its source: {sub} to get it in your inbox.</p>")
    title = f"This week in biopharma records: {label}"
    body = (f'<p><button id="copy" type="button">Copy article</button> <span id="ok"></span></p>'
            f'<section id="article">{"".join(art)}</section>'
            "<script>document.getElementById('copy').onclick=async()=>{const a=document.getElementById('article');"
            "try{await navigator.clipboard.write([new ClipboardItem({'text/html':new Blob([a.innerHTML],{type:'text/html'}),"
            "'text/plain':new Blob([a.innerText],{type:'text/plain'})})]);document.getElementById('ok').textContent='Copied.'}"
            "catch(e){const r=document.createRange();r.selectNodeContents(a);const s=getSelection();s.removeAllRanges();"
            "s.addRange(r);document.getElementById('ok').textContent='Selected: press Ctrl/Cmd+C.'}}</script>")
    page = _page(title, body, _description(brief))
    return page.replace("<head>", '<head><meta name="robots" content="noindex">', 1)


def render_author_notes(brief: dict, issue: int | None = None) -> str:
    """What only the author needs, kept off the public site: how to post the edition,
    the title options, the cover image and the share post (Markdown, for the weekly kit)."""
    end = brief["end"]
    titles = "\n".join(f"{n}. {t}" for n, t in enumerate(edition_titles(brief), 1))
    return (f"## Posting the edition\n\nLinkedIn → your newsletter → Create new edition. Upload the cover image, "
            f"paste the title, then open {SITE}brief/{end}-edition.html, click Copy article and paste into the body. "
            f"Attach the video or PDF from the weekly run in the post that shares it.\n\n"
            f"Cover image: docs/brief/cards/{end}.png ({SITE}brief/cards/{end}.png)\n\n"
            f"## Title options\n\n{titles}\n\n## Post that shares the edition\n\n{render_share(brief, issue)}\n")


def latest_summary(brief: dict) -> dict:
    """The newest week, as slides for the site's front tile. Counts are plain text;
    records carry key words ({lead, org, what, cond, acr, extra}) so the page can pick
    the longest version that fits the tile at the visitor's screen size."""
    secs = brief["sections"]

    def items(key, n):
        return [] if "error" in secs.get(key, {"error": NOT_YET}) else secs[key]["items"][:n]

    slides = [{"text": stat(secs, k)} for k in ("new_trials", "results", "approvals", "recalls")
              if "error" not in secs[k]]
    for lead, key, n in (("New Phase 3", "new_trials", 2), ("Results", "results", 2),
                         ("Approved", "approvals", 4), ("Stopped", "stopped", 2),
                         ("SEC", "sec", 2)):
        for i in items(key, n):
            k = dict(i.get("key") or {"what": _short(i["title"], 60)})
            d = i.get("deal") or i.get("terms") or {}
            if d.get("by"):                    # the deal, not the acquired company's float
                done = bool(i.get("deal"))
                k["what"], k["cond"] = (((f"acquired for {d['value']}" if done else f"to be acquired for {d['value']}"),
                                         f"by {d['by']}") if d.get("value")
                                        else ((f"acquired by {d['by']}" if done else f"to be acquired by {d['by']}"), ""))
            slides.append({"lead": lead, **{f: v for f, v in k.items() if v}})
    out = {"end": brief["end"], "label": week_label(brief), "url": f"{brief['end']}.html",
           "slides": slides}
    if NEWSLETTER:
        out["newsletter"] = NEWSLETTER
    return out


def render_sitemap(briefs: list[dict], years: tuple = ()) -> str:
    """The site's pages for search engines: the app, the brief index, every week and
    every year in review."""
    urls = [(SITE, ""), (f"{SITE}brief/", briefs[0]["generated_at"][:10] if briefs else "")]
    urls += [(f"{SITE}brief/{y}.html", "") for y in sorted(years, reverse=True)]
    urls += [(f"{SITE}brief/{b['end']}.html", b["generated_at"][:10]) for b in briefs]
    rows = "".join(f"<url><loc>{html.escape(u)}</loc>" + (f"<lastmod>{d}</lastmod>" if d else "") + "</url>"
                   for u, d in urls)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{rows}</urlset>\n')


def write_site(out: Path, sitemap: Path | None = None) -> list[dict]:
    """Rebuild every page from data/*.json. ``sitemap``: where to write sitemap.xml
    (the site root); main() passes docs/sitemap.xml for the published site."""
    briefs = sorted((with_all_sections(json.loads(p.read_text("utf-8"))) for p in (out / "data").glob("*.json")),
                    key=lambda b: b["end"], reverse=True)
    years = tuple(p.stem for p in (out / "year").glob("[0-9][0-9][0-9][0-9].json") if (out / f"{p.stem}.html").exists())
    cards = {b["end"]: (out / "cards" / f"{b['end']}-post.png").stat().st_size for b in briefs
             if (out / "cards" / f"{b['end']}-post.png").exists()}
    for b in briefs:
        (out / f"{b['end']}.html").write_text(
            render_week(b, card=(out / "cards" / f"{b['end']}.png").exists()), "utf-8")
    (out / "index.html").write_text(
        render_index(briefs, card=bool(briefs) and (out / "cards" / f"{briefs[0]['end']}.png").exists(), years=years),
        "utf-8")
    (out / "feed.xml").write_text(render_feed(briefs, cards), "utf-8")
    if briefs:   # the newest week as a LinkedIn newsletter edition, ready to paste
        for n, b in enumerate(briefs):          # every edition, so none keeps old author notes
            (out / f"{b['end']}-edition.html").write_text(render_edition(b, issue=len(briefs) - n), "utf-8")
    if sitemap:
        sitemap.write_text(render_sitemap(briefs, years), "utf-8")
    if briefs:
        (out / "latest.json").write_text(json.dumps(latest_summary(briefs[0]), indent=1,
                                                    ensure_ascii=False), "utf-8")
    return briefs


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--end", help="the Sunday the week ends on (YYYY-MM-DD)")
    ap.add_argument("--render-only", action="store_true", help="rebuild pages from data/*.json")
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--share", action="store_true",
                    help="print the post that shares the newest edition, and stop")
    ap.add_argument("--kit", action="store_true",
                    help="print the author's notes for the newest edition (posting steps, titles, cover, share post)")
    args = ap.parse_args(argv)
    out = Path(args.out)
    (out / "data").mkdir(parents=True, exist_ok=True)
    if args.kit:
        weeks = sorted((out / "data").glob("*.json"))
        print(render_author_notes(with_all_sections(json.loads(weeks[-1].read_text("utf-8"))), len(weeks)))
        return 0
    if args.share:
        weeks = sorted((out / "data").glob("*.json"))
        print(render_share(with_all_sections(json.loads(weeks[-1].read_text("utf-8"))), len(weeks)))
        return 0

    if not args.render_only:
        if args.end:
            end = date.fromisoformat(args.end)
            start = end - timedelta(days=6)
        else:
            start, end = last_full_week(datetime.now(timezone.utc).date())
        brief = collect(start, end)
        earlier = [json.loads(f.read_text("utf-8")) for f in sorted((out / "data").glob("*.json"))
                   if f.stem < str(end)]
        drop_repeats(brief, earlier)
        mark_context(brief, earlier)
        (out / "data" / f"{end}.json").write_text(json.dumps(brief, indent=1, ensure_ascii=False), "utf-8")
        failed = [k for k, s in brief["sections"].items() if "error" in s]
        for k in failed:
            print(f"::warning title=Weekly brief::{k} unavailable: {brief['sections'][k]['error']}",
                  file=sys.stderr)
        print(render_linkedin(brief))
    write_site(out, sitemap=out.parent / "sitemap.xml" if out == OUT else None)
    return 0


if __name__ == "__main__":
    sys.exit(main())
