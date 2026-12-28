"""Offline tests for the weekly brief (tools/weekly_brief.py).

The brief is published to the site and drafted for LinkedIn, so its filters must
hold: generics and supplements stay out of "new approvals", routine paperwork stays
out of FDA notices, and a source that couldn't be reached reads as "unavailable",
never as "none this week". Runs on canned payloads, no network.

Runs with pytest (``pytest``) or directly (``python tests/test_brief.py``).
"""

from __future__ import annotations

import re
import sys
import tempfile
import xml.dom.minidom
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import weekly_brief as wb  # noqa: E402
from openbionews.httputil import HTTPJSONError  # noqa: E402

START, END = date(2026, 11, 16), date(2026, 11, 22)


def _study(nct, title, sponsor="Acme", n=500, status="RECRUITING", why=None,
           drugs=("Semaglutide", "Placebo"), acronym=None):
    st = {"overallStatus": status}
    if why:
        st["whyStopped"] = why
    ident = {"nctId": nct, "briefTitle": title}
    if acronym:
        ident["acronym"] = acronym
    return {"protocolSection": {
        "identificationModule": ident,
        "armsInterventionsModule": {"interventions": [{"name": d} for d in drugs]},
        "sponsorCollaboratorsModule": {"leadSponsor": {"name": sponsor}},
        "designModule": {"enrollmentInfo": {"count": n}},
        "conditionsModule": {"conditions": ["Obesity"]},
        "statusModule": st}}


APPROVALS = {"results": [
    {"application_number": "NDA200001", "sponsor_name": "NUVALENT",
     "openfda": {"brand_name": ["NELKARMI"], "generic_name": ["NELADALKIB"]},
     "submissions": [{"submission_type": "ORIG", "submission_status": "AP",
                      "submission_status_date": "20261117", "review_priority": "PRIORITY"}]},
    {"application_number": "ANDA300001", "sponsor_name": "GENERICO",          # generic: out
     "openfda": {"brand_name": ["METFORMIN"]},
     "submissions": [{"submission_type": "ORIG", "submission_status": "AP",
                      "submission_status_date": "20261118"}]},
    {"application_number": "NDA200002", "sponsor_name": "OLDCO",              # matched only via
     "openfda": {"brand_name": ["OLDDRUG"]},                                  # a supplement: out
     "submissions": [{"submission_type": "ORIG", "submission_status": "AP",
                      "submission_status_date": "20190101"},
                     {"submission_type": "SUPPL", "submission_status": "AP",
                      "submission_status_date": "20261119"}]},
    {"application_number": "NDA200003", "sponsor_name": "NOBRAND",            # no brand name
     "products": [{"active_ingredients": [{"name": "EXAMPLINE"}]}],
     "submissions": [{"submission_type": "ORIG", "submission_status": "AP",
                      "submission_status_date": "20261120"}]},
]}
RECALLS = {"results": [{"recall_number": "D-0001-2027", "recalling_firm": "Firm <b>X</b>",
                        "product_description": "Injectable <script>alert(1)</script>",
                        "status": "Ongoing", "reason_for_recall": "Sterility."}]}
FEDREG = {"results": [
    {"title": "Agency Information Collection Activities; Submission for OMB Review",
     "type": "Notice", "publication_date": "2026-11-18", "document_number": "2026-1",
     "html_url": "https://www.federalregister.gov/d/2026-1"},
    {"title": "Oncology Drugs Advisory Committee; Notice of Meeting", "type": "Notice",
     "publication_date": "2026-11-19", "document_number": "2026-2",
     "html_url": "https://www.federalregister.gov/d/2026-2"}]}



def _hit(adsh, doc, form, sics, items=None, name="Acme Therapeutics Inc  (ACME)  (CIK 0001234567)",
         date="2026-11-18"):
    import re
    cik = (re.search(r"CIK (\d+)", name) or re.search(r"(0001234567)", "0001234567")).group(1)
    src = {"ciks": [cik], "display_names": [name], "form": form, "root_form": form,
           "file_date": date, "sics": sics}
    if items is not None:
        src["items"] = items
    return {"_id": f"{adsh}:{doc}", "_source": src}


EFTS_DEALS = [
    _hit("0001234567-26-000001", "d8k.htm", "8-K", ["2834"], ["1.01", "9.01"]),
    _hit("0001234567-26-000001", "ex10-1.htm", "8-K", ["2834"], ["1.01", "9.01"]),   # its exhibit
    _hit("0009999999-26-000002", "d8k.htm", "8-K", ["7372"], ["1.01"],
         name="Software Co  (SOFT)  (CIK 0009999999)"),                                # not biopharma
    _hit("0001234567-26-000003", "d8k.htm", "8-K", ["2836"], ["5.02"]),               # exec change
    _hit("0001234567-26-000004", "d8ka.htm", "8-K/A", ["2836"], ["1.01"]),            # amendment
    _hit("0007777777-26-000005", "d8k.htm", "8-K", ["2834"], ["1.01"],
         name="Greenland Mines Ltd  (GRML)  (CIK 0007777777)"),                       # a miner
    _hit("0008888888-26-000006", "d8k.htm", "8-K", ["2834"], ["1.01"],
         name="Smallcap Bio Inc  (SCB)  (CIK 0008888888)", date="2026-11-21"),        # a financing
]
FLOATS = {"0001234567": 2_000_000_000}                     # Acme is the larger company
# The wording searches that tell what kind of agreement each 8-K is about.
EFTS_TYPES = {'"license agreement"': ["0001234567-26-000001"],
              '"securities purchase agreement"': ["0008888888-26-000006"]}
EFTS_IPOS = [
    _hit("0005555555-26-000010", "ds1.htm", "S-1", ["2836"], name="NewBio Inc  (CIK 0005555555)",
         date="2026-11-20"),
    _hit("0005555555-26-000011", "ds1a.htm", "S-1/A", ["2836"], name="OtherBio Inc  (CIK 0005555556)"),
]


EFTS_FAIL: dict = {}      # form -> how many more times EDGAR answers it with a 500


def _efts(params):
    form = params.get("forms", "")
    if EFTS_FAIL.get(form):
        EFTS_FAIL[form] -= 1
        raise HTTPJSONError(f"HTTP 500 from efts.sec.gov ({form})")
    if form in ("S-1", "F-1"):
        assert params.get("q") == '"initial public offering"'
        hits = [h for h in EFTS_IPOS if h["_source"]["form"].startswith(form)]
    elif params.get("q") in EFTS_TYPES:
        hits = [{"_id": f"{adsh}:ex.htm", "_source": {}} for adsh in EFTS_TYPES[params["q"]]]
    else:
        hits = EFTS_DEALS if "material definitive" in params.get("q", "") else []
    return {"hits": {"total": {"value": len(hits)}, "hits": hits}}


def _router(fail_ct=False):
    def fake(url, params=None, **kw):
        if "clinicaltrials.gov" in url:
            if fail_ct:
                raise HTTPJSONError("HTTP 503 from clinicaltrials.gov")
            adv = (params or {}).get("filter.advanced", "")
            if "StudyFirstPostDate" in adv:
                return {"totalCount": 2, "studies": [_study("NCT1", "Big obesity trial", "Novo", 9000, acronym="STEP 9"),
                                                     _study("NCT2", "Small trial", "Lilly", 300)]}
            if "ResultsFirstPostDate" in adv:
                return {"totalCount": 0, "studies": []}
            return {"totalCount": 1, "studies": [_study("NCT3", "Stopped trial", "Pfizer",
                                                        status="TERMINATED", why="Futility")]}
        if "drugsfda" in url:
            return APPROVALS
        if "enforcement" in url:
            return RECALLS
        if "federalregister" in url:
            return FEDREG
        if "data.sec.gov" in url:                           # public float, by CIK
            cik = url.split("CIK")[1][:10]
            val = FLOATS.get(cik)
            return {} if val is None else {"units": {"USD": [{"end": "2026-06-30", "val": val},
                                                              {"end": "2025-06-30", "val": 1}]}}
        if "efts.sec.gov" in url:
            assert "@" in kw.get("headers", {}).get("User-Agent", ""), "SEC needs a contact email"
            return _efts(params or {})
        raise AssertionError(f"unexpected URL {url}")
    return fake


def _collect(ua="OpenBioNews-test test@example.com", **kw):
    import os
    orig, orig_ua, orig_sleep, orig_fetch = (wb.get_json, os.environ.get("OPENBIONEWS_EDGAR_UA"),
                                             wb.time.sleep, wb._fetch_text)

    def offline(url, ua):                         # filing pages: never fetched in tests
        raise OSError("offline test")
    wb.get_json, wb.time.sleep, wb._fetch_text = _router(**kw), (lambda s: None), offline
    if ua is None:
        os.environ.pop("OPENBIONEWS_EDGAR_UA", None)
    else:
        os.environ["OPENBIONEWS_EDGAR_UA"] = ua
    try:
        return wb.collect(START, END)
    finally:
        wb.get_json, wb.time.sleep, wb._fetch_text = orig, orig_sleep, orig_fetch
        if orig_ua is None:
            os.environ.pop("OPENBIONEWS_EDGAR_UA", None)
        else:
            os.environ["OPENBIONEWS_EDGAR_UA"] = orig_ua


def test_key_words_pick_company_drug_and_condition():
    assert wb.short_org("Janssen Research & Development, LLC") == "Janssen"
    assert wb.short_org("Bellus Health Inc. - a GSK company") == "Bellus Health"
    assert wb.short_org("Genzyme Corp A Sanofi Co") == "Genzyme"
    assert wb.key_drug(["Azithromycin Oral Tablet", "Placebo"]) == "Azithromycin"
    assert wb.key_drug(["Intervention 1", "Control"]) == ""          # no real drug named
    assert wb.key_drug(["Pirtobrutinib", "Venetoclax", "Rituximab"]) == "Pirtobrutinib + Venetoclax"
    assert wb.key_cond("Depressive Disorder, Major") == "Major Depressive Disorder"
    item = _collect()["sections"]["new_trials"]["items"][0]
    assert wb.key_line(item) == "Novo: Semaglutide · Obesity (STEP 9)"


def test_last_full_week():
    assert wb.last_full_week(date(2026, 11, 25)) == (START, END)   # Wednesday
    assert wb.last_full_week(date(2026, 11, 23)) == (START, END)   # the Monday it runs
    assert wb.last_full_week(date(2026, 11, 22)) == (date(2026, 11, 9), date(2026, 11, 15))


def test_approvals_keep_only_original_branded_approvals_in_the_week():
    items = _collect()["sections"]["approvals"]["items"]
    cites = [i["cite"] for i in items]
    assert cites == ["NDA200001", "NDA200003"]              # priority first; no ANDA, no supplement
    assert items[0]["title"] == "Nelkarmi" and "priority review" in items[0]["facts"]
    assert items[1]["title"] == "NDA200003"                 # no brand: the number, not "Nda200003"


