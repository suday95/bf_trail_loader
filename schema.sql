-- SQLite schema for Phase 2 rheumatoid arthritis trials from ClinicalTrials.gov

CREATE TABLE IF NOT EXISTS trials (
  nct_id                 TEXT PRIMARY KEY,
  title                  TEXT,
  overall_status         TEXT,
  phase                  TEXT,          -- always PHASE2 under the current filter
  lead_sponsor           TEXT,
  lead_sponsor_class     TEXT,
  start_date             TEXT,          -- as given by the API; precision varies (YYYY-MM or YYYY-MM-DD)
  completion_date        TEXT,          -- nullable
  enrollment             INTEGER,
  last_update_post_date  TEXT,          -- informational; change detection compares raw_json
  raw_json               TEXT NOT NULL  -- API record as fetched (requested fields only, sorted keys)
);

CREATE TABLE IF NOT EXISTS trial_conditions (
  nct_id     TEXT NOT NULL REFERENCES trials(nct_id) ON DELETE CASCADE,
  condition  TEXT NOT NULL,
  PRIMARY KEY (nct_id, condition)
);
