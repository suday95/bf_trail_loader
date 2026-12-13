# 🧬 bf_trail_loader

> Phase 2 **rheumatoid arthritis** trials from ClinicalTrials.gov, loaded into SQLite, kept fresh
> on every re-sync **without duplicates**, and searchable by condition, phase, status and sponsor.

**One file of Python · standard library only · two tables · 459 trials**

Full DDL: [schema.sql](schema.sql) · Sample API response: [samples/study.json](samples/study.json)

---

## ⚡ Quick start

Requires Python 3.8+. Nothing to install.

```bash
python3 trials.py sync        # fetch all matching trials and upsert them (safe to re-run)
python3 trials.py query --condition psoriatic --status recruiting --sponsor pfizer
python3 -m unittest -v        # tests, no network needed
```

All `query` filters are optional and can be combined:

| Flag | Matches | Example |
|---|---|---|
| `--condition` | partial, case-insensitive | `--condition psoriatic` |
| `--sponsor` | partial, case-insensitive | `--sponsor pfizer` → "Pfizer Inc." |
| `--status` | exact (input case doesn't matter) | `--status "not yet recruiting"` |
| `--phase` | exact | `--phase phase2` |

---

## 🗺️ How it fits together

```mermaid
flowchart LR
    U(["👤 You"])
    SY["🔄 trials.py <b>sync</b>"]
    QU["🔍 trials.py <b>query</b>"]
    API[("🌐 ClinicalTrials.gov<br/>API v2")]
    DB[("💾 trials.db<br/>SQLite")]
    OUT["📋 matching trials"]

    U --> SY
    U --> QU
    SY <-- "pages of 100<br/>follow nextPageToken" --> API
    SY -- "upsert · one transaction" --> DB
    QU -- "SELECT with ? params" --> DB
    QU --> OUT
```

---

## 🎯 What gets loaded

```
filter.advanced = AREA[ConditionMeshTerm]"Arthritis, Rheumatoid"
                  AND AREA[Phase]PHASE2 AND NOT AREA[Phase]PHASE1 AND NOT AREA[Phase]PHASE3
```

```mermaid
flowchart LR
    A["🔎 free-text search<br/><b>676</b> trials"]
    B["🏷️ RA by MeSH term<br/><b>571</b> trials"]
    C["🎯 pure Phase 2<br/><b>459</b> trials"]
    A -- "drop off-topic matches<br/>(e.g. Sjögren's)" --> B
    B -- "drop 112 Phase 1/2<br/>and Phase 2/3 trials" --> C
```

*Counts at time of writing; new trials get registered over time.*

---

## 🗄️ Schema

```mermaid
erDiagram
    trials ||--o{ trial_conditions : "has 1..n"
    trials {
        TEXT nct_id PK "e.g. NCT00665626"
        TEXT title
        TEXT overall_status "RECRUITING, COMPLETED, ..."
        TEXT phase "always PHASE2"
        TEXT lead_sponsor
        TEXT lead_sponsor_class "INDUSTRY, OTHER, ..."
        TEXT start_date "YYYY-MM or YYYY-MM-DD"
        TEXT completion_date "nullable"
        INTEGER enrollment
        TEXT last_update_post_date "informational"
        TEXT raw_json "fetched JSON, sorted keys"
    }
    trial_conditions {
        TEXT nct_id PK, FK "ON DELETE CASCADE"
        TEXT condition PK "as registered"
    }
```

- **`trials`**: one row per trial, keyed by the NCT ID the registry already guarantees is unique.
- **`trial_conditions`**: one row per (trial, condition). A trial has *one* lead sponsor but a
  *list* of conditions, and a list can't live in one column without breaking filtering. The
  composite primary key `(nct_id, condition)` makes a duplicate condition impossible at the database level.
- **`raw_json`** holds the trial's API record as fetched (requested fields only, keys sorted),
  so new columns can be backfilled and changes detected (see below).

---

## 🔄 How sync works

```mermaid
flowchart TD
    S(["🚀 python3 trials.py sync"]) --> F["🌐 fetch a page of 100"]
    F --> T{"nextPageToken?"}
    T -- "yes" --> F
    T -- "no, all pages in memory" --> B["🔒 BEGIN transaction"]
    B --> L["take next trial"]
    L --> C{"raw_json same<br/>as stored?"}
    C -- "yes" --> UN["😴 unchanged · skip"]
    C -- "no" --> UP["📝 INSERT … ON CONFLICT(nct_id)<br/>DO UPDATE"]
    UP --> D["🧹 delete its conditions"]
    D --> I["➕ insert current conditions"]
    UN --> M{"more trials?"}
    I --> M
    M -- "yes" --> L
    M -- "no" --> OK(["✅ COMMIT<br/>print inserted / updated / unchanged"])
    B -. "any error" .-> RB(["🛑 ROLLBACK<br/>database unchanged"])
```

1. **Fetch.** Follow `nextPageToken` until the API returns none. `pageSize` is 100, not the max of
   1000, so the pagination path really runs on every sync (5 pages) instead of hiding behind one page.
   Failed requests are retried with backoff (1s, 2s).
2. **Detect changes.** Compare the fetched JSON with the stored `raw_json`. Identical → skip.
   This catches *any* change in the fetched data, including a new field added to the request,
   which a `last_update_post_date` check would miss.
3. **Upsert.** `INSERT ... ON CONFLICT(nct_id) DO UPDATE`: new NCT ID → insert, existing → update in
   place. `INSERT OR REPLACE` was avoided on purpose: in SQLite it deletes and re-inserts the row,
   which would fire `ON DELETE CASCADE` and wipe the trial's conditions.
4. **Replace child rows.** Delete the trial's conditions and insert the current list. That's simpler and
   safer than diffing old vs new.
5. **One transaction.** Everything commits together at the end or rolls back on any error.

A second run with no upstream changes prints `{'inserted': 0, 'updated': 0, 'unchanged': 459}`.

---

## 🔍 How queries work

Filters are appended to `WHERE 1=1` as `AND ...` clauses, and every user value goes through a `?`
placeholder, never string formatting. Input like `x' OR '1'='1` is searched as literal text
(0 results) instead of changing the query.

The condition filter uses `EXISTS`, not `JOIN`. That was a real bug found while building this:

```mermaid
flowchart LR
    subgraph J["❌ JOIN"]
        direction TB
        J1["NCT2 + Rheumatoid Arthritis"]
        J2["NCT2 + Psoriatic Arthritis"]
    end
    subgraph E["✅ EXISTS"]
        direction TB
        E1["NCT2"]
    end
    Q["--condition arthritis"] --> J
    Q --> E
    J --> JR["485 rows · trials counted twice"]
    E --> ER["452 trials · each once"]
```

A JOIN returns one row per *matching condition*, so a trial with two matching conditions shows up
twice. `EXISTS` asks a yes/no question per trial: "does it have a matching condition?"

---

## 🧠 Design decisions

**RA is selected by MeSH term, not free-text condition.**
Sponsors write conditions however they like. The stored data has "Rheumatoid Arthritis" (348),
"Arthritis, Rheumatoid" (67), "Rheumatoid Arthritis (RA)" (23) and "Rheumatoid Arthritis." (2).
The MeSH term is the normalized label ClinicalTrials.gov assigns, so filtering on it catches every
spelling without a hand-maintained synonym list, and drops off-topic free-text matches.
Trials studying RA *alongside* other conditions carry the RA MeSH term too and are included;
I rely on the registry's classification rather than second-guessing it.

**Pure Phase 2 only.**
Combined-phase trials (Phase 1/2, Phase 2/3) are a different kind of study, with dose-finding or
confirmatory work mixed in, and including them would blur any Phase 2 comparison. Because every row is
`PHASE2`, `phase` is a plain column; a phases child table would only be needed if combined phases
were ever included.

**No collaborator or MeSH tables, but `raw_json` is kept.**
Neither is needed by the required queries. Both are in the requested fields, so they're in
`raw_json` and can be backfilled into tables later without re-fetching.

**No lookup tables.**
Status, sponsor class and sponsor name are stored as the API's own strings. A lookup table would
add a join to every query and a "find or insert" step to every sync, with no benefit at this size.
It also wouldn't fix the real mess: "AbbVie" and "AbbVie (prior sponsor, Abbott)" would still be two rows.

**No indexes.**
At ~460 rows a full scan is instant. `EXPLAIN QUERY PLAN` also showed the `LIKE '%x%'` searches
can't use an index anyway, because a leading wildcard gives no starting point in a sorted index. If the
data grows, an index on `overall_status` is the one that would help.

**Dates are stored as text.**
The API gives dates at varying precision (`2008-05` vs `2022-11-30`); a month-only date can't become
a real `DATE` without inventing a day. ISO strings still sort correctly. `completion_date` is
nullable because some trials have none (e.g. NCT02251210).

**Conditions are stored as registered, not normalized.**
Cleaning rules break things (dropping "(RA)" would also mangle "Systemic Sclerosis (SSc)").
Queries use case-insensitive partial matching instead.

---

## ✅ Tests

`test_trials.py` runs against an in-memory database using `samples/study.json`:

- syncing the same data twice inserts nothing new, and row counts in both tables stay the same;
- a changed trial is updated in place, not duplicated;
- a trial with two matching conditions is returned once by `--condition` (the JOIN bug can't come back);
- input like `x' OR '1'='1` returns no rows instead of changing the query.

Checked by hand while building: API counts (676 → 571 → 459), re-sync idempotency on live data,
the update path, the JOIN fan-out (485 vs 452), the SQL-injection probe, and `EXPLAIN QUERY PLAN`.

---

## ⚠️ Known limitations

- Trials that stop matching the filter (removed from the registry, or re-coded to another phase or
  condition) stay in the database with their last-synced data. A `last_seen_at` column set on
  every sync would let them be flagged or deleted.
- SQLite's `LIKE` only ignores case for A–Z, so `Ö` ≠ `ö` (relevant for names like Sjögren).
- `raw_json` holds only the requested fields, not the full record, which keeps each sync ~100× smaller.

---

## 🤖 AI use

Built with Claude as a tutor and pair programmer: it explained concepts and drafted some parts of the
code and diagrams. I made the scope and design decisions and verified every step against real
data (API counts, re-sync idempotency, the JOIN duplicate bug, the injection probe), and rejected
suggestions that didn't hold up (e.g. indexes a query plan showed would never be used).