def test_approvals_published_late_are_caught_the_next_week():
    # openFDA lags a few days: an approval from last Thursday appears only after last
    # week's brief ran. This week's brief lists it, marked, unless an issue already did.
    app = lambda no, d: {"application_number": no, "sponsor_name": "ACME", "products": [{"brand_name": "X" + no[-1]}],
                         "submissions": [{"submission_type": "ORIG", "submission_status": "AP",
                                          "submission_status_date": d}]}
    payload = {"results": [app("NDA300001", "20261118"), app("NDA300002", "20261112"), app("NDA300003", "20261030"),
                           app("BLA300004", "20261119")]}
    payload["results"][3]["submissions"][0]["submission_class_code"] = "TYPE 2"   # a biosimilar, coded wrongly
    orig, apps = wb.get_json, wb._sponsor_apps
    try:
        wb.get_json = lambda url, **kw: payload
        wb._sponsor_apps = lambda sponsor: 1
        sec = wb.collect_approvals(START, END)
    finally:
        wb.get_json, wb._sponsor_apps = orig, apps
    by = {i["cite"]: i for i in sec["items"]}
    assert set(by) == {"NDA300001", "NDA300002", "BLA300004"}   # 14 days back, not further
    assert by["BLA300004"]["key"]["kind"] == "" and "new active ingredient" not in by["BLA300004"]["facts"]
    assert "late" not in by["NDA300001"] and by["NDA300002"]["late"]
    assert "reached FDA's records after the last issue" in by["NDA300002"]["note"]
    brief = {"start": str(START), "end": str(END), "generated_at": "2026-11-30T00:00:00Z",
             "sections": {"approvals": sec}}
    draft = wb.render_linkedin(wb.with_all_sections(brief))
    assert "3 original FDA approvals (NDA/BLA), 1 of them from earlier weeks, newly in FDA's records" in draft
    earlier = [{"sections": {"approvals": {"items": [{"cite": "NDA300002"}]}}}]
    wb.drop_repeats(brief, earlier)                          # last week's issue already had it
    assert {i["cite"] for i in sec["items"]} == {"NDA300001", "BLA300004"} and sec["total"] == 2
    import brief_slides as bs
    late = [{"late": True, "facts": ["approved 2026-12-03"]}, {"late": True, "facts": ["approved 2026-12-04"]}]
    assert bs.approvals_note(late, False, 0) == "all approved Dec 3–4, published by FDA after the last issue"
    assert bs.approvals_note([{"facts": ["approved 2026-12-09"]}], False, 0) == "new drugs first"


def test_stopped_trials_must_have_a_recently_verified_status():
    # Monopar's two ALXN1840 trials stopped in 2023 (status verified 2024) and were
    # listed in Dec 2026 only because a new sponsor edited the records.
    seen = []
    orig = wb.get_json
    try:
        wb.get_json = lambda url, params=None, **kw: seen.append((params or {}).get("filter.advanced", "")) or {"studies": []}
        wb.collect_trials(START, END)
    finally:
        wb.get_json = orig
    stopped = next(q for q in seen if "TERMINATED" in q)
    assert "AREA[StatusVerifiedDate]RANGE[2026-05-17,MAX]" in stopped
    assert not any("StatusVerifiedDate" in q for q in seen if "TERMINATED" not in q)


def test_trial_sections_and_stopped_reason():
    secs = _collect()["sections"]
    assert [i["cite"] for i in secs["new_trials"]["items"]] == ["NCT1", "NCT2"]
    assert secs["new_trials"]["items"][0]["note"] == ""     # notes only for stopped trials
    assert secs["results"]["total"] == 0
    assert secs["stopped"]["items"][0]["note"] == "Terminated: Futility"


def test_fda_notices_drop_routine_paperwork():
    titles = [i["title"] for i in _collect()["sections"]["fda_notices"]["items"]]
    assert titles == ["Oncology Drugs Advisory Committee; Notice of Meeting"]


def test_unreachable_source_reads_as_unavailable_not_none():
    brief = _collect(fail_ct=True)
    page = wb.render_week(brief)
    assert "couldn't be reached" in page and "new Phase 3 trials: unavailable" in page
    draft = wb.render_linkedin(brief)
    assert "Phase 3" not in draft.split("Every item")[0]    # no made-up counts in the draft
    assert "FDA approvals" in draft


def test_pages_escape_record_text_and_feed_is_valid_xml():
    brief = _collect()
    page = wb.render_week(brief)
    assert "<script>alert(1)</script>" not in page and "&lt;script&gt;" in page
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        (out / "data").mkdir()
        import json
        (out / "data" / f"{END}.json").write_text(json.dumps(brief), "utf-8")
        briefs = wb.write_site(out)
        assert len(briefs) == 1 and (out / f"{END}.html").exists()
        xml.dom.minidom.parse(str(out / "feed.xml"))       # raises if malformed
        assert "1 Class I recall" in (out / "index.html").read_text("utf-8")
        latest = json.loads((out / "latest.json").read_text("utf-8"))   # the site's front tile
        assert latest["url"] == f"{END}.html" and latest["slides"][0] == {"text": "2 new Phase 3 trials"}
        assert {"lead": "Approved", "org": "Nuvalent", "what": "Nelkarmi", "cond": "neladalkib",
                "extra": "priority review"} in latest["slides"]
        assert {"lead": "New Phase 3", "org": "Novo", "what": "Semaglutide", "cond": "Obesity",
                "acr": "STEP 9"} in latest["slides"]


def test_linkedin_draft_is_plain_facts_with_correct_plurals():
    draft = wb.render_linkedin(_collect())
    assert "2 new industry Phase 3 trials" in draft and "1 industry Phase 3 trial marked" in draft
    assert "2 original FDA approvals (NDA/BLA), 1 with priority review" in draft
    assert "1 Class I drug recall\n" in draft
    assert f"brief/{END}.html" in draft


def test_every_place_the_brief_appears_asks_for_a_subscription():
    brief = _collect()
    old = wb.NEWSLETTER
    try:
        wb.NEWSLETTER = ""          # no link known: the ask is still made, with no dead link
        assert "Subscribe to the newsletter to get it in your inbox." in wb.render_linkedin(brief)
        assert "Get it every Monday" in wb.render_edition(brief)
        assert "on LinkedIn</a>" not in wb.render_week(brief)
        assert "newsletter" not in wb.latest_summary(brief)
        url = "https://www.linkedin.com/newsletters/example-1"
        wb.NEWSLETTER = url
        draft = wb.render_linkedin(brief)
        assert f"get it in your inbox: {url}" in draft
        assert draft.index(url) < draft.index("#biotech")
        assert f'<a href="{url}">subscribe to the newsletter</a>' in wb.render_edition(brief)
        assert f'<a href="{url}">Get it every Monday on LinkedIn</a>' in wb.render_week(brief)
        assert wb.latest_summary(brief)["newsletter"] == url
    finally:
        wb.NEWSLETTER = old


def test_sitemap_and_feed_carry_the_share_images():
    brief = _collect()
    import json
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "brief"
        (out / "data").mkdir(parents=True)
        (out / "data" / f"{END}.json").write_text(json.dumps(brief), "utf-8")
        wb.write_site(out, sitemap=Path(tmp) / "sitemap.xml")
        page = (out / f"{END}.html").read_text("utf-8")
        assert f'content="{wb.SITE}og.png"' in page            # no card yet: site-wide image
        assert f'rel="canonical" href="{wb.SITE}brief/{END}.html"' in page
        assert "<enclosure" not in (out / "feed.xml").read_text("utf-8")
        (out / "cards").mkdir()
        (out / "cards" / f"{END}.png").write_bytes(b"png")
        (out / "cards" / f"{END}-post.png").write_bytes(b"pngpng")
        wb.write_site(out, sitemap=Path(tmp) / "sitemap.xml")
        assert f'content="{wb.SITE}brief/cards/{END}.png"' in (out / f"{END}.html").read_text("utf-8")
        feed = (out / "feed.xml").read_text("utf-8")
        xml.dom.minidom.parseString(feed)
        assert f'brief/cards/{END}-post.png" type="image/png" length="6"' in feed
        assert "2 new industry Phase 3 trials" in feed           # the post text, ready to share
        sm = xml.dom.minidom.parse(str(Path(tmp) / "sitemap.xml"))
        locs = [n.firstChild.data for n in sm.getElementsByTagName("loc")]
        assert locs == [wb.SITE, f"{wb.SITE}brief/", f"{wb.SITE}brief/{END}.html"]


def test_share_images_show_total_counts_names_and_unavailable_sources():
    import brief_card as bc
    brief = _collect()
    brief["sections"]["recalls"] = {"error": "HTTP 503"}
    for kind in ("card", "post"):
        page = bc.card_html(brief, kind)
        w, h = bc.SIZES[kind]
        assert f"width:{w}px;height:{h}px" in page
        assert "<b>2</b><span>New Phase 3 trials</span>" in page
        assert "Class I recalls: unavailable" in page              # never shown as zero
        assert ">8</div><div class=\"lab\">biopharma records this week" in page   # 2+0+1+2+3, recalls left out
        assert "Nuvalent <i>· Nelkarmi</i>" in page
        assert "<script>" not in page.split("</style>")[1]          # record text is escaped
    assert bc.card_html(brief, "post").count("<li>") > bc.card_html(brief, "card").count("<li>")


def test_slides_follow_the_newsletter_and_skip_empty_sections():
    import brief_slides as bs
    brief = _collect()
    parts = [p for p, _ in bs.slides(brief)]
    assert parts == ["week", "new_trials", "stopped", "approvals", "sec_more"]   # no results, no M&A this week
    pages = dict(bs.slides(brief))
    assert "01 / 05" in pages["week"] and "Next · <b>New Phase 3</b>" in pages["week"]
    assert "05 / 05" in pages["sec_more"] and "Full brief" in pages["sec_more"]
    assert ">All 2<small>by enrolment" in pages["new_trials"]
    assert "licensing and IPOs first" in pages["sec_more"]
    brief["sections"]["sec"] = {"error": "HTTP 500"}
    assert [p for p, _ in bs.slides(brief)][-1] == "approvals"     # an unavailable section gets no slide
    assert "SEC deals &amp; IPO filings: unavailable" in bs.slides(brief)[0][1]


def test_slides_label_selections_and_mark_significant_records():
    import brief_slides as bs
    trial = lambda n, why="": {"key": {"org": "Acme", "what": "X"}, "facts": [f"{n:,} participants"], "note": why}
    assert bs.scope(5, 25) == "Top 5 of 25" and bs.scope(4, 4) == "All 4"
    assert bs.significant("new_trials", trial(10_000)) and not bs.significant("new_trials", trial(850))
    assert bs.significant("stopped", trial(9, "Terminated: futility at interim analysis"))
    assert not bs.significant("stopped", trial(9, "Terminated: business decision"))
    assert bs.significant("sec_more", {"size": 2.3e9}) and not bs.significant("sec", {"size": 7e7})
    brief = {"start": "2026-11-23", "end": "2026-11-29", "sections": {
        "new_trials": {"total": 25, "items": [trial(10_000)] + [trial(800 - i) for i in range(9)]}}}
    page = dict(bs.slides(brief))["new_trials"]
    assert ">Top 5 of 25<small>by enrolment" in page and "5,000+ participants" in page
    assert page.count('class="row hot"') == 1


