"""Structural guard-rail tests for the hosted Insights page (docs/index.html).

The Insights tab's analytics are deterministic, no-LLM JavaScript embedded in a
single static file. Their *behaviour* is exercised by the Playwright validators
under ``tests/web/`` (Node + a browser). Those can't run in this project's
stdlib-only, browser-free CI, so this module is the portable tripwire that runs
everywhere: it reads the page source and asserts the correctness guard rails are
still present, so a refactor can't silently drop one (e.g. re-introduce the
"always three themes" bug, or delete the rising-term noise filter).

These are intentionally coarse string/structure checks, not behavioural tests,
they protect invariants, they don't re-verify the maths. Keep the anchors in
sync with docs/index.html when the analytics are deliberately changed.

Runs with pytest (``pytest``) or directly (``python tests/test_web_insights.py``).
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

INDEX = Path(__file__).resolve().parent.parent / "docs" / "index.html"
SRC = INDEX.read_text(encoding="utf-8")


def _script() -> str:
    """Concatenate every <script> body so checks ignore markup/CSS."""
    return "\n".join(re.findall(r"<script>(.*?)</script>", SRC, re.S))


def test_index_exists_and_has_insights_tab():
    assert INDEX.exists(), f"missing {INDEX}"
    assert "tab-insights" in SRC, "Insights tab markup/handler went missing"
    assert "window.OBN_INSIGHTS" in SRC, "Insights test hook removed"


def test_adaptive_theme_count_not_forced_to_three():
    js = _script()
    # The silhouette sweep must exist...
    assert "const silhouette=" in js, "silhouette scorer removed"
    assert re.search(r"for\(let k=2;k<=kmax", js), "adaptive-K silhouette sweep removed"
    # ...and the old bug (forcing K to 3 at the top of clusterTerms) must NOT return.
    assert not re.search(r"K\s*=\s*Math\.max\(1,\s*Math\.min\(K\s*\|\|\s*3", js), \
        "clusterTerms is forcing K=3 again, adaptive K regressed"


def test_adaptive_k_collapses_single_topic():
    # A silhouette floor must gate the split, so a mono-topic corpus stays one theme
    # instead of being cut into two near-even halves with no real structure.
    js = _script()
    assert "SIL_FLOOR" in js, "silhouette floor removed, mono-topic will be over-split"
    assert re.search(r"best<SIL_FLOOR\)\s*assign=run\(1\)", js), \
        "single-theme collapse (best<floor -> run(1)) regressed"


def test_seed_tiebreak_spreads_clusters():
    # Farthest-point seeding breaks ties by total distance to the seed set, so
    # seeds land one-per-island instead of doubling up (the k=3 degeneracy fix).
    assert "far=seeds.length-sm" in _script(), "seed tie-break (spread) regressed"


def test_theme_needs_two_records():
    # A lone record is already in Sources; don't manufacture a one-item "theme".
    assert "recIdxs[k].length<2" in _script(), "min-2-record theme guard removed"


def test_rising_terms_guard_rails():
    js = _script()
    assert "if(rN<4 || bN<4) return [];" in js, "rising-terms min-document guard removed"
    assert re.search(r"if\(rc<2\)\s*continue", js), "rising-terms min-support guard removed"
    assert "lift>=1.5" in js, "rising-terms lift threshold removed"


def test_rising_terms_exclude_undated_records():
    # Undated records must not be dumped into the baseline (that masks real momentum).
    js = _script()
    assert "function riseWindow" in js, "undated-record exclusion helper removed"


def test_supplemental_approvals_surface_but_filtered():
    js = _script()
    assert "/:s:/.test(r.id)" in js, "supplemental-approval detection removed"
    assert "Supplement" in js, "supplemental-approval label removed"
    # Only substantive (label/efficacy) supplements are notable, deduped per app -
    # otherwise one drug's routine CMC churn floods the card and buries real recalls.
    assert "SUBSTANTIVE" in js, "supplemental class filter removed (CMC/REMS churn will flood Notable)"
    assert "const out=[], suppl=new Map();" in js, "per-application supplement dedup removed"


def test_notable_split_into_category_drawers():
    # "Notable right now" is divided into collapsible category drawers (halted trials,
    # recalls, shortages, adverse events, approvals, Federal Register, publications).
    js = _script()
    assert "function notableCategories" in js, "Notable category grouping removed"
    assert 'cat:"halted"' in js, "halted-trials category removed from Notable"
    assert '<details class="ndrawer' in js, "Notable collapsible drawers removed"
    for key in ('cat:"recalls"', 'cat:"shortages"', 'cat:"events"', 'cat:"papers"', 'cat:"regulatory"'):
        assert key in js, f"Notable category {key} removed"


def test_coverage_boundary_banner():
    # The scope disclaimer must stay honest: US regulators (+ PubMed literature),
    # no EMA/ex-US regulators, no press releases.
    assert 'class="icov"' in SRC, "coverage-boundary banner removed"
    assert "US regulators" in SRC
    assert "EMA" in SRC and "no press releases" in SRC


def test_insights_gathers_all_sources():
    # The Insights (beta summary) digest pulls from every source, not just the
    # original five - Federal Register and PubMed are included in the fetch and the
    # by-source agency map.
    js = _script()
    assert "function fetchFedRegInsights" in js, "Federal Register not pulled into Insights"
    assert "function fetchPubMedInsights" in js, "PubMed not pulled into Insights"
    assert "fedreg:" in js and "pubmed:" in js, "new sources missing from the Insights agency map"
    assert "const I_AGENCIES" in js, "Insights agency list (superset of TABS) removed"
    # FAERS + FDA labels are "also tracked": counted in By-source but excluded from
    # the analytics corpus (their tokens are zeroed so they don't skew word cloud/themes).
    assert "function fetchFaersInsights" in js and "function fetchLabelsInsights" in js, \
        "FAERS / FDA labels not tracked in Insights"
    assert "if(r.aux) docTokens[i]=[]" in js, "aux records not excluded from the analytics corpus"
    assert 'events:"FDA adverse events"' in js and 'labels:"FDA labels"' in js, \
        "aux sources missing from the Insights agency map"


def test_aux_excluded_from_all_term_analytics():
    # Zeroing aux tokens isn't enough: YAKE! and BM25 re-tokenise raw text, and the
    # max-doc-frequency filter counts documents - all three must exclude aux too, or
    # FAERS/label reference text leaks back into key phrases, ranking, and the MDF cut.
    js = _script()
    assert "yakeKeyphrases(recs.filter(r=>!r.aux)" in js, "YAKE! key phrases still include aux reference text"
    assert "recs.reduce((n,r)=>n+(r.aux?0:1),0)" in js, "max-doc-frequency denominator still counts aux"
    assert "r.aux?-Infinity:(bmL[_bk++].score)" in js, "aux records not pushed to the bottom of BM25 ranking"
    # "Top companies" must exclude aux: FDA-label aux records carry a drug BRAND in
    # their company field, which would otherwise show up as a top "company".
    assert "companyGroups(recs.filter(r=>!r.aux),8)" in js, "aux drug brands still leak into Top companies"


def test_journal_and_agency_not_therapeutic_areas():
    # A PubMed journal name and a Federal Register issuing agency are NOT therapeutic
    # areas - they must stay out of `areas` (which feeds "Top therapeutic areas") and
    # live in their own fields instead. Regression guard for journals/agencies showing
    # up as therapeutic areas.
    js = _script()
    assert "areas:[], journal:(r.fulljournalname" in js, "PubMed journal leaking back into therapeutic areas"
    assert "areas:[], gov:ag" in js, "Federal Register agency leaking back into therapeutic areas"
    assert 'note:r.journal||"PubMed"' in js, "Notable publication note no longer reads the journal field"


def test_executive_rollup_and_headline_split():
    # The fold leads with a deterministic one-line executive rollup (cited counts), and
    # the headline count distinguishes dated developments from aux reference cards.
    js = _script()
    assert 'class="irollup"' in js, "executive rollup line removed"
    assert "High-signal in" in js and "No high-signal events flagged" in js, "rollup copy removed"
    assert "const coreN=recs.reduce((n,r)=>n+(r.aux?0:1),0)" in js, "developments/reference headline split removed"
    assert "reference card" in js, "aux reference-card framing removed from the headline"


def test_momentum_delta_half_window():
    # A half-window momentum line compares dated developments in the newer half of the
    # window against the earlier half - deterministic, no second network fetch.
    js = _script()
    assert 'class="idelta"' in js, "half-window momentum line removed"
    assert "recent half" in js and "earlier half" in js, "momentum half-window framing removed"


def test_boxed_warnings_promoted_to_notable():
    # A boxed warning is the strongest FDA label caution and must surface in Notable
    # even though the label record is aux/also-tracked. FAERS must be framed as a
    # reported-reactions signal, not an incidence rate.
    js = _script()
    assert 'cat:"boxed"' in js, "boxed-warning Notable category removed"
    assert "Boxed warnings (FDA labels)" in js, "boxed-warning drawer label removed"
    assert "boxed:boxed" in js or "boxed," in js, "label records no longer flag a boxed warning"
    assert "signal, not incidence" in js, "FAERS no-incidence framing removed from Notable"


def test_cross_agency_company_canonicalisation():
    # One firm counted once across agencies (strip ticker/suffix before counting).
    js = _script()
    assert "function canonCompany" in js, "company canonicalisation removed"
    assert "function companyGroups" in js, "company grouping removed"
    # & normalised to "and", industry descriptors stripped, suffix strip iterates -
    # so "Eli Lilly & Co" == "Eli Lilly and Company" and "Novartis Pharmaceuticals"
    # == "Novartis Pharma" collapse to one row.
    assert 'replace(/&/g," and ")' in js, "'&' not normalised to 'and' in canonCompany"
    assert "COMPANY_DESC" in js, "industry-descriptor stripping removed from canonCompany"
    assert "while(s && s!==prev)" in js, "iterative suffix stripping removed from canonCompany"


def test_volume_series_equal_width_today_anchored():
    # The sparkline bins into whole-day periods (>=7 days), aiming for 6 even buckets
    # (4/2 for short windows), anchored so the last bucket ends at today. Every bucket
    # is exactly `step` days - no partial edge, nothing to prorate - and windows under
    # two weeks return [] (no chart).
    js = _script()
    assert "function volumeSeries(records, opts)" in js, "volumeSeries binning function missing"
    assert "if(span<14) return [];" in js, "sub-2-week windows no longer hidden"
    assert "for(const cand of [6,4,2])" in js, "even bucket-count target (6/4/2) missing"
    assert "const s=Math.floor(span/cand); if(s>=7)" in js, "whole-day, >=7-day bucket rule missing"
    assert "ends.push(dstr(startN+(k+1)*step-1))" in js, "buckets not anchored to end at today"
    assert "if(d<startN||d>hi) continue;" in js, "volumeSeries not scoped to the charted range"
    assert "volumeSeries(recs, {from:R.fromISO, to:R.toISO})" in js, \
        "sparkline no longer uses the actual window range (breaks custom ranges)"
    assert "Math.min(md/covered" not in js, "stale calendar-month proration still present"


def test_rising_terms_truncation_honest():
    # The rising-terms card reports when it's showing only the top N of a longer list.
    js = _script()
    assert "top.total=out.length" in js, "rising-terms total count not exposed"
    assert "accelerating terms." in js, "rising-terms truncation hint removed"


def test_find_similar_on_references():
    # Each reference offers a TF-IDF-cosine "find similar" jump, reusing the filter.
    js = _script()
    assert "function similarRecords" in js, "find-similar similarity model removed"
    assert 'class="isim ifacet"' in js, "find-similar chip removed from source cards"
    assert "similar:" in js, "find-similar facet key removed"


def test_stoplist_covers_known_leaks():
    # Connective / discourse / comparative words that leaked into the cloud and
    # rising terms on live data must stay in the stoplist.
    js = _script()
    for w in ("which", "through", "actually", "namely", "showed", "broader", "develop"):
        assert f" {w} " in js or f'"{w} ' in js, f"stopword '{w}' missing from I_STOP"


def test_therapeutic_areas_expand_to_condition_bundles():
    # The therapeutic-area seed buttons (Oncology/Cardiometabolic/Neurology/
    # Immunology/Rare disease) must each expand to a *bundle* of representative
    # conditions, not a single disease - mirrors sources.py THERAPEUTIC_AREAS.
    # Regression guard for "Immunology returns only rheumatoid arthritis".
    js = _script()
    assert re.search(r"immunology:\{label:", js), "immunology therapeutic-area topic removed"
    for cond in ("psoriasis", "inflammatory bowel disease", "lupus"):
        assert cond in js, f"immunology lost its '{cond}' condition (narrowed to RA again)"
    # The seed buttons point at the area names (expandable topics), not lone diseases.
    for area in ("oncology", "cardiometabolic", "neurology", "immunology", "infectious"):
        assert f'data-add="{area}"' in SRC, f"{area} seed button no longer points at the area topic"
    # Each area must resolve as a multi-condition topic.
    for area in ("oncology", "cardiometabolic", "neurology", "rare_disease", "infectious"):
        assert re.search(area + r":\{label:", js), f"{area} therapeutic-area topic removed"


def test_stat_bar_labels_spell_out_on_hover():
    # Truncated company/area/source bar labels must carry their full text (data-full)
    # and be flagged for the CSS hover tooltip, so a name like "M.D. Anderson…" spells out.
    js = _script()
    assert "function markClippedBars" in js, "stat-bar clip-flagging pass removed"
    assert 'data-full="' in js, "bar rows no longer carry the full label text"
    assert "content:attr(data-full)" in SRC, "hover tooltip CSS (spell-out) removed"


def test_insights_cards_carry_full_description():
    # Insights source cards show the full detailed study write-up (behind "… more"),
    # while the analytics keep keying off the brief summary (r.text stays the brief).
    js = _script()
    assert "full:dig(ps,\"descriptionModule\",\"detailedDescription\")" in js, \
        "normTrial no longer carries the full detailed description"
    assert "r.full||r.text" in js, "Insights card no longer prefers the full description"
    assert 'p.append("fields",CT_FIELDS_FULL)' in js, \
        "Insights CT fetch no longer requests DetailedDescription"


def test_fda_adverse_events_tab():
    # The FAERS adverse-events tab queries openFDA's reaction COUNT aggregation and
    # must keep the "spontaneous reports, not incidence rates" causation caveat.
    js = _script()
    assert 'id="tab-events"' in SRC and 'id="panel-events"' in SRC, "FAERS tab markup removed"
    assert "function searchEvents" in js, "FAERS search handler removed"
    assert "count=patient.reaction.reactionmeddrapt.exact" in js, "FAERS count aggregation removed"
    assert "not incidence rates" in SRC, "FAERS no-causation caveat removed"


def test_custom_date_range():
    # Each time control (data tabs + Insights) offers a "Specific range…" option that
    # reveals from/to date inputs and drives an explicit historic range query.
    js = _script()
    assert "function dateRange" in js, "shared date-range resolver removed"
    assert "function windowRange" in js, "Insights custom-range resolver removed"
    assert SRC.count('class="daterange"') >= 5, "custom-range date inputs missing from a time control"
    assert SRC.count('>Specific range…<') >= 5, "'Specific range' option missing from a time control"
    assert 'id="t_from"' in SRC and 'id="i_from"' in SRC, "from/to date inputs removed"


def test_record_focused_view():
    # Every record gets a "related" affordance that opens a focus overlay pulling
    # connected records across sources - including PubMed publications.
    js = _script()
    assert "function openFocus" in js, "focused-view opener removed"
    assert "function addFocusButtons" in js, "related-record buttons removed"
    assert "FOCUS_GROUPS" in js, "focus source groups removed"
    assert "eutils.ncbi.nlm.nih.gov" in js, "PubMed (publications strand) removed from focus view"
    assert "fGroupPubs" in js and "fGroupTrials" in js, "focus group fetchers removed"
    # A trial's own linked publications (ClinicalTrials.gov referencesModule) must lead
    # the Publications group, flagged prominently, ahead of keyword-matched literature.
    assert "referencesModule" in js, "study's directly-linked publications not pulled into the focus view"
    assert '"flinked"' in js or "flinked" in SRC, "prominent styling for linked publications removed"


def test_fda_labeling_tab():
    # The FDA labels tab looks up the current SPL label per drug and surfaces its
    # approved indications and any boxed warning, cited to openFDA.
    js = _script()
    assert 'id="tab-labels"' in SRC and 'id="panel-labels"' in SRC, "FDA labels tab markup removed"
    assert "function searchLabels" in js, "FDA labels search handler removed"
    assert "api.fda.gov/drug/label" in js, "openFDA label endpoint removed"
    assert "Boxed warning" in js, "boxed-warning flag removed from the label card"


def test_federal_register_tab():
    # The Federal Register tab queries the FR documents API scoped to the FDA and
    # renders cited document cards (guidances, adcomm notices, rules).
    js = _script()
    assert 'id="tab-fedreg"' in SRC and 'id="panel-fedreg"' in SRC, "Federal Register tab markup removed"
    assert "function searchFedReg" in js, "Federal Register search handler removed"
    assert "federalregister.gov/api" in js, "Federal Register API endpoint removed"
    assert "food-and-drug-administration" in js, "FDA agency scope removed"


def test_group_sources_by_cluster():
    # The Sources list can be grouped into its emergent-theme clusters (+ an Other
    # bucket) as a clustered way to read the references.
    js = _script()
    assert "function layoutSources" in js, "grouped-sources layout removed"
    assert "function wireSourceGrouping" in js, "grouped-sources toggle wiring removed"
    assert 'id="isrcview"' in js, "Sources view toggle removed"
    assert '"isrc-grp"' in js or "isrc-grp" in SRC, "cluster-section heading removed"
    # No duplicates in the similar set: content-duplicate records collapse, and the
    # rendered id set is deduped before it reaches the filter.
    assert re.search(r"const sig=docTokens\.map", js), "content-signature dedup removed from similarRecords"
    assert "arr.indexOf(v)===ix" in js, "id-set dedup removed from the find-similar chip"


def test_on_accent_ink_token():
    # Text on an accent/warn/crit fill uses a theme-aware ink token (white in light
    # mode, near-black in dark mode) instead of a hardcoded white that goes ~1.9:1 on
    # the light dark-mode accents. No raw `color:#fff` should remain in the stylesheet.
    assert "--on-accent:#ffffff" in SRC, "light-mode on-accent ink token removed"
    assert "--on-accent:#1e1a22" in SRC, "dark-mode on-accent ink token removed"
    assert "color:#fff" not in SRC and "color:white" not in SRC, \
        "hardcoded white-on-accent re-introduced (fails contrast in dark mode)"


def test_facets_keyboard_operable():
    # Non-<button> facets (word-cloud SVG text, stat bars, chips) must be focusable
    # buttons that activate on Enter/Space and expose an aria-pressed state.
    js = _script()
    assert 'el.setAttribute("role","button")' in js, "facets not given a button role"
    assert 'el.setAttribute("tabindex","0")' in js, "facets not made focusable"
    assert 'aria-pressed' in js, "facets missing aria-pressed state"
    assert 'e.key==="Enter"||e.key===" "' in js, "facets not activated by keyboard"


def test_filter_scrolls_sources_into_view():
    # Applying a filter from a facet high on the page scrolls the Sources list into
    # view, honouring prefers-reduced-motion.
    js = _script()
    assert "scrollToSources" in js, "scroll-into-view on filter removed"
    assert "prefers-reduced-motion:reduce" in js, "reduced-motion guard missing"


def test_focus_modal_dialog_semantics():
    # The record focus overlay is a labelled modal dialog with a focus trap and
    # focus return to the trigger.
    js = _script()
    assert 'role="dialog" aria-modal="true" aria-labelledby="ftitle"' in js, \
        "focus modal missing dialog semantics"
    assert "function trapFocus" in js, "focus trap removed from the modal"
    assert "focusReturnEl" in js, "focus-return-to-trigger removed from the modal"


def test_reduced_motion_global_guard():
    assert "@media (prefers-reduced-motion:reduce)" in SRC, "global reduced-motion guard removed"


def test_summarize_disabled_during_fetch():
    js = _script()
    assert 'runBtn.disabled=true' in js, "Summarize not disabled during fetch"
    assert 'runBtn.disabled=false' in js, "Summarize not re-enabled after fetch"


def test_nsev_dead_css_removed():
    # The old per-item severity badge was replaced by category drawers; its CSS is dead.
    assert ".nsev{" not in SRC and ".nsev.n" not in SRC, "dead .nsev severity-badge CSS still present"


def test_volume_chart_scoped_to_window():
    # The trend never charts past the present, and records outside the window (e.g. an
    # older PubMed print date, or a future estimated date) don't widen the x-axis.
    js = _script()
    assert "(opts.to && opts.to<today)?opts.to:today" in js, "volumeSeries no longer caps the chart at the present"
    assert "if(d<startN||d>hi) continue;" in js, "out-of-range records are no longer dropped from the chart"


def test_momentum_and_rising_scoped_to_window():
    # Momentum and rising terms compare the newer vs earlier half of the *window*,
    # not the full record span - so out-of-window records can't inflate the trend.
    js = _script()
    assert "const inWindow=d=>!!d && d>=R.fromISO && d<=winHi;" in js, "window predicate missing"
    assert "if(r.aux||!inWindow(r.date)) continue;" in js, "momentum not scoped to the window"
    assert "riseWindow(recs, docTokens, midISO, inWindow)" in js, "rising terms not scoped to the window"
    # The recent/earlier split point is the midpoint of the SCOPED span (capped at
    # today), not R.toISO - so a custom future-end window can't push it past the data.
    assert "(Date.parse(R.fromISO)+Date.parse(winHi))/2" in js, "momentum split point not scoped to winHi"


def test_bm25_excludes_aux_from_corpus():
    # BM25 ranks real developments over a NON-aux corpus, so aux 'also tracked' cards
    # don't contaminate N / document-frequency / average-length statistics.
    js = _script()
    assert "const nonAux=recs.filter(r=>!r.aux);" in js, "BM25 still ranks over the aux-contaminated corpus"
    assert "const bmL=bm25Rank(nonAux, insightTerms());" in js, "BM25 not computed over non-aux records"
    assert "r.aux?-Infinity:(bmL[_bk++].score)" in js, "aux scores not mapped back / sorted to the bottom"


def test_filtered_citations_skip_hidden():
    # Citation numbers stay sequential (1..N) in a filtered Sources view: renumbering
    # skips cards the active facet filter has hidden.
    js = _script()
    assert "forEach(item=>{ if(item.hidden) return; n++;" in js, "renumberCites still counts hidden cards"


def test_pubmed_dated_by_electronic_date_never_future():
    # PubMed records are dated by the electronic pub date (when the paper went online),
    # never a future print-issue date: pick the first of [epubdate, sortpubdate, pubdate]
    # that isn't after today, else leave undated.
    js = _script()
    assert "[r.epubdate, r.sortpubdate, r.pubdate].map(pubmedDateISO).find(d=>d && d<=today)" in js, \
        "PubMed date no longer prefers a non-future electronic date"
    assert r"/^(\d{4})[\/-](\d{1,2})(?:[\/-](\d{1,2}))?/" in js, \
        "pubmedDateISO no longer parses numeric date formats"


def test_pubmed_insights_relevance_capped_and_disclosed():
    # PubMed can match thousands; keep the most RELEVANT CAP (=200), not just newest,
    # and disclose "showing N of M" when the match total exceeds what we kept.
    js = _script()
    assert "const CAP=200;" in js, "PubMed Insights cap not set to 200"
    assert "retmax=${CAP}" in js and "sort=relevance" in js, \
        "PubMed Insights no longer fetches the most-relevant CAP"
    assert "retmax=40" not in js, "PubMed Insights still capped at 40"
    assert "iNotes.push(" in js and "most relevant of" in js, "truncation not disclosed"
    assert "iNotes=[]" in js, "notes channel not reset per fetch"
    assert 'class="inote"' in js, "truncation note not rendered"


def test_rising_terms_drop_redundant_new_badge():
    # Entirely-new rising terms are shown by their (green) highlight alone; the word
    # "new" on every chip was noise, so fresh terms carry no badge now.
    js = _script()
    assert 't.fresh?"new"' not in js, 'rising-term chips still print the redundant "new" badge'
    assert 't.fresh?"":` <b>×${t.lift.toFixed(1)}</b>`' in js, \
        "rising-term lift badge no longer gated on non-fresh terms"


def test_sources_jump_to_type_chips():
    # A run of publications at the top of the BM25 ranking shouldn't hide the trials:
    # the Sources header offers one-click record-type filter chips (reusing .ifacet).
    js = _script()
    assert "I_CAT=" in js, "source-type category labels (I_CAT) missing"
    assert 'class="istype ifacet"' in js, "Sources jump-to-type chips missing"
    assert 'data-facet="source:${escA(I_CAT[t]||t)}"' in js, "type chips don't filter by source"
    assert "Jump to type:" in js, "Sources type-chip label missing"


def test_momentum_delta_has_small_sample_floor():
    # The momentum % must not shout "+100%" over a handful of records; it mirrors the
    # rising-terms guard and only quotes a percentage when each half has >= 3 records.
    js = _script()
    assert "deltaStable = recentN>=3 && earlierN>=3" in js, "momentum % lacks a small-sample floor"
    assert "deltaStable ? Math.round" in js, "momentum % no longer gated on the stability floor"


def test_headline_newest_capped_at_today():
    # An estimated / ahead-of-print future date must not headline as the newest activity.
    js = _script()
    assert "r.date<=todayStr" in js, "headline 'newest' no longer excludes future-dated records"


def test_hover_only_caveats_made_visible():
    # Mobile has no hover: the sparkline proration note and momentum explanation render
    # as visible text, and the dangling 'records/month*' asterisk is gone.
    js = _script()
    assert "records/month*" not in js, "sparkline still prints the hover-only asterisk"
    assert "Equal whole-day periods (not calendar months)" in js, "sparkline binning caveat not shown as visible text"
    assert "recent days may be under-counted while sources finish indexing" in js, "indexing-lag caveat missing"
    assert "newer vs earlier records in this window" in js, "momentum explanation not shown as visible text"


def test_jump_to_sources_anchor():
    # A visible control jumps past the analytics cards to the primary-source records.
    js = _script()
    assert 'id="ijump"' in js, "jump-to-sources control missing"
    assert "Jump to the" in js, "jump-to-sources label missing"


def test_by_source_marks_aux_and_hides_when_single():
    # "By source" bars flag the aux 'also tracked' lookups, and the card is suppressed
    # when there is only one source (a lone 100% bar says nothing).
    js = _script()
    assert 'AUX_AG=new Set(["events","labels"])' in js, "aux agencies not identified for By-source bars"
    assert '(also tracked)' in js, "aux By-source bars not labelled"
    assert "if(active.length>1) html+=`<div class=\"icard\"><h3>By source</h3>" in js, \
        "By-source card not hidden for a single source"


def test_meta_line_split_primary_secondary():
    # The dense run-on headline meta is split into a lead line + a muted secondary line,
    # and 'reference cards' is defined inline on first use.
    js = _script()
    assert 'class="imeta2"' in js, "secondary meta line missing"
    assert "standing references, no event date" in js, "'reference cards' not defined inline"


def test_summarize_renamed_build_digest():
    # The no-LLM promise shouldn't be undercut by a 'Summarize' button; the Insights
    # action reads 'Build digest'. (The separate FAERS 'Summarize reactions' stays.)
    assert '<button class="go" id="i_run">Build digest</button>' in SRC, "Insights action not renamed"
    assert '<button class="go" id="i_run">Summarize</button>' not in SRC, "stale 'Summarize' label remains"


def test_themes_heading_drops_method_jargon():
    # The method name lives in the Methods line; the card heading is plain language.
    js = _script()
    assert "Emergent themes, k-means clustering" not in js, "themes heading still carries method jargon"


def test_page_has_h1():
    # The page needs a top-level heading for document structure / screen readers.
    assert '<h1 class="brand">' in SRC, "page has no <h1> landmark heading"


def test_rerun_dims_instead_of_blanking():
    # A re-run dims the existing digest (aria-busy) instead of blanking it and jumping
    # the reader to the top.
    js = _script()
    assert 'panel.classList.add("ibusy")' in js, "re-run no longer dims the existing digest"
    assert 'hasDigest=!!panel.querySelector(".iwrap")' in js, "re-run doesn't detect an existing digest"


def test_records_first_folds_analytics_into_drawer():
    # Records-first: the analytic cards (themes, stat bars, rising terms, word cloud,
    # key phrases) are captured as one slice and folded into a single collapsed
    # "Patterns & analysis" <details>, so the Sources records read first.
    js = _script()
    assert "const analysisStart=html.length;" in js, "analytics-slice start marker missing"
    assert "const analysisHtml=html.slice(analysisStart);" in js, "analytics slice not captured"
    assert "html=html.slice(0, analysisStart);" in js, "analytics not removed from the main flow"
    assert '<details class="ianalysis">' in js, "collapsed analysis drawer missing"
    assert "Patterns &amp; analysis" in js, "analysis drawer label missing"
    # The drawer is built before the Sources header, so records follow it.
    assert js.index('<details class="ianalysis">') < js.index('class="isrc-h"'), \
        "analysis drawer is not placed before the Sources list"


def test_sources_ranked_by_multisignal_relevance():
    # Phase 3 of the ML relevance work: the Sources list blends BM25 (match) with
    # recency + a per-source signal, not BM25 alone.
    js = _script()
    assert "function iRelevanceScore(" in js, "relevance scorer missing"
    scorer = js[js.index("function iRelevanceScore("):]
    assert "match" in scorer and "recency" in scorer and "signal" in scorer, \
        "relevance scorer is not the documented match+recency+signal blend"
    # the Sources sort must actually use it (not the old bmScore-only comparator)
    assert "scoreOf(b.i)-scoreOf(a.i)" in js, "Sources list no longer sorts by a relevance/salience score"
    assert 'ranked by ${_research?"importance' in js, \
        "Sources heading no longer reflects relevance/importance ranking by mode"
    assert "iRelevanceScore" in js[js.index("window.OBN_INSIGHTS"):], \
        "iRelevanceScore not exposed on the test hook"


def test_update_vs_research_mode_toggle():
    # The Insights page offers an Update (what's new) / Research (what matters) toggle;
    # Research ranks by the salience blend and the normalizer must carry its inputs.
    js = _script()
    assert 'id="i_mode"' in SRC, "Update/Research mode toggle missing from the page"
    assert "function iSalienceScore(" in js, "research-mode salience scorer missing"
    sal = js[js.index("function iSalienceScore("):]
    for feat in ("enrollment", "phase", "results", "maturity"):
        assert feat in sal, f"salience scorer missing the {feat} signal"
    # the normalizer must actually capture the salience inputs (else they're always 0/false)
    assert "enrollment:Number(dig(ps" in js, "normTrial no longer captures enrollment"
    assert "hasResults:!!st.hasResults" in js, "normTrial no longer captures hasResults"
    assert "EnrollmentCount" in js and "HasResults" in js, "CT fetch doesn't request the salience fields"
    # the Sources list must switch comparator by mode
    assert "iModeVal()" in js and "iSalienceScore(recs[i]," in js, "sources list not wired to research mode"


def test_research_mode_does_not_pollute_the_whats_new_baseline():
    # Research mode pulls landmark trials from outside the window; they must not be
    # counted as "new since your last visit" nor saved into Update mode's baseline.
    js = _script()
    assert "(baseHas && !_research)" in js, "research mode still marks records as new"
    assert "if(!_research) iSaveSeen(" in js, "research mode still writes the seen baseline"
    assert "Research mode</b>" in js, "header no longer says research mode is active"


def test_getjson_retries_transient_and_errors_are_deduped():
    # openFDA returns transient 500s under burst; the fetch helper retries 429/5xx and
    # the Insights error list collapses duplicate per-term failures.
    js = _script()
    assert "res.status===429 || res.status>=500" in js, "getJson no longer retries 429/5xx"
    assert "attempt<2" in js, "getJson retry bound missing"
    assert "function iDedupeErrors(" in js, "duplicate-error collapser missing"
    assert "iErrors.join(" not in js, "error render still uses raw (undeduped) iErrors.join"
    assert js.count("iDedupeErrors().join(") >= 2, "dedupe not applied at both error render sites"


def test_front_carousel_and_view_links():
    # One wide box at the front cycles through a mix of the latest records (up to 20
    # slides) from the views listed under it; the views are plain links. Each view is
    # a shareable link, so every parameter must be one loadFromUrl() reads, or it
    # opens an empty form. tests/live/check_website.py opens each one daily.
    from urllib.parse import parse_qs, urlparse
    import html as _html
    js = _script()
    front = SRC[SRC.index('<section class="front" id="starters"'):SRC.index('<div class="watchbar">')]
    assert SRC.index('id="starters"') < SRC.index('<div class="watchbar">'), "the box must come first"
    assert front.count('class="carousel"') == 1, "exactly one carousel box"
    assert not re.search(r"(?<!aria-)\bhidden\b", front), "the front must never be hidden"
    feeds = re.findall(r'data-feed="([a-z]+)"', front.split('<p class="views">')[1])
    assert feeds == ["brief", "stopped", "industry", "recalls"], f"view links must name their feed: {feeds}"
    for fn in ("function feedBrief(", "function feedStopped(", "function feedIndustry(", "function feedRecalls(",
               "function stopReason(", "function areaOf(", "function barsHTML(", "function fitStage(",
               "function runCarousel(", "function keyDrug(", "function keyCond("):
        assert fn in js, f"{fn} missing from the front box"
    # Charts need a text equivalent; motion needs a pause control and must respect reduced motion.
    assert 'role="img"' in js[js.index("function barsHTML("):][:900], "charts need role=img + aria-label"
    run = js[js.index("function runCarousel("):]
    assert "prefers-reduced-motion:reduce" in run and 'class="pp"' in SRC, "rotation needs pause + reduced motion"
    # The front box's helpers must not replace the page's own functions of the same name.
    for name in ("topN", "titleCase", "esc"):
        assert len(re.findall(r"function " + name + r"\(", js)) <= 1, f"{name} defined twice"
    # A view link must run its own search even when a watchlist is saved.
    lf = js[js.index("function loadFromUrl("):]
    assert lf.index("selectTab(t, runner)") < lf.index("if(watch.length) return;"), \
        "a view link must win over a saved watchlist"
    known = set()
    for block in re.findall(r"const [TRASH]_FIELDS=\{([^}]*)\}", js):
        known |= set(re.findall(r':"([a-z]+)"', block))
    known |= {"tab", "industry", "w", "sort"}
    tabs = set()
    for decl in ("const TABS", "const VIEW_TABS"):      # VIEW_TABS = TABS.concat(...)
        tabs |= set(re.findall(r'"([a-z]+)"', js[js.index(decl):].split(";")[0]))
    hrefs = re.findall(r'data-starter (?:data-[a-z]+="[^"]*" )*href="([^"]+)"', front)
    assert len(hrefs) >= 6, "expected the ready-made views"
    for href in hrefs:
        q = parse_qs(urlparse(_html.unescape(href)).query)
        assert q.get("tab", [""])[0] in tabs, f"{href}: unknown tab"
        assert set(q) <= known, f"{href}: unknown parameter(s) {set(q) - known}"
        assert len(q) > 1, f"{href}: a view needs at least one filter"


def test_page_script_parses_on_older_safari():
    # One regex lookbehind ((?<=…) or (?<!…)) makes Safari before 16.4 reject the WHOLE
    # script: nothing loads, and links seem to do nothing. Two sentence splitters used
    # one until Nov 2026; keep them out.
    js = _script()
    hits = re.findall(r".{0,40}\(\?<[=!].{0,20}", js)
    assert not hits, f"regex lookbehind breaks Safari < 16.4: {hits[:2]}"

def test_site_marks_comparators_like_the_brief():
    """versusDrug() on the site gives the same names as versus() in the weekly brief."""
    import shutil, subprocess, sys as _sys
    node = shutil.which("node")
    if not node:
        print("  skip (no node)"); return
    _sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
    _sys.path.insert(0, str(Path(__file__).resolve().parent))
    import json as _json
    from test_brief import CASES_VERSUS
    js = SRC[SRC.index("function versusDrug("):]
    js = js[:js.index("\nfunction ", 10)]
    prog = js + "\nconst cases=" + _json.dumps([[w, t] for w, t, _ in CASES_VERSUS]) + \
        ";console.log(JSON.stringify(cases.map(([w,t])=>versusDrug(w,t))));"
    out = _json.loads(subprocess.run([node, "-e", prog], capture_output=True, text=True, check=True).stdout)
    assert out == [want for _, _, want in CASES_VERSUS]

if __name__ == "__main__":
    failures = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"  ok   {name}")
            except Exception as exc:  # noqa: BLE001
                failures += 1
                print(f"  FAIL {name}: {exc}")
    print(f"\n{'all passed' if not failures else str(failures) + ' failed'}")
    sys.exit(1 if failures else 0)
