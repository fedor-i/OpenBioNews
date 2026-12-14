<img src="docs/brand/mark.svg" alt="" width="64" align="left">

# OpenBioNews

<!-- mcp-name: io.github.fedor-i/openbionews -->

[![CI](https://github.com/fedor-i/OpenBioNews/actions/workflows/ci.yml/badge.svg)](https://github.com/fedor-i/OpenBioNews/actions/workflows/ci.yml)
[![Live API checks](https://github.com/fedor-i/OpenBioNews/actions/workflows/live.yml/badge.svg)](https://github.com/fedor-i/OpenBioNews/actions/workflows/live.yml)
[![PyPI](https://img.shields.io/pypi/v/openbionews.svg)](https://pypi.org/project/openbionews/)
[![MCP Registry](https://img.shields.io/badge/MCP_Registry-io.github.fedor--i%2Fopenbionews-5b4bdb.svg)](https://registry.modelcontextprotocol.io/v0/servers?search=io.github.fedor-i/openbionews)
[![fedor-i/OpenBioNews MCP server](https://glama.ai/mcp/servers/fedor-i/OpenBioNews/badges/score.svg)](https://glama.ai/mcp/servers/fedor-i/OpenBioNews)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Zero dependencies](https://img.shields.io/badge/dependencies-0-brightgreen.svg)](pyproject.toml)

**Track biopharma competitors in official records. Every item is cited to its source.**

ClinicalTrials.gov, the FDA, the Federal Register, PubMed and SEC EDGAR, in four forms:

| | |
|---|---|
| 🌐 **[Website](https://fedor-i.github.io/OpenBioNews/)** | Filter trials, recalls, approvals, shortages and filings in your browser. No install, no login, nothing tracked. |
| 📰 **[Weekly brief](https://fedor-i.github.io/OpenBioNews/brief/)** ([RSS](https://fedor-i.github.io/OpenBioNews/brief/feed.xml), [LinkedIn newsletter](https://www.linkedin.com/newsletters/this-week-in-biopharma-records-7531562838427885568/)) | Every Monday: new industry Phase 3 trials, results posted, trials stopped (with the stated reason), FDA approvals, Class I recalls, and SEC deal and IPO filings. |
| 🤖 **[MCP server](#use-it-from-an-ai-assistant-mcp)** | Your AI assistant pulls the records with their source links instead of guessing. 10 read-only tools, no API keys. |
| 🖥️ **[Daily brief for your watch list](#quick-start)** | Runs on your machine for the companies, drugs and conditions you follow; email optional. |

<a href="https://fedor-i.github.io/OpenBioNews/">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/img/site-dark.png">
    <img alt="The OpenBioNews website: this week's brief with 25 new Phase 3 trials, 5 with results, 8 stopped, 4 FDA approvals, 0 Class I recalls and 19 SEC filings, beside the largest new Phase 3 trials by participants" src="docs/img/site-light.png">
  </picture>
</a>

**Add the MCP server in one click:**
[![Install in VS Code](https://img.shields.io/badge/VS_Code-Install_OpenBioNews-0098FF?logo=visualstudiocode&logoColor=white)](https://insiders.vscode.dev/redirect/mcp/install?name=openbionews&config=%7B%22command%22%3A%22uvx%22%2C%22args%22%3A%5B%22--with%22%2C%22mcp%22%2C%22openbionews%22%2C%22mcp%22%5D%7D)
[![Add to Cursor](https://cursor.com/deeplink/mcp-install-dark.svg)](https://cursor.com/en/install-mcp?name=openbionews&config=eyJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyItLXdpdGgiLCJtY3AiLCJvcGVuYmlvbmV3cyIsIm1jcCJdfQ==)
Or in Claude Code: `claude mcp add openbionews -- uvx --with mcp openbionews mcp`
(these need [uv](https://docs.astral.sh/uv/); for Claude Desktop see [the MCP section](#use-it-from-an-ai-assistant-mcp)).

---

OpenBioNews reads primary sources for the companies, drugs and conditions you
watch: **ClinicalTrials.gov**, the **FDA** (recalls, approvals, shortages, adverse
events, labels), the **Federal Register**, **PubMed** and **SEC EDGAR**. It ranks
what changed and writes a clean daily brief (Markdown, a web page, plain text or
RSS, optionally straight to your inbox) where every sentence links back to the
official record. The same sources are available to AI assistants through
its **MCP server**. Trade-press news feeds are optional and off by default.

- 🆓 **Free and open** (MIT). No account, no subscription, no server to rent.
- 🔬 **Primary sources, cited to the sentence.** Track **ClinicalTrials.gov**,
  **FDA** (recalls, approvals, shortages) and **SEC EDGAR** by company, drug or
  condition, and *every sentence* of every brief carries a numbered citation back
  to the exact source record. It's deterministic (verbatim from the record), so
  there's nothing to hallucinate. **No LLM required**.
- 🔔 **Tells you what *changed*.** Remembers each trial/filing/record between runs
  and surfaces the diff (a trial gone to *Terminated*, results posted, a recall
  reclassified), so you read the change, not the same snapshot twice.
- 🎯 **Watch by theme, not just disease.** One-tap groups seed your watch list:
  therapeutic areas *and* thematic cohorts like **AI in drug discovery**, **NAM**,
  gene/cell therapy, CRISPR, mRNA, ADCs, radiopharma, GLP-1/obesity. Stack several.
- 🖥️ **Runs everywhere.** Windows, macOS and Linux. Pure Python, no build step.
- 🔌 **Bring your own LLM, or none.** The cited facts are always deterministic;
  an optional local model (Ollama) or OpenAI-compatible API only adds a clearly
  labelled *"Why it matters"* interpretation on top. The AI never touches the
  record, and there's nothing to hallucinate into it. Runs fully offline.
- 🧩 **Zero dependencies.** The core runs on the Python standard library. If you
  have Python, you can run it.
- 🥇 **Curated, not a firehose.** Records are de-duplicated and ranked by
  importance, with a read-time estimate.
- 📰 **News feeds if you want them.** Add trade-press RSS/Atom bundles (STAT,
  Endpoints, FDA press releases…) alongside the records. Opt-in, never required.
- 📬 **Optional email delivery.** Have it mail you the digest every morning via
  any SMTP server.
- 🔒 **Private.** Your watch list and reading habits stay on your machine. With the
  local or no-LLM modes, nothing is sent anywhere.
- 🪄 **One-minute onboarding.** `openbionews setup` walks you through it and
  writes a config customized to you.

> Building the brief is deterministic: fetching, ranking and citing official
> records needs no AI. An LLM is optional and only adds a clearly labelled
> interpretation on top, so the cited facts never pass through a model.

---

## Quick start

You need **Python 3.9 or newer**. Check with `python3 --version` (on Windows,
`py --version`).

Install from PyPI:

```bash
pip install openbionews            # core: pure standard library, no deps
pipx install "openbionews[mcp]"    # optional: + MCP server for AI assistants (Python 3.10+)

openbionews run --demo             # try it offline with bundled sample data
openbionews setup                  # personalize (interactive, ~1 minute)
openbionews run                    # build today's brief
```

With no setup at all, `openbionews run` reads the FDA sources that need no watch
list (recalls, approvals, shortages, Federal Register notices). Add companies,
drugs or conditions in `setup` to bring in trials, PubMed and SEC filings.

That's it: your brief is written to the `digest/` folder as
`digest-YYYY-MM-DD.md` (plus a `latest.md` you can always point to).

Prefer to run from source (or hack on it)? Clone and skip the install:

```bash
git clone https://github.com/fedor-i/OpenBioNews.git
cd OpenBioNews
python3 -m openbionews run --demo
```

### Works on Windows, macOS, and Linux

The tool is pure Python and platform-independent. Command names differ slightly:

| | macOS / Linux | Windows |
| --- | --- | --- |
| Run a module | `python3 -m openbionews …` | `py -m openbionews …` |
| Set an env var (this shell) | `export KEY=value` | `set KEY=value` (cmd) · `$env:KEY="value"` (PowerShell) |
| Schedule it | `cron` | Task Scheduler |

After `pip install .`, the `openbionews` command works the same on every
platform. Output is written as UTF-8 everywhere.

### Optional: install it as a command

```bash
pip install .
openbionews setup      # now available as a plain command
openbionews run
```

---

## Onboarding: `openbionews setup`

The setup wizard is the heart of OpenBioNews. It asks a handful of questions
(each with a sensible default you can accept by pressing **Enter**) and writes a
config file customized to you:

1. **Name your brief** (e.g. *"My Morning Bio Brief"*).
2. **Build a watch list**: companies, conditions, drugs, terms. Start from a
   **therapeutic-area preset** (oncology, cardiometabolic, rare disease,
   neurology, immunology, infectious disease) or a **thematic group** (AI, NAM,
   gene/cell therapy…), then tweak. Optional: without one you still get all
   recent FDA recalls, approvals, shortages and notices.
3. **Pick the primary sources**: ClinicalTrials.gov, FDA recalls / approvals /
   shortages, Federal Register, PubMed, SEC EDGAR, each cited to its record
   (see below).
4. **Optionally add news feeds.** Trade-press bundles (Biotech & Pharma,
   Regulatory (FDA/EMA), Preprints (bioRxiv/medRxiv), Life Science & Research,
   Health, Science, Tech, World) or your own RSS URLs. Off unless you say yes.
5. **Focus it.** Optionally keep only items mentioning certain keywords, or
   always drop others.
6. **Choose how summaries are written**: no LLM, local Ollama, or an
   OpenAI-compatible API.
7. **Pick an output format**: Markdown, HTML, text, or an **RSS feed** you can
   subscribe to in any reader.

The result is `openbionews.config.json` in the current folder. Re-run `setup`
any time to change it, or edit the file directly (see
[`config.example.json`](config.example.json)).

---

## Choosing an LLM (or not)

OpenBioNews works three ways. You choose during setup; you can switch any time.

### 1. No LLM (default): free, instant, offline
Summaries are the record's own opening sentences. No model, no network, no
setup. Great for a fast, private digest.

### 2. Local model via Ollama: free and private
Install [Ollama](https://ollama.com), pull a small model, and OpenBioNews talks
to it on your machine. Nothing leaves your computer.

```bash
ollama pull llama3.2        # or qwen2.5, phi3, gemma2, small models are fine
# choose "Local model via Ollama" in `openbionews setup`
```

### 3. Any OpenAI-compatible API
Works with OpenAI, OpenRouter, Groq, Together, LM Studio, llama.cpp's server,
vLLM, and more. During setup, give the base URL, model name, and the **name of
an environment variable** that holds your API key. The key is read from the
environment and is **never written to the config file**.

```bash
export OPENAI_API_KEY=sk-...      # or whatever variable you named
openbionews run
```

If a summary call ever fails (rate limit, network blip), that story quietly
falls back to the no-LLM summary; the run never aborts.

---

## Primary sources: traced to the document

OpenBioNews reads **official primary records**, not trade press, and traces
every development back to its source document.

Nine connectors are built in. You keep **one watch list** (companies,
conditions, drugs, terms) and switch on whichever official sources you want:

- **ClinicalTrials.gov**: trial developments (registration, status, phase),
  cited to the NCT record.
- **openFDA drug recalls**: enforcement reports (reason, Class I/II/III,
  status), cited to the FDA record.
- **openFDA drug approvals**: Drugs@FDA approvals, original and supplemental
  (new indication), cited to the Drugs@FDA page.
- **openFDA drug shortages**: current/resolved shortages (reason, status,
  category), cited to the FDA Drug Shortages database.
- **openFDA drug adverse events (FAERS)**: most-reported reactions per drug
  (spontaneous report counts, not incidence), cited to the openFDA query.
- **openFDA drug labeling**: the current FDA label, its indications and whether a drug
  carries a boxed warning, cited to the openFDA label record.
- **Federal Register**: FDA guidances, advisory-committee notices and rules,
  cited to the Federal Register document.
- **PubMed**: recent biomedical literature (NCBI E-utilities), cited to the
  PubMed record (and DOI when present).
- **SEC EDGAR**: filings (8-K, 10-K, S-1, 424B, 13D/G, DEF 14A, Form 4…), cited
  to the filing document. SEC asks for a contact User-Agent; set your email in
  `connectors.edgar.user_agent`.

```jsonc
"watchlist": {
  "sponsors": ["Moderna", "Vertex Pharmaceuticals"],
  "conditions": ["cystic fibrosis"],
  "interventions": ["mRNA-1345"],
  "terms": []
},
"connectors": {
  "clinicaltrials":    { "enabled": true, "recent_days": 30 },
  "openfda":           { "enabled": true, "recent_days": 30 },
  "openfda_approvals": { "enabled": true, "recent_days": 90 },
  "openfda_shortages": { "enabled": true, "recent_days": 60, "statuses": ["Current"] },
  "edgar":             { "enabled": true, "recent_days": 30, "forms": ["8-K"],
                         "user_agent": "Your Name your@email.com" }
}
```

The setup wizard builds this for you, and `openbionews doctor` verifies each
source. Every story renders with a tag and a source line:

```
### Study of DrugX in Advanced Solid Tumors
*Recruiting · Phase 2 · Acme Bio · ClinicalTrials.gov · 20 Sep*
A phase 2 study evaluating DrugX…
↳ Source: ClinicalTrials.gov NCT01234567
```

No API keys are required. Because the connectors run on your machine, they can
set the `User-Agent` SEC requires and are not subject to the browser CORS limits
that constrain the hosted web page, so this is the reliable path for SEC data.

---

## Weekly brief

Every Monday a GitHub Action publishes **[This week in biopharma records](https://fedor-i.github.io/OpenBioNews/brief/)**
([RSS](https://fedor-i.github.io/OpenBioNews/brief/feed.xml)), written for business-development
and competitive-intelligence analysts: new industry Phase 3 trials, Phase 3 results posted,
Phase 3 trials stopped (with the stated reason), original FDA approvals (generics left out),
Class I recalls and FDA notices. Every item links to its official record, and a source that
couldn't be reached shows as unavailable, never as "none". The run also leaves a LinkedIn
draft in its summary to review before posting. Build one yourself with
`python tools/weekly_brief.py --end YYYY-MM-DD`.

## Hosted web version: filter in your browser, no install

For people who just want to **click and filter**, there's a single-page web app
in [`docs/index.html`](docs/index.html) with a tab for each source, plus a
cross-agency **Insights** digest. A first visit opens on **ready-made views**
(terminated Phase 3 trials, industry Phase 3 activity this week, Class I recalls,
current shortages, GLP-1 / ADC / radiopharmaceutical trials); each is an ordinary
shareable link, and a daily CI job opens every one against the live APIs.

- **Clinical trials**: filter ClinicalTrials.gov by company, condition, drug,
  status, phase, **recency** ("updated within N days"), and
  **industry-sponsored only**.
- **FDA drug recalls**: filter openFDA enforcement reports by firm, product,
  reason, classification (Class I/II/III), status, **report-date recency**, and
  **voluntary vs. FDA-mandated**.
- **FDA drug approvals**: Drugs@FDA approvals (original + supplemental) by
  company or drug, within a chosen window.
- **FDA drug shortages**: current/resolved shortages by drug or company.
- **SEC filings**: full-text search SEC EDGAR by company/ticker/keyword,
  **filing type** (8-K, 10-K, S-1, 424B, 13D/G, DEF 14A, Form 4…), and
  **filed-within** recency; each result links to the filing document. (SEC does
  not reliably allow in-browser cross-origin requests, so when a visitor's
  browser is blocked, this tab falls back to opening the same search on SEC's
  official EDGAR site with the filters applied.)
- **FDA adverse events (FAERS)**: most-reported reactions for a drug (signal,
  not incidence), cited to the openFDA query.
- **FDA labels**: current label indications and boxed-warning status per drug.
- **Federal Register**: FDA guidances, advisory-committee notices and rules.
- **Insights (beta)**: a deterministic, no-LLM cross-agency digest over a time
  window: key stats, emergent themes, a word cloud, rising terms and a
  BM25-ranked source list, every figure counted from the cited records beneath it.

Both query the source **live in the browser**, show a link to each source
record, and support **shareable links** (copy a link that reproduces the exact
filtered view). No server, no backend, no tracking.

**Host it free on GitHub Pages:**

1. Repo → **Settings → Pages → Build and deployment**.
2. **Source: GitHub Actions** (the included workflow deploys `docs/`), *or*
   *Deploy from a branch* → **`main`** / **`/docs`**.
3. Your page goes live at `https://fedor-i.github.io/OpenBioNews/`.

Point a custom domain at it in the same settings page if you like. Because it's
static and calls the public APIs directly, it costs nothing to run and scales to
any number of visitors.

---

## Use it from an AI assistant (MCP)

The core has no LLM and invents nothing, but any assistant that speaks the
[Model Context Protocol](https://modelcontextprotocol.io) (Claude Desktop, Claude
Code, …) can call OpenBioNews as a tool to pull **primary-source** records, each
returned with the exact URL it traces to. The AI gets grounded, citable facts; it
never sees our prose.

It's listed in the official [MCP Registry](https://registry.modelcontextprotocol.io)
as `io.github.fedor-i/openbionews`, so clients that browse the registry can install it
directly (they run `uvx --with mcp openbionews mcp`).

**The MCP server needs Python 3.10+** (the `mcp` SDK requires it; the core
pipeline still runs on 3.9). Install it with an isolated installer so the
`openbionews` command lands on your `PATH`, which the MCP config below relies on:

```bash
pipx install "openbionews[mcp]"              # recommended: isolated, command on PATH
# or
uv tool install "openbionews[mcp]"           # same idea, via uv
# or, into an environment you manage yourself:
python3 -m pip install "openbionews[mcp]"    # use python3.10+; see the note below

openbionews mcp                              # speaks MCP over stdio
```

> **On Python 3.9** `pip install "openbionews[mcp]"` can't install the `mcp` SDK,
> so the extra resolves to nothing and you get the core without the server. Use
> Python 3.10+ (`pipx install "openbionews[mcp]" --python python3.12`). A plain
> `pip install --user` also warns that its script directory isn't on `PATH`,
> which breaks the `"command": "openbionews"` config below. Prefer `pipx`/`uv`,
> or point `"command"` at `python3` with `"args": ["-m", "openbionews", "mcp"]`.

Ten tools exposed: `search_clinical_trials`, `search_fda_recalls`,
`search_fda_approvals`, `search_fda_shortages`, `search_fda_adverse_events`,
`search_fda_labeling`, `search_federal_register`, `search_pubmed`,
`search_sec_filings`, and `watchlist_digest` (every source at once).

The output is shaped for LLM callers:

- **Lean by default: the citation never drops.** Each record keeps one
  `source: {id, name, url, kind}` object: `source.url` *is* the citation link, always
  present, alongside the record `id` and `date`. Lean only collapses the three
  repeated copies of that link into one; the "every record cited" guarantee holds in
  lean exactly as in verbose. Pass `verbose=true` for the full `citations[]` array and
  raw `meta` (e.g. a PubMed DOI also rides in `source.also`).
- **The numbers travel in `facts`**: enrollment, start/primary-completion dates and
  primary endpoints for trials; reaction counts for FAERS; form/filer/accession for
  SEC; and so on. A model should cite these rather than infer figures. (SEC returns
  the filing *pointer*, not extracted financials; read the cited document for those.)
- **A trustworthy negative**: a successful-but-empty search returns
  `status: "no_current_results"` with the `query_used` and `as_of` date, so "not in
  shortage as of 2026-10-20" is a citable fact, not an inference from a bare `0`.
  It's only ever returned when the search truly matched nothing; paging past the
  end gives an empty page with a `page_note` instead, and a malformed `since` is an
  error, so the negative stays trustworthy.
- **Provenance on every block**: `endpoint`, `retrieved_at`, `as_of`.
- **A relevance signal, and a filter**: each result carries `match: {terms, where}`
  showing which query terms actually hit and where. `search_clinical_trials` goes
  further and **drops** strays by default (`require_match=true`): a study the registry
  returns for a different drug, where the query term appears in no field, is removed.
  Set `require_match=false` to see everything and filter yourself via `match`.
  `search_pubmed` has the option too but leaves it **off** by default: PubMed matches
  on abstracts and MeSH terms the tool doesn't fetch, so its `match` only sees titles.
- **SEC entity scoping**: `search_sec_filings` has two modes. Give `company` (a name,
  ticker, or raw CIK; `query` optional) and it resolves the subject to its CIK and
  returns only that registrant's *own* filings, so a fund's 13F or an NPORT-P that
  merely lists the ticker is excluded (unresolvable names come back as
  `entity_not_found`). Give only `query` for a document full-text search;
  `own_filer_only=true` applies the same entity scoping to a bare `query`.
- **Monitoring + paging**: `since` (YYYY-MM-DD) filters to new records and flags each
  `is_new`; `limit` (max 100) / `offset` page through results with a `truncated` flag;
  `watchlist_digest` takes `sources=[...]` to query only the agencies you need (an
  unknown key is rejected, not silently skipped). Trial `phase` accepts combined
  values such as `"2/3"` (Phase 2 or 3).
- **Relevance ranking**: every search tool attaches a deterministic score (0–1) to
  each result, reports `ranked_by`, and takes `rank_by` to pick the intent:
  - `recency` (default): what's new, most recently updated first.
  - `relevance`: lexical **keyword match**, over a wider recent candidate pool. Use it
    to find records containing your terms; use `salience` when you want the important
    ones.
  - `salience`: **what matters**. For trials, an equal blend of enrollment, phase,
    results-posted and maturity (completed/with-results > just-recruiting), with recency
    and keyword match dropped (validated against landmark-trial recall), so a pivotal
    Phase-3/outcomes trial isn't crowded out by a fresher Phase-4. (Recalls weight
    severity; approvals priority; shortages current-vs-resolved.) It searches a **wide
    window and pool**, so a landmark older study can surface instead of being cut by the
    recency window. Sources without a salience signal fall back to `relevance` with a
    `ranking_note`. Salience needs no query, e.g. `search_fda_recalls(rank_by="salience")`
    lists the most serious recent recalls first.

  The per-signal breakdown is in `relevance_components` under `verbose`, and
  `watchlist_digest` applies the chosen mode within each source block. This is
  classical scoring: it only orders records that already cite themselves, and invents
  nothing.
- **Semantic ranking (optional `[ml]` extra)**: `rank_by="semantic"` ranks by meaning
  rather than keywords, using TF-IDF + LSA (`pip install "openbionews[ml]"`; classical,
  local, deterministic, no LLM). It surfaces an on-topic record whose wording differs
  from the query. Without the extra it falls back to lexical `relevance` and says so in
  a `ranking_note`. Results report `ranked_by`.

To register it with Claude Desktop (or Claude Code), add this to your MCP config
(`claude_desktop_config.json`).

> **Use an absolute path for `command`.** The desktop app does **not** inherit your
> shell's `PATH`, so a bare `"command": "openbionews"` (or `"uvx"`) usually fails to
> launch. Find the installed binary with `which openbionews` (after `pipx`/`uv tool
> install`) and paste that full path. On macOS it's typically
> `~/.local/bin/openbionews` (pipx) or `~/.local/bin/openbionews` / the uv tools dir.

```json
{
  "mcpServers": {
    "openbionews": {
      "command": "/Users/you/.local/bin/openbionews",
      "args": ["mcp"],
      "env": { "OPENBIONEWS_EDGAR_UA": "Your Name your@email.com" }
    }
  }
}
```

If you'd rather not hard-code a path, point `command` at the Python that has the
package and run it as a module, which is more portable across machines:

```json
{
  "mcpServers": {
    "openbionews": {
      "command": "/usr/bin/python3",
      "args": ["-m", "openbionews", "mcp"],
      "env": { "OPENBIONEWS_EDGAR_UA": "Your Name your@email.com" }
    }
  }
}
```

**Set `OPENBIONEWS_EDGAR_UA` if you'll use `search_sec_filings`**: SEC rejects EDGAR
requests without a descriptive User-Agent, so skipping it returns a 403 (the tool now
says exactly this and names the variable, rather than surfacing raw 403 HTML). Set it
to `"Your Name your@email.com"`. The other sources don't need it.

Then ask your assistant things like *"any Class I drug recalls for Moderna in the last
90 days?"* and it will call the tool and answer from the cited records.

### Add the agent skill (recommended)

[`skills/openbionews/SKILL.md`](skills/openbionews/SKILL.md) teaches the assistant how
to use these tools well: which tool fits which question, when to rank by importance,
how to phrase queries, and to cite every fact and quote numbers only from the record.
It also says how to read a dated "no results" and which limits to state (FAERS counts
aren't incidence; SEC results are filing pointers).

**Claude Code**: install it for all your projects:

```bash
mkdir -p ~/.claude/skills/openbionews
curl -fsSL https://raw.githubusercontent.com/fedor-i/OpenBioNews/main/skills/openbionews/SKILL.md \
  -o ~/.claude/skills/openbionews/SKILL.md
```

**Claude apps**: zip the `skills/openbionews` folder and upload it under
Settings → Capabilities → Skills. **Other agents** that support Agent Skills: copy the
folder into their skills directory.

---

## Commands

| Command | What it does |
| --- | --- |
| `openbionews setup` | Interactive onboarding; writes your config. |
| `openbionews mcp` | Run the MCP server so an AI can call the primary-source connectors. |
| `openbionews run` | Build today's digest and write it to `digest/`. |
| `openbionews run --demo` | Build a digest offline from bundled sample data. |
| `openbionews run --stdout` | Print the digest instead of writing a file. |
| `openbionews run --format html` | Override the output format for one run. |
| `openbionews run --no-summaries` | Headlines and links only. |
| `openbionews run --email` | Also email the digest (uses your email config). |
| `openbionews doctor` | Check your config, sources, feeds, LLM, and email. |
| `openbionews sources` | List the optional news-feed bundles. |

Use `-c path/to/config.json` to use a config file somewhere other than the
current directory (or set `OPENBIONEWS_CONFIG`).

---

## Run it every morning (automation)

OpenBioNews is a plain command, so any scheduler works.

**macOS / Linux (cron)**: build a digest every weekday at 7am:

```cron
0 7 * * 1-5  cd /path/to/OpenBioNews && /usr/bin/python3 -m openbionews run
```

**Windows (Task Scheduler)**: create a Basic Task that runs
`python -m openbionews run` in the project folder on your schedule.

Point your reader, a static-site folder, or an email script at
`digest/latest.<ext>`. With `format: rss` (or `openbionews run --format rss`),
that's `digest/latest.xml`: a standard RSS feed you can subscribe to in any
feed reader, so a scheduled run keeps your reader up to date automatically.

---

## Email delivery (optional)

Have OpenBioNews mail you the digest every morning. Enable it during
`openbionews setup`, or set the `email` block in your config. It works with any
SMTP server (your own, Gmail with an app password, Fastmail, a work relay…).

```jsonc
"email": {
  "enabled": true,
  "smtp_host": "smtp.gmail.com",
  "smtp_port": 587,
  "use_tls": true,
  "username": "you@gmail.com",
  "password_env": "OPENBIONEWS_SMTP_PASSWORD",  // password read from this env var
  "from_addr": "you@gmail.com",
  "to_addrs": ["you@gmail.com"]
}
```

Set the password in your environment (never in the file) and run:

```bash
export OPENBIONEWS_SMTP_PASSWORD=your-app-password   # Windows: set / $env:
openbionews run --email
```

The email is sent as both a formatted HTML version and a plain-text fallback.

---

## Curation & "why it matters"

OpenBioNews doesn't just dump every headline. Stories are:

1. **De-duplicated** (the same development from several sources, or from five
   outlets with news feeds on, becomes one entry that lists them all).
2. **Ranked by importance**: a transparent, deterministic score combining how
   many sources carried it, how fresh it is, and whether the headline
   contains high-signal words (approval, acquires, phase, recall…).
3. **Capped** to the top `max_items` (and `max_per_topic`), so you get a
   focused read with a **read-time estimate** in the header.

If you use an LLM backend, turn on **"why it matters"** in setup to add a short
significance note under each summary, generated locally or with your own key. It is
always rendered as a clearly labelled *"Why it matters (AI analysis)"* line, kept
separate from the deterministic, cited facts above it so interpretation is never
mistaken for a sourced claim.

> **Pick a capable model for this note.** The cited facts never touch an LLM, but the
> optional note does, and a *small* local model will confabulate. In our testing a
> 9B model invented a precise, fake net-loss figure when the numbers weren't in front
> of it. Prefer a strong model (a frontier API, or a larger local model with good
> instruction-following) for "why it matters"; treat a tiny model's note as throwaway.
> If a note ever states a number, trust the cited record, not the note.

---

## How it works

```
primary sources ─┐
 (trials, FDA,   ├─▶ filter ─▶ cluster ─▶ rank ─▶ summarize ─▶ render ─▶ brief
  PubMed, SEC…)  │  (keywords) (group     (biggest  (LLM or   (md/html/
news feeds ──────┘              duplicates) first)  no-LLM)   text/rss)
 (optional RSS)
```

Everything except the optional summary step is **deterministic**: items are
grouped by how much their headlines overlap (Jaccard similarity of title
tokens), so results are reproducible and need no AI. See
[`ARCHITECTURE.md`](ARCHITECTURE.md) for a module-by-module tour.

---

## Optional news feeds

The brief doesn't need them, and they're off by default. If you also want trade
press next to the records, say yes to news feeds in `openbionews setup` (run
`openbionews sources` to see the bundles), or edit the `feeds` list in your config:

```json
{
  "feeds": [
    { "name": "My Favorite Blog", "url": "https://example.com/feed.xml", "topic": "biotech" }
  ]
}
```

Any RSS 2.0 or Atom feed works. Run `openbionews doctor` to confirm a new feed
is reachable.

---

## Privacy

- **No-LLM and Ollama modes send nothing off your machine.** OpenBioNews only
  queries the official sources (and any feeds) you enable.
- **API mode** sends record titles and descriptions to the
  endpoint you configured, only to write summaries. Your API key stays in your
  environment, never in the config file.
- No telemetry, ever.

---

## Requirements

- Python 3.9+ (standard library only for the core).
- Optional: [`feedparser`](https://pypi.org/project/feedparser/) for wider feed
  compatibility (`pip install .[feeds]`).
- Optional: [Ollama](https://ollama.com) for a free local model.

---

## Contributing

Contributions of every size are welcome: a typo fix, a new feed, or a whole new
primary-source connector. Start with [`CONTRIBUTING.md`](CONTRIBUTING.md), see
where things are headed in [`ROADMAP.md`](ROADMAP.md), and check the
[good first issues](https://github.com/fedor-i/OpenBioNews/issues?q=is%3Aopen+label%3A%22good+first+issue%22).

The test suite runs with no dependencies (each file prints ok/FAIL per test):

```bash
python3 tests/test_pipeline.py      # core pipeline
python3 tests/test_web_insights.py  # hosted Insights analytics (structure guards)
python3 tests/test_mcp.py           # MCP tool logic
python3 tests/test_mcp_server.py    # MCP server wiring (skips without the mcp extra)
```

CI runs these on Linux, macOS and Windows across Python 3.9–3.12 on every pull
request. Releases publish to PyPI automatically ([`RELEASING.md`](RELEASING.md)).

## License

[MIT](LICENSE). Free to use, modify, and redistribute. This is an independent,
community-oriented, open-source tool.