def test_stop_reasons_and_drug_names_are_shortened_faithfully():
    import brief_slides as bs
    assert bs.short_reason("Terminated: The study was terminated early for futility following a "
                           "pre-planned interim analysis") == "futility at interim analysis"
    assert bs.short_reason("Terminated: The global population finished the study and was analyzed as "
                           "planned. The Japan extension was terminated early due to reassessment.") \
        == "Japan extension stopped early; main study completed"
    assert bs.short_reason("Terminated: Study terminated by sponsor following the outcome of the "
                           "Lp(a)HORIZON study (NCT04023552), which did not meet its primary endpoint") \
        == "after Lp(a)HORIZON missed its primary endpoint"
    assert bs.tidy_drug("co-administration of cefepime and nacubactam + co-administration of "
                        "aztreonam and nacubactam") == "cefepime/nacubactam + aztreonam/nacubactam"
    assert bs.tidy_drug("Pelacarsen + Inclisiran") == "Pelacarsen + Inclisiran"
    # A reason the sponsor rules out is not the reason, and is not highlighted.
    assert bs.short_reason("Terminated: Sponsor decision, unrelated to safety") == "sponsor decision"
    # Theravance, Dec 2026: "fully enrolled" is not an enrolment problem.
    assert bs.short_reason("Terminated: The study was fully enrolled, but the LTE Period of the study was "
                           "terminated early based on the primary results of the randomized withdrawal "
                           "Period of the study which completed previously.") == "extension stopped after the primary results"
    assert bs.short_reason("Terminated: Enrollment completed; sponsor decision") == "sponsor decision"
    assert not bs.significant("stopped", {"note": "Terminated: Sponsor decision, unrelated to safety"})
    alexion = ("Terminated: discontinued following an IDMC recommendation after a planned interim futility "
               "analysis. The decision was not safety-related, with no new concerns identified.")
    assert bs.short_reason(alexion) == "futility at interim analysis" and bs.significant("stopped", {"note": alexion})
    assert bs.short_reason("Suspended: The study has not enrolled any patients. The study design is "
                           "under discussion.") == "no patients enrolled"
    assert bs.short_reason("Withdrawn: Strategic change in development priorities.") == "business decision"
    assert bs.tidy_drug("RESPIRATORY SYNCYTIAL VIRUS PREFUSION F SUBUNIT VACCINE + HZ/su VACCINE") \
        == "Respiratory Syncytial Virus Prefusion F Subunit Vaccine + HZ/su Vaccine"
    assert bs.tidy_drug("SEP-363856") == "SEP-363856"


def test_newsletter_edition_is_paste_ready_and_not_indexed():
    page = wb.render_edition(_collect())
    assert '<meta name="robots" content="noindex">' in page and "Copy article" in page
    assert "<h2>The week in numbers</h2>" in page and "<b>2</b> new Phase 3 trials" in page
    assert f"brief/{END}.html" in page and "<script>alert(1)</script>" not in page.split("<script>document")[0]
    titles = wb.edition_titles(_collect())
    assert titles[0].startswith("2 new Phase 3 trials, 1 stopped, 2 FDA approvals: the week of Nov 16")
    assert titles[-1] == "This week in biopharma records: Nov 16–22, 2026"
    assert titles[0] not in page and titles[0] in wb.render_author_notes(_collect())   # titles go to the kit, not the site


def test_sec_section_keeps_biopharma_deals_and_ipos_once_each():
    sec = _collect()["sections"]["sec"]
    assert sec["total"] == 3, sec                             # the miner is left out
    deal, ipo, fin = sec["items"]                             # licensing, then IPOs, then financings
    assert ipo["title"] == "NewBio Inc: filed to go public (S-1)" and ipo["facts"][-1] == "filed 2026-11-20"
    assert fin["title"] == "Smallcap Bio Inc: signed a financing agreement"
    assert deal["title"] == "Acme Therapeutics Inc: signed a licensing or collaboration agreement"
    assert deal["key"] == {"org": "Acme", "what": "licensing", "cond": "$2.0B float",
                           "acr": "ACME", "extra": "licensing"}
    assert wb.key_line(deal) == "Acme (licensing, $2.0B float)"
    assert wb.key_line(ipo) == "NewBio (IPO filing, S-1)" and wb.key_line(fin) == "Smallcap Bio (financing)"
    assert "8-K Item 1.01" in deal["facts"] and deal["cite"] == "0001234567-26-000001"
    assert deal["url"] == ("https://www.sec.gov/Archives/edgar/data/1234567/000123456726000001/"
                           "0001234567-26-000001-index.htm")


def test_larger_companies_lead_within_each_deal_type():
    EFTS_TYPES['"securities purchase agreement"'].append("0001234567-26-000001")   # Acme: licensing wins
    try:
        two = [_hit("0008888888-26-000006", "d8k.htm", "8-K", ["2834"], ["1.01"],
                    name="Smallcap Bio Inc  (SCB)  (CIK 0008888888)", date="2026-11-21"),
               _hit("0001234567-26-000007", "d8k.htm", "8-K", ["2834"], ["1.01"], date="2026-11-17")]
        EFTS_DEALS.extend(two)
        EFTS_TYPES['"securities purchase agreement"'].append("0001234567-26-000007")
        fin = [i for i in _collect()["sections"]["sec"]["items"] if i["key"]["extra"] == "financing"]
        assert [i["cite"] for i in fin] == ["0001234567-26-000007", "0008888888-26-000006"]  # big, then new
        assert fin[0]["size"] == 2_000_000_000 and fin[1]["size"] == 0
    finally:
        del EFTS_DEALS[-2:]
        EFTS_TYPES['"securities purchase agreement"'][:] = ["0008888888-26-000006"]


def test_sec_labels_and_money():
    assert [wb.money(x) for x in (21.1e9, 3.4e9, 0.69e9, 45e6)] == ["$21.1B", "$3.4B", "$0.69B", "$45M"]
    item = {"key": {"extra": "M&A"}, "facts": ["X", "8-K Item 2.01", "filed 2026-11-23"]}
    assert wb.sec_label(item) == "completed an acquisition or sale"     # Item 2.01 covers both
    item["facts"][1] = "8-K Item 1.01, 2.01"
    assert wb.sec_label(item) == "M&A"
    # A filer whose control changed (5.01) or that was delisted (3.01) was the one bought.
    hit = _hit("0001140361-26-046493", "ef8k.htm", "8-K", ["2836"],
               ["1.02", "2.01", "3.01", "3.03", "5.01", "5.02", "5.03", "7.01", "9.01"],
               name="BIO-TECHNE Corp  (TECH)  (CIK 0000842023)")
    [bt] = wb.parse_sec_hits([hit], "deal")
    assert bt["key"]["what"] == "Was acquired (completed merger)" and bt["key"]["extra"] == "M&A"
    assert bt["facts"][1] == "8-K Item 1.02, 2.01, 3.01, 5.01"
    assert wb.sec_label(bt) == "was acquired"
    hit = _hit("0001193125-26-482130", "d8k.htm", "8-K", ["2836"],
               ["1.01", "2.01", "2.02", "3.03", "4.01", "5.01", "5.02", "5.03", "5.05", "5.06", "7.01", "9.01"],
               name="Remix Therapeutics, Inc.  (PASG)  (CIK 0001787297)")
    [rm] = wb.parse_sec_hits([hit], "deal")
    assert rm["key"]["what"] == "Completed a reverse merger" and wb.sec_label(rm) == "completed a reverse merger"
    assert wb._sec_name("INSMED Inc  (INSM)  (CIK 0001104506)") == ("Insmed Inc", "INSM")
    assert wb._sec_name("AIM ImmunoTech Inc.  (AIM)  (CIK 0000946644)")[0] == "AIM ImmunoTech Inc."


def test_non_biopharma_names_are_left_out():
    hits = [_hit("0001-26-5", "a.htm", "8-K", ["2834"], ["1.01"], name="Quantum Cyber N.V.  (QCB)  (CIK 0001)")]
    assert wb.parse_sec_hits(hits, "deal") == []


def test_approval_links_go_to_the_drugs_at_fda_page():
    nelkarmi = next(i for i in _collect()["sections"]["approvals"]["items"] if i["title"] == "Nelkarmi")
    assert nelkarmi["url"] == ("https://www.accessdata.fda.gov/scripts/cder/daf/index.cfm"
                               "?event=overview.process&ApplNo=200001")


def test_approvals_put_established_sponsors_first():
    orig = wb._sponsor_apps
    wb._sponsor_apps = lambda s: {"NOBRAND": 40}.get(s, 1)
    try:
        approvals = _collect()["sections"]["approvals"]["items"]
    finally:
        wb._sponsor_apps = orig
    assert approvals[0]["title"] == "Nelkarmi"                    # priority review first
    assert approvals[1]["cite"] == "NDA200003"                     # then the 40-application sponsor


def test_a_record_from_an_earlier_issue_is_not_repeated():
    last, this = _collect(), _collect()
    stopped = this["sections"]["stopped"]
    assert stopped["total"] == 1
    wb.drop_repeats(this, [last])                          # NCT3 was already in last week's
    assert stopped["items"] == [] and stopped["total"] == 0 and stopped["repeats_left_out"] == 1
    other = _collect()
    other["sections"]["stopped"]["items"][0]["cite"] = "NCT9"
    wb.drop_repeats(other, [last])                         # a different record stays
    assert other["sections"]["stopped"]["total"] == 1


def test_edition_opens_with_the_weeks_highlights():
    brief = _collect()
    tops = [t for t, _ in wb.highlights(brief)]
    assert tops[0].startswith("Largest new Phase 3: Novo: Semaglutide") and "9,000 participants" in tops[0]
    assert "Deal: Acme (licensing, $2.0B float)" in tops
    assert any(t.startswith("Approved (priority review): Nuvalent") for t in tops)
    assert any(t.startswith("Stopped: ") and "(Futility)" in t for t in tops)
    page = wb.render_edition(brief)
    assert page.index("This week's highlights") < page.index("The week in numbers")


def test_sec_titles_name_the_deal_type_once():
    hits = [_hit("0001-26-9", "a.htm", "8-K", ["2834"], ["1.01", "1.02", "2.01"])]
    item, = wb.parse_sec_hits(hits, "deal", {"0001-26-9": "M&A"})
    assert item["title"] == ("Acme Therapeutics Inc: signed a merger or acquisition agreement; "
                             "ended an agreement; completed an acquisition or sale")
    item, = wb.parse_sec_hits([_hit("0001-26-8", "a.htm", "8-K", ["2834"], ["1.02"])], "deal",
                              {"0001-26-8": "licensing"})
    assert item["title"] == "Acme Therapeutics Inc: ended a licensing or collaboration agreement"


