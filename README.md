# bf_trail_loader

Rheumatoid arthritis (RA), Phase 2 trials from ClinicalTrials.gov, stored in Postgres.
Full DDL: [schema.sql](schema.sql). Sample API response: [samples/study.json](samples/study.json).

## Schema

### `trials`

One row per trial.

| Column | Type | Notes |
|---|---|---|
| `nct_id` | TEXT, PK | Natural key from the API |
| `title` | TEXT | |
| `overall_status` | TEXT | Filterable (`status`) |
| `phase` | TEXT | Always `PHASE2` under the current filter |
| `lead_sponsor` | TEXT | Single value, so a plain column |
| `lead_sponsor_class` | TEXT | |
| `start_date` | TEXT | Stored as given; precision varies |
| `completion_date` | TEXT | Nullable |
| `enrollment` | INTEGER | |
| `last_update_post_date` | TEXT | Compared on re-sync to detect changes |
| `raw_json` | JSONB | Full API record for the trial |

### `trial_conditions`

One row per (trial, condition). Filterable by `condition`.

| Column | Type | Notes |
|---|---|---|
| `nct_id` | TEXT, FK → `trials.nct_id` | `ON DELETE CASCADE` |
| `condition` | TEXT | |

Primary key: `(nct_id, condition)`.

## Design decisions

**RA is selected by MeSH term, not free-text condition.**
Sponsors write conditions however they like. In the sample alone, the same disease appears as
"Rheumatoid Arthritis", "Arthritis, Rheumatoid" and "Moderate and Severe Rheumatoid Arthritis".
The MeSH term is the normalized label ClinicalTrials.gov assigns, so filtering on it catches all
of these spellings without a hand-maintained synonym list.

**Pure Phase 2 only.**
Combined-phase trials (Phase 1/2, Phase 2/3) are excluded. They are a different kind of study
(dose-finding or confirmatory work mixed in), and mixing them in would blur any Phase 2 comparison.
Because every row is `PHASE2`, `phase` is a single plain column on `trials`. A phases child table
would only be needed if combined phases were ever included.

**No collaborator or MeSH tables, but `raw_json` is kept.**
Neither is needed by the current queries, which filter on status, sponsor, condition and phase.
Collaborators and MeSH terms are still in `raw_json`, so they can be added later by backfilling
from stored data instead of re-fetching. This keeps the schema small without losing anything.

**No lookup tables.**
Status, sponsor class and sponsor name are stored as the API's own strings. The values are few
and stable, and the API is the source of truth for them. A lookup table would add joins and an
extra sync step to keep it up to date, with no benefit at this size. Indexes on the filter columns
cover the query speed.

**Dates are stored as text.**
The API gives dates at varying precision (`2008-05` vs `2022-11-30`), and a month-only date can't
be turned into a real `DATE` without inventing a day. Text keeps exactly what the source said.
ISO-format strings still sort correctly. `completion_date` is nullable because some trials have
none (e.g. NCT02251210).