def test_sec_retries_a_server_error_then_keeps_what_it_has():
    EFTS_FAIL.clear()
    EFTS_FAIL["S-1"] = 1                                  # one 500, then fine: retried
    sec = _collect()["sections"]["sec"]
    assert sec["total"] == 3 and "note" not in sec
    EFTS_FAIL["S-1"] = 9                                  # keeps failing: deals stay, note says so
    sec = _collect()["sections"]["sec"]
    EFTS_FAIL.clear()
    assert [i["title"] for i in sec["items"]] == ["Acme Therapeutics Inc: signed a licensing or collaboration agreement",
                                                  "Smallcap Bio Inc: signed a financing agreement"]
    assert "S-1 IPO filings" in sec["note"]
    brief = _collect()
    brief["sections"]["sec"] = sec
    assert "S-1 IPO filings; those may be missing." in wb.render_week(brief)
    EFTS_FAIL.update({"8-K": 9, "S-1": 9, "F-1": 9})       # nothing answers: unavailable
    sec = _collect()["sections"]["sec"]
    EFTS_FAIL.clear()
    assert "HTTP 500" in sec["error"]


def test_sec_without_a_contact_email_reads_as_unavailable():
    brief = _collect(ua=None)
    assert "contact email" in brief["sections"]["sec"]["error"]
    assert wb.stat(brief["sections"], "sec") == "SEC deals and IPO filings: unavailable"
    assert "biopharma SEC filing" not in wb.render_linkedin(brief)


def test_sec_format_change_is_an_error_not_an_empty_week():
    hits = [{"_id": "0001-26-1:a.htm", "_source": {"form": "8-K", "items": ["1.01"]}}]
    try:
        wb.parse_sec_hits(hits, "deal")
    except HTTPJSONError as exc:
        assert "industry codes" in str(exc)
    else:
        raise AssertionError("missing sics should raise, not return an empty week")


def test_weeks_before_the_sec_section_still_render():
    brief = _collect()
    del brief["sections"]["sec"]
    wb.with_all_sections(brief)
    page = wb.render_week(brief)
    assert "Not part of the brief yet that week." in page and "unavailable" not in page.split("<section")[0]



def bs_overlap(brief):
    import brief_slides as bs
    return bs.overlap_note(brief)


def test_continuations_and_same_week_repeats_are_noted():
    def trial(cite, org, what, n=100, why=""):
        return {"cite": cite, "url": f"https://clinicaltrials.gov/study/{cite}", "title": what,
                "key": {"org": org, "what": what}, "facts": [org, f"{n} participants"], "note": why}
    wk1 = {"start": "2026-11-23", "end": "2026-11-29", "sections": {
        "stopped": {"total": 2, "items": [trial("NCT1", "Novartis", "Pelacarsen"),
                                          trial("NCT2", "Novartis", "Pelacarsen + Inclisiran")]},
        "sec": {"total": 1, "items": [{"cite": "A1", "url": "u1", "title": "x", "size": 6.9e8, "facts": ["ImmunityBio", "8-K"],
                                      "key": {"org": "ImmunityBio", "what": "licensing", "extra": "licensing", "cond": "$0.69B float"}}]}}}
    wk2 = {"start": "2026-11-30", "end": "2026-12-06", "sections": {
        "results": {"total": 1, "items": [trial("NCT9", "InflaRx", "vilobelimab")]},
        "stopped": {"total": 2, "items": [trial("NCT3", "Novartis", "Pelacarsen", 4309),
                                          trial("NCT9", "InflaRx", "vilobelimab", why="Terminated: futility")]},
        "sec": {"total": 1, "items": [{"cite": "A2", "url": "u2", "title": "y", "size": 6.9e8, "facts": ["ImmunityBio", "8-K"],
                                      "key": {"org": "ImmunityBio", "what": "M&A", "extra": "M&A", "cond": "$0.69B float"}}]},
        "new_trials": {"total": 0, "items": []}, "approvals": {"total": 0, "items": []},
        "recalls": {"total": 0, "items": []}}}
    wb.mark_context(wk2, [wk1])
    s = wk2["sections"]
    assert wb.context_notes("stopped", s["stopped"]["items"][0]) == ["3rd pelacarsen trial stopped since Nov 23"]
    assert wb.context_notes("stopped", s["stopped"]["items"][1]) == ["also posted results this week"]
    assert wb.context_notes("results", s["results"]["items"][0]) == ["also stopped this week"]
    assert wb.context_notes("sec", s["sec"]["items"][0]) == ["2nd filing from ImmunityBio since Nov 23"]
    assert wb.distinct_records(wk2) == 3                     # 1 + 2 + 1 SEC, less the trial counted twice
    assert wb.distinct_overlap(wk2) == 1
    assert bs_overlap(wk2) == "1 trial is in two tiles, counted once"   # the tiles add to 4, the total says 3
    assert "(1 trial is in two lists below, counted once)" in wb.render_linkedin(wk2).splitlines()[0]
    assert "All 3 records with their sources" in wb.render_edition(wk2)
    assert "3 records" in wb.render_linkedin(wk2).splitlines()[0]
    assert "(3rd pelacarsen trial stopped since Nov 23)" in wb.render_linkedin(wk2)
    import brief_slides as bs
    page = dict(bs.slides(wk2))["stopped"]
    assert ">3rd since Nov 23<" in page and ">also posted results<" in page
    wb.mark_context(wk1, [])                                 # a repeat within the week is noted as such
    first, second = wk1["sections"]["stopped"]["items"]
    assert "thread" not in first and wb.context_notes("stopped", second) == ["2nd pelacarsen trial stopped this week"]


def test_acquired_company_shows_the_deal_not_its_float():
    intro = ("Agreement and Plan of Merger, by and among Bio-Techne Corporation, a Minnesota corporation "
             "(the “ Company ”), Merck KGaA, Darmstadt, Germany, a German corporation with general partners "
             "(“ Parent ”), and EMD Holdings NewCo. Each share was converted into the right to receive $73.00 in cash.")
    release = ("Merck KGaA, Darmstadt, Germany, Completes US$ 11.3 Billion Acquisition of Bio-Techne ... "
               "for an enterprise value of approximately US$ 11.3 billion (€ 9.9 billion).")
    terms = wb.deal_terms([intro, release])
    assert terms == {"by": "Merck KGaA, Darmstadt, Germany", "value": "$11.3B",
                     "per_share": "$73.00 per share in cash"}
    item = {"title": "Bio-Techne Corp: was acquired", "url": "u", "cite": "c", "size": 9.1e9, "deal": terms,
            "facts": ["Bio-Techne Corp", "8-K Item 1.02, 2.01, 3.01, 5.01", "filed 2026-12-02"],
            "key": {"org": "Bio-Techne", "what": "was acquired", "acr": "TECH", "extra": "M&A", "cond": "$9.1B float"}}
    assert wb.sec_line(item) == "Bio-Techne (acquired by Merck KGaA, Darmstadt, Germany, $11.3B deal)"
    import brief_slides as bs
    org, what, cond, right = bs.fields("sec", item)
    assert (what, right, cond) == ("acquired by Merck KGaA, Darmstadt, Germany", "TECH · $11.3B deal",
                                   "$73.00 per share in cash")
    assert "$9.1B" not in right
    assert wb.deal_terms(["no merger terms here"]) == {}


CASES_VERSUS = [
    ("Risvutatug Rezetecan + Docetaxel", "EMBOLD Prostate-304: A Study of Risvutatug Rezetecan Versus Docetaxel in Participants",
     "Risvutatug Rezetecan vs Docetaxel"),
    ("IBI354 + T-DM1", "A Clinical Study Comparing IBI354 Versus Trastuzumab Emtansine (T-DM1) as Adjuvant Therapy", "IBI354 vs T-DM1"),
    ("Enicepatide + Semaglutide", "Effects of Enicepatide Versus Semaglutide in Participants With Type 2 Diabetes",
     "Enicepatide vs Semaglutide"),
    ("Ceralasertib + Durvalumab", "Ceralasertib Plus Durvalumab Versus Docetaxel in NSCLC", "Ceralasertib + Durvalumab"),
    ("Zaltenibart + C5 Inhibitor", "Zaltenibart Compared With C5 Inhibitor Treatment in PNH", "Zaltenibart vs C5 Inhibitor"),
    ("Pelacarsen + Inclisiran", "Lp(a) Lowering Study of Pelacarsen (TQJ230) With Background Inclisiran", "Pelacarsen + Inclisiran"),
]


def test_share_post_for_the_newsletter_edition():
    # Issue #4, as the author shared it: the deal, the biggest stop, the follow-up.
    brief = {"start": "2026-12-07", "end": "2026-12-13", "generated_at": "2026-12-14T00:00:00Z", "sections": {
        "sec": {"total": 2, "items": [
            {"cite": "S1", "url": "u1", "title": "Organon & Co.: was acquired", "size": 2.5e9, "facts": ["Organon & Co.", "8-K Item 2.01"],
             "key": {"org": "Organon", "what": "was acquired", "extra": "M&A"},
             "deal": {"by": "Sun Pharmaceutical Holdings USA", "value": "$11.75B", "per_share": "$14.00 per share in cash"}}]},
        "stopped": {"total": 1, "items": [
            {"cite": "NCT05636176", "url": "u2", "title": "HERMES", "facts": ["Novo Nordisk A/S", "4,874 participants", "Heart Failure"],
             "key": {"org": "Novo Nordisk", "what": "Ziltivekimab"}, "note": "Terminated: No longer looking for participants."}]},
        "new_trials": {"total": 1, "items": [
            {"cite": "NCT07987382", "url": "u3", "title": "A Phase 3 Study of TPIP in PAH", "facts": ["Insmed Incorporated", "344 participants"],
             "key": {"org": "Insmed", "what": "Treprostinil Palmitil Inhalation Powder"},
             "related": [{"kind": "sec", "week": "2026-11-23", "cite": "A1", "label": "signed a merger or acquisition agreement",
                          "date": "2026-11-24", "org": "Insmed", "terms": {"by": "Sanofi", "per_share": "$175.00 per share in cash"}}]}]}}}
    text = wb.render_share(brief, 4)
    assert text.splitlines()[0] == "New issue #4 is here:"
    assert "Sun Pharmaceutical paid $14 a share for Organon ($11.75B deal)." in text
    assert "Novo Nordisk ended its 4,874-patient ziltivekimab trial and gave no reason." in text
    assert ("Insmed, which agreed to be acquired by Sanofi for $175 a share (SEC filing, Nov 24), "
            "registered a new treprostinil palmitil Phase 3.") in text
    brief["sections"]["new_trials"]["items"][0]["title"] = "An Open-Label Extension (OLE) Study of TPIP for PAH"
    assert "registered a long-term extension of its treprostinil palmitil Phase 3." in wb.render_share(brief, 4)
    assert "records, each linked to its source.\n\n#biotech #pharma #mergersandacquisitions" in text and "—" not in text
    brief["sections"]["stopped"]["items"][0]["note"] = "Terminated: The study was terminated early for futility"
    assert "Novo Nordisk ended its 4,874-patient ziltivekimab trial (futility)." in wb.render_share(brief, 4)
    edition = wb.render_edition(wb.with_all_sections(brief), issue=4)
    assert '<pre id="share"' not in edition and "For the author" not in edition and "pick one" not in edition
    notes = wb.render_author_notes(wb.with_all_sections(brief), issue=4)
    assert "## Title options" in notes and "New issue #4 is here:" in notes and "Copy article" in notes
    brief["sections"]["sec"]["items"].append(
        {"cite": "S2", "url": "u4", "title": "Rhythm: signed a merger or acquisition agreement", "size": 3.8e9,
         "facts": ["Rhythm", "8-K Item 1.01"], "key": {"org": "Rhythm", "what": "M&A", "extra": "M&A"},
         "terms": {"by": "AstraZeneca", "value": "$10.1B", "per_share": "$128.00 per share in cash"}})
    assert "AstraZeneca agreed to buy Rhythm for $128 a share ($10.1B deal)." in wb.render_share(brief, 5)
    def enic(cite, n):
        return {"cite": cite, "url": cite, "title": "Enicepatide", "facts": ["Hoffmann-La Roche", "100 participants"],
                "key": {"org": "Roche", "what": "Enicepatide"}, "thread": {"n": n, "since": "2026-12-07"}}
    week5 = {"start": "2026-12-14", "end": "2026-12-20", "generated_at": "x", "sections": {
        "new_trials": {"total": 2, "items": [enic("N1", 2), enic("N2", 3)]}}}
    assert "Roche registered 2 more enicepatide Phase 3s: 3 since Dec 7." in wb.render_share(week5, 5)


def test_signed_deal_terms_only_when_the_filer_is_bought():
    orig = wb.acquisition_terms
    try:
        wb.acquisition_terms = lambda item, ua: {"by": "Sanofi", "per_share": "$175.00 per share in cash"}
        assert wb.signed_terms({"key": {"org": "Insmed"}}, "ua") == {"by": "Sanofi", "per_share": "$175.00 per share in cash"}
        wb.acquisition_terms = lambda item, ua: {"by": "Artiva Biotherapeutics", "per_share": "$1.00 per share in cash"}
        assert wb.signed_terms({"key": {"org": "Artiva"}}, "ua") == {}      # the filer is the buyer
    finally:
        wb.acquisition_terms = orig


def test_deal_filings_dec_14_20():
    # Aytu's buyer follows "dated as of ..., with"; a tender offer states its price differently.
    aytu = ("Aytu BioPharma, Inc., a Delaware corporation (the “Company”), entered into an Agreement and Plan of "
            "Merger (the “Merger Agreement”), dated as of November 16, 2026, with Rosemont Pharmaceuticals Holdings, "
            "Inc., a Delaware corporation (“Parent”), and RoseApollo Merger Sub ... at a price of $2.70 per Share, net "
            "to the seller in cash, without interest")
    assert wb.deal_terms([aytu]) == {"by": "Rosemont Pharmaceuticals", "per_share": "$2.70 per share in cash"}
    rhythm = ("Rhythm Pharmaceuticals, Inc., a Delaware corporation (the “Company” or “Rhythm”), entered into an Agreement "
              "and Plan of Merger (the “Merger Agreement”) with AstraZeneca Finance and Holdings Inc., a Delaware corporation "
              "(“Parent”), and Etoile Merger Sub ... the right to receive (A) $128.00 in cash per share (the “Closing Amount”)")
    assert wb.deal_terms([rhythm]) == {"by": "AstraZeneca", "per_share": "$128.00 per share in cash"}
    # Arrowhead sold a priority review voucher: not M&A.
    arrowhead = ("Item 1.01. Entry into a Material Definitive Agreement. On December 11, 2026, Arrowhead "
                 "Pharmaceuticals, Inc. (the “Company”) entered into an Asset Purchase Agreement with a third-party "
                 "purchaser, pursuant to which the Company agreed to sell a Rare Pediatric Disease Priority Review "
                 "Voucher (the “PRV”) to the Buyer. ... the Buyer agreed to pay the Company $210.0 million, payable in cash")
    assert wb.deal_kind(arrowhead, "arrowhead") == ("voucher", "sold a priority review voucher for $210M")
    # Harmony's merger sub merges into Neurelis: Harmony is the buyer.
    harmony = ("Item 1.01. On December 15, 2026, Harmony Biosciences Holdings, Inc. (the “Company”), and HBHI Merger "
               "Sub, Inc. (“Merger Sub”), entered into an Agreement and Plan of Merger with Neurelis, Inc. ... Merger Sub "
               "will merge with and into Neurelis, with Neurelis continuing as the surviving corporation")
    assert wb.deal_kind(harmony, "harmony") == ("acquire", "agreed to acquire Neurelis")
    assert wb.deal_kind("Item 1.01. Merger Sub will merge with and into the Company, with the Company surviving", "acme") == ("", "")
    # A SPAC merger delists the shell (3.01) but the filer went public (5.06).
    talawar = {"key": {}, "facts": ["Talawar Tx Inc", "8-K Item 1.01, 2.01, 3.01, 5.01, 5.06"]}
    assert wb.sec_label(talawar) == "completed a reverse merger"
    talawar["key"]["what"] = "went public via a SPAC merger"
    assert wb.sec_label(talawar) == "went public via a SPAC merger"
    assert wb.sec_label({"key": {"what": "sold a priority review voucher for $210M"},
                         "facts": ["Arrowhead", "8-K Item 1.01"]}) == "sold a priority review voucher for $210M"
    assert wb.short_org("Immutep S.A.S.") == "Immutep"
    assert wb.short_org("Harmony Biosciences Holdings, Inc.") == "Harmony"
    assert wb.short_org("Hoffmann-La Roche") == "Roche"
    assert wb.short_org("Novartis Pharms Corp") == "Novartis"           # openFDA's abbreviation
    # Fulcrum merged with private Slate Medicines and took its name (Items 2.01, 5.01).
    fulcrum = ("Slate Medicines, Inc., a Delaware corporation (formerly known as Fulcrum Therapeutics, Inc.) ... "
               "consummated the previously announced business combination ... First Merger Sub merged with and into "
               "Slate ... In connection with the completion of the Merger, Fulcrum changed its name to “Slate Medicines, "
               "Inc.” (the “Company Name Change”).")
    assert wb.reverse_merger(fulcrum) == "Slate Medicines"
    assert wb.reverse_merger("The Company changed its name to “Acme Bio, Inc.” effective today.") == ""
    assert wb.sec_label({"key": {"what": "reverse merger; now Slate Medicines"},
                         "facts": ["Fulcrum", "8-K Item 1.01, 2.01, 5.01"]}) == "reverse merger; now Slate Medicines"
    assert wb.key_drug(["LTG-001", "Treatment arm 2: OXY/APAP 5 mg/325 mg", "Placebo"]) == "LTG-001 + OXY/APAP 5 mg/325 mg"
    assert wb.sec_label({"key": {"what": "sold a priority review voucher for $205M"},
                         "facts": ["Scholar Rock", "8-K Item 2.01"]}) == "sold a priority review voucher for $205M"
    signed = {"key": {"org": "Rhythm", "what": "M&A", "extra": "M&A"}, "facts": ["Rhythm", "8-K Item 1.01"],
              "terms": {"by": "AstraZeneca", "value": "$10.1B"}}
    assert wb.sec_line(signed) == "Rhythm (to be acquired by AstraZeneca, $10.1B deal)"
    # ANI amended its credit agreement (to allow an acquisition): not an M&A amendment.
    ani = ("Item 1.01 Entry into a Material Definitive Agreement On December 11, 2026, ANI Pharmaceuticals, Inc. entered "
           "into Amendment No. 1 to Credit Agreement, which amends that certain Credit Agreement ... to permit the "
           "Company's acquisition of all of the outstanding shares of Egetis Therapeutics AB")
    assert wb.deal_nature(ani) == "amendment" and wb.credit_amendment(ani)
    # Item 2.01 alone: Scholar Rock sold its voucher; Jupiter acquired Vibes; Vireo is a cannabis company.
    scholar = ("Item 2.01 Completion of Acquisition or Disposition of Assets. On December 8, 2026, the Company completed "
               "the sale of its Rare Pediatric Disease Priority Review Voucher to BioNTech US Inc. ... received $205 million in cash")
    assert wb.deal_kind(scholar, "scholar") == ("voucher", "sold a priority review voucher for $205M")
    jupiter = ("Item 1.01 ... Merger Sub I merged with and into Vibes, with Vibes surviving and becoming a wholly owned "
               "subsidiary of the Company")
    assert wb.deal_kind(jupiter, "jupiter") == ("acquire", "acquired Vibes")
    assert len(wb._OUTSIDE.findall("Vireo, a leading vertically integrated cannabis company ... cannabis retailer")) >= 2


def test_head_to_head_trials_name_the_comparator():
    for what, title, want in CASES_VERSUS:
        assert wb.versus(what, title) == want, (what, title)
    assert wb._drug({"key": {"what": "Risvutatug Rezetecan vs Docetaxel"}}) == "Risvutatug Rezetecan"
    # AbbVie's zumilokibart program lists a Tdap vaccine for a vaccine-response sub-study.
    assert wb.key_drug(["Zumilokibart", "Placebo", "Tdap Vaccine"]) == "Zumilokibart"
    assert wb.key_drug(["C. difficile adjuvanted vaccine", "Placebo"]) == "C. difficile adjuvanted vaccine"
    assert wb.key_drug(["Secukinumab 300 mg", "Secukinumab 150 mg", "Placebo"]) == "Secukinumab"
    assert wb.key_drug(["Pelacarsen", "Inclisiran"]) == "Pelacarsen + Inclisiran"
    assert wb._one_drug(["Albipagrastim alfa , 24 hours after chemotherapy", "Albipagrastim alfa, 48 hours after chemotherapy"]) == ["Albipagrastim alfa"]
    co = ["co-administration of cefepime and nacubactam", "co-administration of aztreonam and nacubactam"]
    assert wb._one_drug(co) == co
    assert wb.short_org("Eli Lilly and Company") == "Eli Lilly"
    assert wb.short_org("Novo Nordisk A/S") == "Novo Nordisk" and wb.short_org("Insmed Incorporated") == "Insmed"


def test_continuations_across_sections_and_drug_name_variants():
    # Issue #4 (Dec 7-13) against issues #1-#3: GSK named risvutatug rezetecan "Ris-Rez" in
    # one record; Sanofi's venglustat was approved as Infilbray before its Phase 3 results;
    # Insmed, which signed a merger agreement, registered a new Phase 3; Amgen registered
    # two MariTide trials in one week. A shared salt ("chloride") is not a shared drug.
    def trial(cite, org, what, title=None, cond=""):
        return {"cite": cite, "url": cite, "title": title or what, "key": {"org": org, "what": what, "cond": cond},
                "facts": [org, "100 participants"], "note": ""}
    nov16 = {"start": "2026-11-16", "end": "2026-11-22", "sections": {
        "new_trials": {"items": [trial("NCT1", "GlaxoSmithKline", "Ris-Rez + Atezolizumab",
                                       "A Study of Risvutatug Rezetecan in Combination With Atezolizumab")]},
        "approvals": {"items": [{"cite": "NDA221144", "title": "Infilbray", "facts": ["Genzyme", "venglustat", "approved 2026-11-18"],
                                 "key": {"org": "Genzyme", "what": "Infilbray", "cond": "venglustat"}},
                                {"cite": "NDA215783", "title": "Phenylephrine", "facts": ["Inforlife", "approved 2026-11-16"],
                                 "key": {"org": "Inforlife", "what": "Phenylephrine Hydrochloride In Sodium Chloride",
                                         "cond": "phenylephrine hydrochloride in sodium chloride"}}]}}}
    nov23 = {"start": "2026-11-23", "end": "2026-11-29", "sections": {
        "sec": {"items": [{"cite": "A1", "title": "Insmed Inc: signed a merger or acquisition agreement",
                           "facts": ["Insmed Inc", "8-K Item 1.01", "filed 2026-11-24"], "key": {"org": "Insmed", "what": "M&A", "extra": "M&A"}}]}}}
    dec7 = {"start": "2026-12-07", "end": "2026-12-13", "sections": {
        "new_trials": {"items": [trial("NCT2", "GlaxoSmithKline", "Risvutatug Rezetecan + Docetaxel"),
                                 trial("NCT3", "Insmed Incorporated", "Treprostinil Palmitil Inhalation Powder"),
                                 trial("NCT4", "Amgen", "Maridebart cafraglutide"),
                                 trial("NCT5", "Amgen", "Maridebart cafraglutide")]},
        "results": {"items": [trial("NCT6", "Sanofi", "Venglustat + imiglucerase"),
                              trial("NCT7", "Astellas", "Pudexacianinium chloride")]}}}
    wb.mark_context(dec7, [nov16, nov23])
    notes = {i["cite"]: wb.context_notes(k, i) for k, s in dec7["sections"].items() for i in s["items"]}
    assert notes["NCT2"] == ["2nd new Risvutatug Rezetecan Phase 3 since Nov 16"]
    assert notes["NCT3"] == ["Insmed signed a merger or acquisition agreement (SEC filing, Nov 24)"]
    nov23["sections"]["sec"]["items"][0]["terms"] = {"by": "Sanofi", "per_share": "$175.00 per share in cash"}
    wb.mark_context(dec7, [nov16, nov23])
    assert wb.context_notes("new_trials", dec7["sections"]["new_trials"]["items"][1]) == [
        "Insmed agreed to be acquired by Sanofi for $175 a share (SEC filing, Nov 24)"]
    assert notes["NCT4"] == [] and notes["NCT5"] == ["2nd new Maridebart cafraglutide Phase 3 this week"]
    assert notes["NCT6"] == ["venglustat approved as Infilbray on Nov 18"]
    assert notes["NCT7"] == []
    import brief_slides as bs
    assert bs.tags("results", dec7["sections"]["results"]["items"][0]) == ["approved Nov 18"]
    assert bs.tags("new_trials", dec7["sections"]["new_trials"]["items"][3]) == ["2nd this week"]


def test_deals_link_back_to_the_companies_earlier_records():
    # Issue #5: AstraZeneca agreed to buy Rhythm, whose bivamelagon Phase 3 was new in
    # issue #4; Rosemont closed on Aytu after its Arayhu approval. Merck KGaA is not Merck & Co.
    dec7 = {"start": "2026-12-07", "end": "2026-12-13", "sections": {
        "new_trials": {"items": [{"cite": "NCT1", "title": "Bivamelagon in HO", "facts": ["Rhythm Pharmaceuticals"],
                                  "key": {"org": "Rhythm", "what": "Bivamelagon"}},
                                 {"cite": "NCT2", "title": "Pembrolizumab", "facts": ["Merck Sharp & Dohme LLC"],
                                  "key": {"org": "Merck Sharp & Dohme", "what": "Pembrolizumab"}}]},
        "approvals": {"items": [{"cite": "NDA221259", "title": "Arayhu", "facts": ["Rosemont Pharms", "atomoxetine", "approved 2026-12-04"],
                                 "key": {"org": "Rosemont Pharms", "what": "Arayhu", "cond": "atomoxetine"}}]}}}
    dec14 = {"start": "2026-12-14", "end": "2026-12-20", "sections": {"sec": {"items": [
        {"cite": "S1", "title": "Rhythm: M&A", "facts": ["Rhythm", "8-K Item 1.01"],
         "key": {"org": "Rhythm", "what": "M&A", "extra": "M&A"}, "terms": {"by": "AstraZeneca"}},
        {"cite": "S2", "title": "Aytu: was acquired", "facts": ["Aytu", "8-K Item 2.01, 3.01"],
         "key": {"org": "Aytu", "what": "was acquired", "extra": "M&A"}, "deal": {"by": "Rosemont Pharmaceuticals"}},
        {"cite": "S3", "title": "Bio-Techne: was acquired", "facts": ["Bio-Techne", "8-K Item 2.01, 3.01"],
         "key": {"org": "Bio-Techne", "what": "was acquired", "extra": "M&A"}, "deal": {"by": "Merck KGaA, Darmstadt, Germany"}}]}}}
    wb.mark_context(dec14, [dec7])
    notes = [wb.context_notes("sec", i) for i in dec14["sections"]["sec"]["items"]]
    assert notes[0] == ["Rhythm registered a new bivamelagon Phase 3 week of Dec 7"]
    assert notes[1] == ["Rosemont Pharmaceuticals won FDA approval for Arayhu on Dec 4"]
    assert notes[2] == []                                       # Merck KGaA's deal, not Merck & Co.'s trial
    stopped = {"kind": "stopped", "week": "2026-11-30", "cite": "N"}
    item = {"key": {"org": "Abcuro", "what": "Ulviprubart"}, "related": [stopped]}
    assert wb.context_notes("new_trials", item) == ["an ulviprubart trial stopped week of Nov 30"]
    assert wb.key_drug(["KVD900 600 mg", "Drug: KVD900 300 mg", "Placebo"]) == "KVD900"


def test_deal_terms_when_the_buyer_comes_first_and_the_value_is_in_the_signing_release():
    # Organon's closing 8-K names the buyer before the company and gives no deal value;
    # the value is in the press release of the 8-K that announced the merger.
    closing = ("Introductory Note On December 11, 2026 (the “ Closing Date ”), Sun Pharmaceutical Holdings USA, "
               "Inc., a Delaware corporation (“ Parent ”), and/or its affiliates completed the previously announced "
               "acquisition of Organon & Co., a Delaware corporation (the “ Company ”), pursuant to the Agreement "
               "and Plan of Merger ... was converted into the right to receive $14.00 per share in cash, without "
               "interest ... filed as Exhibit 2.1 to the Company’s Current Report on Form 8-K filed on April 27, 2026")
    signing = ("Sun Pharma will acquire all outstanding shares of Organon for US$14.00 per share in an all-cash "
               "transaction with an enterprise valuation of US$ 11.75 billion.")
    assert wb.deal_terms([closing]) == {"by": "Sun Pharmaceutical", "per_share": "$14.00 per share in cash"}
    assert wb.deal_terms([signing]) == {"value": "$11.75B"}
    pages = {
        "/submissions/CIK0001821825.json": '{"filings": {"recent": {"form": ["8-K", "8-K", "DEFA14A"], '
            '"filingDate": ["2026-12-11", "2026-04-27", "2026-04-27"], '
            '"accessionNumber": ["0001-26-2", "0001-26-1", "0001-26-0"], "items": ["2.01,5.01", "1.01,5.02", ""]}}}',
        "/000126002/0001-26-2-index.htm": '<a href="/ix?doc=/Archives/edgar/data/1821825/000126002/c8k.htm">',
        "/000126002/c8k.htm": closing,
        "/0001261/0001-26-1-index.htm": '<a href="/Archives/edgar/data/1821825/0001261/ex991.htm">',
        "/0001261/ex991.htm": signing,
    }
    orig, sleep = wb._fetch_text, wb.time.sleep
    try:
        wb._fetch_text = lambda url, ua: next(v for k, v in pages.items() if url.endswith(k))
        wb.time.sleep = lambda s: None
        item = {"url": "https://www.sec.gov/Archives/edgar/data/1821825/000126002/0001-26-2-index.htm"}
        assert wb.acquisition_terms(item, "ua") == {"by": "Sun Pharmaceutical", "value": "$11.75B",
                                                    "per_share": "$14.00 per share in cash"}
    finally:
        wb._fetch_text, wb.time.sleep = orig, sleep


def test_a_dropped_sec_connection_is_retried():
    import urllib.request
    calls = []

    class Page:
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def read(self): return b"ok"

    def flaky(req, timeout):
        calls.append(req.full_url)
        if len(calls) < 3:
            raise ConnectionResetError("tunnel closed")
        return Page()
    orig, sleep = urllib.request.urlopen, wb.time.sleep
    try:
        urllib.request.urlopen, wb.time.sleep = flaky, (lambda s: None)
        assert wb._fetch_text("https://www.sec.gov/x", "ua") == "ok" and len(calls) == 3
        calls.clear()
        urllib.request.urlopen = lambda req, timeout: (_ for _ in ()).throw(ConnectionResetError("down"))
        try:
            wb._fetch_text("https://www.sec.gov/x", "ua")
            raise AssertionError("should give up after three tries")
        except ConnectionResetError:
            pass
    finally:
        urllib.request.urlopen, wb.time.sleep = orig, sleep


def test_deal_filings_are_read_for_what_they_really_are():
    index = ('<a href="/ix?doc=/Archives/edgar/data/1/0001/d8k.htm">d8k.htm</a>'
             '<a href="/Archives/edgar/data/1/0001/ex10-1.htm">ex</a><a href="/Archives/edgar/data/1/0001/0001-index.htm">i</a>')
    assert wb.filing_docs(index) == ["/Archives/edgar/data/1/0001/d8k.htm", "/Archives/edgar/data/1/0001/ex10-1.htm"]
    assert wb.deal_nature("Item 1.01 Entry into a Material Definitive Agreement. Binding Settlement Term Sheet "
                          "... former stockholders under the Merger Agreement") == "settlement"
    assert wb.deal_nature("Item 1.01 ... entered into a letter agreement (the Side Letter) amending their "
                          "license agreement") == "amendment"
    assert wb.deal_nature("Item 1.01 ... entered into an Agreement and Plan of Merger with Acme") == ""
    assert wb.APPROVAL_TYPES["TYPE 5"] == "new formulation or manufacturer"


def test_a_listed_company_registering_shares_is_not_an_ipo():
    orig = wb._fetch_text
    try:
        wb._fetch_text = lambda url, ua: '{"exchanges": ["Nasdaq"], "filings": {"recent": {"form": ["20-F"]}}}'
        assert wb.already_public({"url": "https://www.sec.gov/Archives/edgar/data/1875091/x/y-index.htm"}, "ua")
        wb._fetch_text = lambda url, ua: '{"exchanges": [], "filings": {"recent": {"form": ["S-1", "S-1/A"]}}}'
        assert not wb.already_public({"url": "https://www.sec.gov/Archives/edgar/data/2000001/x/y-index.htm"}, "ua")
    finally:
        wb._fetch_text = orig
    item = {"key": {"what": "registered an offering (F-1)", "extra": "financing"}, "facts": ["NeuroSense", "F-1"]}
    assert wb.sec_label(item) == "registered an offering (F-1)"

def test_year_review_counts_reasons_and_deals():
    import year_review as yr
    # Negated reasons don't count: "not related to safety" is no safety stop.
    assert yr.stop_bucket("The study stopped due to futility") == "efficacy or futility"
    assert yr.stop_bucket("Sponsor decision, unrelated to safety") == "business or sponsor decision"
    assert yr.stop_bucket("Lack of Efficacy, no safety concern.") == "efficacy or futility"
    assert yr.stop_bucket("Business reasons and not based on any safety concerns.") == "business or sponsor decision"
    assert yr.stop_bucket("The required number of patients cannot be reached. Recruitment was not stopped due to "
                          "safety issues. Follow-up was completed including safety monitoring.") == "enrolment"
    assert yr.stop_bucket("the sponsor determined that the long-term safety of F/TAF had been demonstrated") == "other"
    assert yr.stop_bucket("No longer looking for participants.") == "no reason given"
    assert yr.stop_bucket("Strategic decision not related to safety or efficacy concerns for X.") == \
        "business or sponsor decision"
    assert yr.stop_bucket("The Sponsor decided to terminate the study after it did not meet the primary efficacy "
                          "endpoint at final analysis. The safety profile was consistent") == "efficacy or futility"
    assert yr.stop_bucket("Due to negative results from phase 3 SKYLINE and SKYWAY studies and unrelated to "
                          "patient safety") == "efficacy or futility"
    assert yr.stop_bucket("Study terminated following the outcome of the Lp(a)HORIZON study, which did not meet "
                          "its primary endpoint") == "efficacy or futility"
    assert yr.area(["Obesity"], "A Study of Enicepatide") == "Obesity & metabolic"
    assert yr.area(["Non-Small Cell Lung Cancer"], "") == "Cancer"
    assert yr.pct(1240, 1018) == "+22%" and yr.pct(536, 665) == "−19%" and yr.pct(3, 0) == ""
    assert yr.deal_value("$10.1B") == 10.1e9 and yr.deal_value("$929M") == 929e6 and yr.deal_value("") == 0
    assert yr.clean_buyer("the Company, Chiesi Farmaceutici S.p.A.") == "Chiesi Farmaceutici S.p.A."
    # openFDA's sponsor names, title-cased: abbreviations and capitals undone.
    assert [wb.short_org(n) for n in ("Eli Lilly And Co", "Sentynl Theraps Inc", "Corcept Therap", "Immedica Pharma Ab",
                                      "Glaxosmithkline", "Alexion Pharm", "Abbvie Inc")] == \
        ["Eli Lilly", "Sentynl", "Corcept", "Immedica", "GlaxoSmithKline", "Alexion", "AbbVie"]
    # One row per company bought; the filer that is itself the buyer is left out.
    items = [{"facts": ["Rhythm Pharmaceuticals, Inc.", "8-K Item 1.01", "filed 2026-12-15"], "url": "u1", "cite": "c1",
              "key": {"org": "Rhythm", "acr": "RYTM"}, "terms_raw": {"by": "AstraZeneca", "value": "$10.1B",
                                                                     "per_share": "$128.00 per share in cash"}},
             {"facts": ["Zymeworks Inc.", "8-K Item 1.01", "filed 2026-06-29"], "url": "u2", "cite": "c2",
              "key": {"org": "Zymeworks"}, "terms_raw": {"by": "Zymeworks", "value": "$929M"}}]
    rows = yr.deals_from_items(items)
    assert [(r["key"]["org"], r["by"], r["usd"], r["closed"]) for r in rows] == [("Rhythm", "AstraZeneca", 10.1e9, "")]
    # Novel approvals: Type 1 only, one per active ingredient (two giredestrant NDAs).
    def app(no, brand, generic, cls, d):
        return {"application_number": no, "sponsor_name": "GENENTECH INC", "openfda": {"brand_name": [brand],
                "generic_name": [generic]}, "submissions": [{"submission_type": "ORIG", "submission_status": "AP",
                "submission_status_date": d, "submission_class_code": cls, "review_priority": "PRIORITY"}]}
    from datetime import date as _d
    got = yr.novel_approvals([app("NDA220791", "WILSERDLY", "GIREDESTRANT", "TYPE 1", "20261116"),
                              app("NDA221325", "WILSERDLY", "GIREDESTRANT TARTRATE", "TYPE 1", "20261123"),
                              app("BLA761518", "NYLASPEG", "PEGFILGRASTIM", "", "20261215"),
                              app("ANDA1", "X", "X", "TYPE 1", "20261201")], 2026, _d(2026, 12, 20))
    assert [(r["title"], r["cite"]) for r in got] == [("Wilserdly", "NDA220791")]


def test_year_review_is_linked_from_the_brief():
    brief = {"start": "2026-12-14", "end": "2026-12-20", "generated_at": "2026-12-21T10:00:00Z",
             "sections": {"new_trials": {"total": 0, "items": []}}}
    brief = wb.with_all_sections(brief)
    assert '<a href="2026.html">2026 in review</a>' in wb.render_index([brief], years=("2026",))
    assert "brief/2026.html" in wb.render_sitemap([brief], ("2026",))
    assert "in review" not in wb.render_index([brief])


def test_year_review_surprises_state_only_what_the_records_show():
    import year_review as yr
    deal = lambda org, by, value, closed="": {"key": {"org": org}, "by": by, "value": value,  # noqa: E731
                                              "usd": yr.deal_value(value), "signed": "2026-11-24", "closed": closed, "url": "u"}
    data = {"year": 2026, "deals": {"items": [deal("Insmed", "Sanofi", "$41.0B"),
                                              deal("Organon", "Sun", "$11.75B (enterprise value)", "2026-12-11")]},
            "trials": {"new": {"total": 1240, "prev": 1018, "areas": [["Cancer", 317, 248], ["Brain & nerves", 98, 115]]},
                       "obesity": {"total": 93, "prev": 50, "sponsors": [["Novo Nordisk", 20, 5], ["Pfizer", 12, 0],
                                                                          ["Eli Lilly", 11, 16]]},
                       "stopped": {"by_sponsor": [["Novartis", 9, "pelacarsen", 4, 4], ["Merck Sharp & Dohme", 8, "pembrolizumab", 8, 4]],
                                   "largest_failed": [
                                       {"key": {"org": "Novo Nordisk", "what": "Ziltivekimab", "cond": "Heart Failure"}, "n": 4874,
                                        "note": "No longer looking for participants.", "url": "z"},
                                       {"key": {"org": "Novartis", "what": "Pelacarsen", "cond": "Lp(a)"}, "n": 4309, "url": "p",
                                        "note": "Study terminated following the outcome of the Lp(a)HORIZON study, which did not meet "
                                                "its primary endpoint"}]}}}
    heads = [x["head"] for x in yr.surprises(data)]
    details = " ".join(x["detail"] for x in yr.surprises(data))
    assert heads[0] == "One deal dwarfed the rest: Sanofi agreed to pay $41.0B for Insmed"     # not closed: agreed
    assert "3.5 times" in details and "Organon, $11.75B enterprise value" in details
    assert heads[1] == "Pfizer went from no obesity Phase 3s to 12" and "Eli Lilly, the 2025 leader" in details
    assert heads[2] == "Novo Nordisk ended a 4,874-patient Phase 3 of ziltivekimab without saying why"
    # Merck's 8 stops all involve pembrolizumab, but only 4 were for futility: say so, not "all 8 failed".
    assert "Novartis ended 4 pelacarsen Phase 3s, all after Lp(a)HORIZON missed its primary endpoint" in details
    assert "Merck Sharp & Dohme ended 8 Phase 3s, every one with pembrolizumab, 4 of them for efficacy or futility" in details
    assert heads[4] == "Brain & nerves was the only area with fewer new Phase 3s" and "rose 22%" in details


def test_year_review_ai_nam_and_deal_sizes():
    import year_review as yr
    rule = {"title": "Medical Devices; Radiology Devices; Classification of the Radiological Machine Learning-Based "
                     "Quantitative Imaging Software", "publication_date": "2026-06-17", "type": "Rule",
            "document_number": "2026-12166", "html_url": "u"}
    assert yr.fr_title(rule).startswith("Classification of the Radiological Machine Learning")
    guide = {"title": "General Considerations for the Use of New Approach Methodologies in Drug Development; Draft "
                      "Guidance for Industry; Availability", "publication_date": "2026-03-19", "type": "Notice",
             "document_number": "a", "html_url": "u"}
    assert yr.fr_title(guide) == "General Considerations for the Use of New Approach Methodologies in Drug Development"
    # A direct final rule and its companion proposal are one item; the final rule is kept.
    prop = {"title": "Nonclinical Testing Terminology", "publication_date": "2026-09-22", "type": "Proposed Rule",
            "document_number": "p", "html_url": "u"}
    final = {**prop, "type": "Rule", "document_number": "f"}
    assert [d["document_number"] for d in yr._first_of_each([prop, final, guide])] == ["a", "f"]
    assert yr.AI_TITLE.search("AI-Enabled Optimization of Early-Phase Clinical Trials Pilot Program")
    assert not yr.NAM_TITLE.search("Medical Devices; Orthopedic Devices; Classification of the Bone Void Filler")
    d = lambda v: {"usd": yr.deal_value(v)}  # noqa: E731
    sizes = yr.deal_sizes([d("$41.0B"), d("$10.1B"), d("$2.2B"), d("$929M")])
    assert sizes["billion"] == 3 and sizes["ten"] == 2 and sizes["median"] == 10.1e9 and round(sizes["total"] / 1e9, 1) == 53.3


def test_year_review_counts_fdas_own_novel_list():
    import year_review as yr
    official = [{"brand": "Idvynso", "ingredient": "doravirine and islatravir", "date": "2026-04-20", "use": "HIV"},
                {"brand": "Lohypto", "ingredient": "lorundrostat", "date": "2026-12-18", "use": "hypertension"}]
    rows = [{"title": "Idvynso", "url": "u", "source_url": "s", "cite": "NDA216964", "date": "2026-04-20",
             "facts": ["Msd", "doravirine, islatravir", "approved 2026-04-20"], "key": {"org": "MSD", "what": "Idvynso"}}]
    got = yr.merge_official(official, rows, 2026)
    # openFDA coded Idvynso "Type 1/4", yet FDA lists it as novel; Lohypto isn't in openFDA yet.
    assert [g["title"] for g in got] == ["Idvynso", "Lohypto"]
    assert got[0]["cite"] == "NDA216964" and got[1]["url"].endswith("novel-drug-approvals-2026")


def test_year_stories_ipos_and_charts():
    import year_review as yr
    import year_stories as ys
    now = {"ipos": [["2026-02-01", "Aktis Oncology, Inc."], ["2026-09-01", "Generate Biomedicines, Inc."]], "licensing": 197}
    before = {"ipos": [["2025-01-10", "Maze Therapeutics, Inc."]], "licensing": 206}
    sec = yr.also_summary(now, before)
    assert sec["ipo"][:2] == [2, 1] and sec["ipo"][2][0] == "Generate Biomedicines, Inc."   # AI-first developers first
    assert sec["ipo_ai_first"] == ["Generate Biomedicines, Inc."] and sec["licensing"] == [197, 206]
    story = {"id": "x", "head": "AI", "big": "+86%", "label": "trials", "was": ""}
    page = ys.chart_html({"kind": "diverging", "title": "t", "rows": [["Annual reports", 238, 239], ["Trials", 976, 526]]}, story)
    assert ">0%<" in page and "+86%" in page and "-0%" not in page                     # a 0.4% dip reads as flat


def test_trial_labels_from_title_order_and_arms():
    """Week of Dec 21-27: MajesTEC-3 read "Daratumumab vs Pomalidomide" (teclistamab is
    listed last), Sandoz's biosimilar trial "JPB898 + Opdivo-EU", Gossamer's PROSERA
    "Seralutinib + Generic Dry Powder Inhaler" and Rigel's COVID-19 trial had no drug."""
    title = ("A Study of Teclistamab in Combination With Daratumumab Subcutaneously (SC) (Tec-Dara) Versus "
             "Daratumumab SC, Pomalidomide, and Dexamethasone (DPd) or Daratumumab SC, Bortezomib, and Dexamethasone (DVd)")
    drugs = ["Daratumumab", "Pomalidomide", "Dexamethasone", "Bortezomib", "Teclistamab"]
    assert wb.trial_what(drugs, title) == "Teclistamab + Daratumumab"
    assert wb.trial_what(["Insulin Ludefen", "Insulin Glargine U100"],
                         "Once-Weekly Insulin Ludefen Versus Once-Daily Insulin Glargine") == "Insulin Ludefen vs Insulin Glargine U100"
    arms = [{"type": "EXPERIMENTAL", "interventionNames": ["Drug: JPB898 (Induction and Maintenance)", "Drug: Yervoy-EU (Induction)"]},
            {"type": "ACTIVE_COMPARATOR", "interventionNames": ["Drug: Opdivo-EU (Induction)", "Drug: Yervoy-EU (Induction)"]}]
    assert wb.trial_what(["JPB898 (Induction and Maintenance)", "Opdivo-EU (Induction)", "Opdivo-US (Induction)",
                          "Yervoy-EU (Induction)"], "Similarity of JPB898 to Opdivo in Combination With Yervoy", arms) == "JPB898 vs Opdivo"
    arms = [{"type": "EXPERIMENTAL", "interventionNames": ["Drug: GB268", "Drug: Cisplatin Injection"]},
            {"type": "ACTIVE_COMPARATOR", "interventionNames": ["Drug: durvalumab", "Drug: Cisplatin Injection"]}]
    assert wb.trial_what(["GB268", "durvalumab", "Cisplatin Injection"], "GB268 Combined With Chemotherapy", arms) == "GB268 vs durvalumab"
    assert wb.key_drug(["Placebo", "Seralutinib", "Generic Dry Powder Inhaler"]) == "Seralutinib"
    assert wb.key_drug(["Fostamatinib and Standard of care may consist of antibiotics", "Placebo and Standard of care"]) == "Fostamatinib"
    assert wb.key_drug(["TLC599", "Normal saline"]) == "TLC599"
    assert wb.key_drug(["Penpulimab", "Investigator's choice of Chemotherapy"]) == "Penpulimab + Chemotherapy"
    # A drug named only after the title's "Compared With" doesn't move to the front (Hexaxim).
    assert wb.trial_what(["DTaP-IPV-HB-PRP~T combined vaccine", "DTaP-IPV//PRP~T combined vaccine", "monovalent Hep B vaccine"],
                         "Study of Hexaxim Compared With Pentaxim Administered With a Monovalent Hepatitis B Vaccine").startswith("DTaP-IPV-HB")


def test_deal_filings_read_by_their_opening():
    """Eledon's underwriting agreement was labelled licensing and TransCode's convertible
    notes M&A, from words in their exhibits; Amgen's siRNA deal read only "licensing"."""
    assert wb.opening_type("Item 1.01 Entry into a Material Definitive Agreement. On December 18, 2026, Eledon "
                           "entered into an underwriting agreement (the “Underwriting Agreement”) with Leerink") == "financing"
    assert wb.opening_type("Item 1.01 As previously disclosed, the Company entered into a Standby Equity Purchase "
                           "Agreement (the “SEPA”) with YA II PN, Ltd.") == "financing"
    assert wb.opening_type("Item 1.01 On December 18, 2026, the Company entered into an Asset Purchase Agreement") == "M&A"
    assert wb.opening_type("Item 1.01 Ipsen entered into a collaboration agreement and a loan agreement") == "licensing"
    # Estrella's "licensing with Eureka" was a loan from Eureka (issue #6).
    assert wb.opening_type("Item 1.01 On December 16, 2026, Estrella Immunopharma, Inc. (the “Company”) entered into an "
                           "Unsecured Promissory Note (the “Note”) with Eureka Therapeutics, Inc.") == "financing"
    amgen = ("Item 1.01 Entry into a Material Definitive Agreement. On December 19, 2026, Amgen Inc. (“Amgen”) entered into "
             "definitive agreements with Soufflé Therapeutics, Inc. (“Soufflé”) providing for a broad strategic collaboration. "
             "Amgen will make a $500 million one-time upfront payment within 30 days")
    assert wb.licensing_terms(amgen) == "licensing with Soufflé, $500M upfront"
    rani = ("Item 1.01 License Agreement On December 10, 2026, Rani Therapeutics, LLC (“Rani LLC”) entered into a License "
            "Agreement (the “Agreement”) with Innovent Biologics (Suzhou) Co., Ltd. and Innovent Biopharmaceutical Technology "
            "(Hangzhou) Co., Ltd. (together, “Innovent”)")
    assert wb.licensing_terms(rani) == "licensing with Innovent Biologics"
    item = {"key": {"what": "licensing with Soufflé, $500M upfront", "extra": "licensing"}, "facts": ["Amgen Inc", "8-K Item 1.01"]}
    assert wb.sec_label(item) == "licensing with Soufflé, $500M upfront"

def test_approval_named_from_drugs_at_fda_when_openfda_has_no_products():
    """openFDA listed Seasons Biotechnology's Dec 18 approval with no products or type
    ("TYPE 2/3"), so the brief showed "NDA218328"; Drugs@FDA names it Sehippy."""
    page = ('<tbody>\n<tr class="prodBoldText">\n    <td>SEHIPPY</td>\n    <td>VORTIOXETINE</td>\n    <td>5MG</td>\n'
            '\t<td>TABLET; ORALLY DISINTEGRATING</td>\n    <td>None (Tentative Approval)</td>')
    real = wb._fetch_text
    wb._fetch_text = lambda url, ua, tries=3: page
    try:
        assert wb.daf_product("NDA218328") == ("SEHIPPY", "VORTIOXETINE", "TABLET; ORALLY DISINTEGRATING")
    finally:
        wb._fetch_text = real
    assert wb.APPROVAL_TYPES.get("TYPE 2/3".split("/")[0]) == "new active ingredient"

def test_short_names_and_ended_deals():
    assert wb.short_org("Otsuka Pharmaceutical Development & Commercialization, Inc.") == "Otsuka"
    item = {"key": {"what": "licensing", "extra": "licensing"}, "facts": ["Aquestive Therapeutics, Inc.", "8-K Item 1.02"]}
    assert wb.sec_label(item) == "ended a licensing agreement"
    item = {"key": {"what": "licensing", "extra": "licensing"}, "facts": ["Foghorn", "8-K Item 1.01, 1.02"]}
    assert wb.sec_label(item) == "licensing"

def test_completed_tender_offer_names_the_target():
    text = ("Item 2.01 Completion of Acquisition or Disposition of Assets On Decem ber 21, 2026, ANI Pharmaceuticals, Inc. "
            "(the “Company”) announced that, pursuant to its public cash offer ( the “Offer”) to acquire all outstanding shares, "
            "the convertible note 2023:1 (the “Conv ertible”) and the warrants 20 23/2033:1 (the “Warrants”) of Eg etis "
            "Therapeutics AB (publ) (“Egetis”), a total of 428,169,149 Egetis shares")
    assert wb.deal_kind(text, "Ani") == ("acquire", "acquired Egetis")

def test_share_calls_a_rollover_study_an_extension():
    """Sanofi's "Long-term Study of Venglustat ... Who Previously Completed a Venglustat
    Study" is an extension, not a new Phase 3 (issue #6)."""
    title = ("Long-term Study of Venglustat in Adults and Children With Gaucher Disease Type 3 or Fabry Disease "
             "Who Previously Completed a Venglustat Study")
    brief = {"start": "2026-12-21", "end": "2026-12-27", "sections": {
        "new_trials": {"total": 1, "items": [{"title": title, "key": {"org": "Sanofi", "what": "Venglustat", "cond": "Fabry's Disease"},
                       "cite": "NCT08007818", "facts": ["Sanofi", "85 participants"], "note": "",
                       "related": [{"kind": "approvals", "week": "2026-11-16", "cite": "NDA221144", "brand": "Infilbray", "date": "2026-11-18"}]}]}}}
    assert "long-term extension of its venglustat Phase 3" in wb.render_share(brief, 6)

def test_share_names_the_licensing_deal_and_a_new_medicine():
    """Issue #6's share post left out Amgen's $500M Soufflé deal and Glemway's approval."""
    brief = {"start": "2026-12-21", "end": "2026-12-27", "sections": {
        "sec": {"total": 2, "items": [
            {"title": "Ionis: amended a licensing agreement", "key": {"org": "Ionis", "what": "amended a licensing agreement",
             "extra": "licensing"}, "facts": ["Ionis", "8-K Item 1.01"], "size": 5.3e9, "cite": "a"},
            {"title": "Amgen Inc: licensing with Soufflé, $500M upfront", "key": {"org": "Amgen",
             "what": "licensing with Soufflé, $500M upfront", "extra": "licensing"}, "facts": ["Amgen Inc", "8-K Item 1.01"],
             "size": 150e9, "cite": "b"}]},
        "approvals": {"total": 1, "items": [{"title": "Glemway", "key": {"org": "Novo Nordisk", "what": "Glemway",
             "cond": "semaglutide and cagrilintide", "kind": "new molecular entity"}, "cite": "NDA220573", "late": True,
             "facts": ["Novo Nordisk Inc", "new molecular entity", "approved 2026-12-17"]}]}}}
    post = wb.render_share(brief, 6)
    assert "Amgen signed a licensing deal with Soufflé, $500M upfront." in post
    assert ("FDA approved Novo Nordisk's Glemway (semaglutide and cagrilintide) on Dec 17. "
            "It reached FDA's records after last week's issue.") in post
    assert "Ionis" not in post

def test_every_test_runs_in_ci():
    """CI runs this file directly; a test defined below the runner block never runs there
    (30 of 40 ran until Dec 14, 2026)."""
    src = Path(__file__).read_text("utf-8")
    after = src[src.index('if __name__ == "__main__":'):]
    assert not re.findall(r"^def test_", after, re.M)


if __name__ == "__main__":
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"  ok   {name}")
            except Exception as exc:  # noqa: BLE001 - an error fails the test, not the run
                failed += 1
                print(f"  FAIL {name}: {exc}")
    print("all passed" if not failed else f"{failed} failed")
    sys.exit(1 if failed else 0)
