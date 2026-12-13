import argparse
import json
import sqlite3
import time
import urllib.parse
import urllib.request
from pathlib import Path

API_URL = "https://clinicaltrials.gov/api/v2/studies"
QUERY = {
    "filter.advanced": 'AREA[ConditionMeshTerm]"Arthritis, Rheumatoid" '
                       "AND AREA[Phase]PHASE2 AND NOT AREA[Phase]PHASE1 AND NOT AREA[Phase]PHASE3",
    "fields": "NCTId,BriefTitle,OverallStatus,Phase,Condition,ConditionMeshTerm,"
              "LeadSponsorName,LeadSponsorClass,CollaboratorName,StartDate,"
              "CompletionDate,EnrollmentCount,LastUpdatePostDate",
    "pageSize": 100,
}



DB_PATH = "trials.db"
SCHEMA = Path(__file__).with_name("schema.sql")


def connect(path=DB_PATH):
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA.read_text())
    return conn

def fetch_page(params, retries = 3):
    url = API_URL + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent":"trials-sync/0.1"})
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.load(resp)
        except OSError:  # URLError, HTTPError and read timeouts are all OSError subclasses
            if attempt == retries-1:
                raise
            time.sleep(2**attempt)


def fetch_all():
    params = dict(QUERY)
    while True:
        page = fetch_page(params)
        yield from page.get("studies", [])
        token = page.get("nextPageToken")
        if not token:
            return
        params["pageToken"] = token

UPSERT_TRIAL = """
INSERT INTO trials (nct_id, title, overall_status, phase, lead_sponsor, lead_sponsor_class,
                    start_date, completion_date, enrollment, last_update_post_date, raw_json)
VALUES (:nct_id, :title, :overall_status, :phase, :lead_sponsor, :lead_sponsor_class,
        :start_date, :completion_date, :enrollment, :last_update_post_date, :raw_json)
ON CONFLICT(nct_id) DO UPDATE SET
    title                 = excluded.title,
    overall_status        = excluded.overall_status,
    phase                 = excluded.phase,
    lead_sponsor          = excluded.lead_sponsor,
    lead_sponsor_class    = excluded.lead_sponsor_class,
    start_date            = excluded.start_date,
    completion_date       = excluded.completion_date,
    enrollment            = excluded.enrollment,
    last_update_post_date = excluded.last_update_post_date,
    raw_json              = excluded.raw_json
"""


def parse(study):
    p = study["protocolSection"]
    ident = p.get("identificationModule", {})
    status = p.get("statusModule", {})
    sponsor = p.get("sponsorCollaboratorsModule", {}).get("leadSponsor", {})
    design = p.get("designModule", {})
    row = {
        "nct_id": ident["nctId"],
        "title": ident.get("briefTitle"),
        "overall_status": status.get("overallStatus"),
        "phase": ",".join(design.get("phases", [])) or None,
        "lead_sponsor": sponsor.get("name"),
        "lead_sponsor_class": sponsor.get("class"),
        "start_date": status.get("startDateStruct", {}).get("date"),
        "completion_date": status.get("completionDateStruct", {}).get("date"),
        "enrollment": design.get("enrollmentInfo", {}).get("count"),
        "last_update_post_date": status.get("lastUpdatePostDateStruct", {}).get("date"),
        "raw_json": json.dumps(study, sort_keys=True),
    }
    conditions = p.get("conditionsModule", {}).get("conditions", [])
    return row, conditions


def sync(conn, studies):
    counts = {"inserted": 0, "updated": 0, "unchanged": 0}
    with conn:  # one transaction: commits at the end, rolls back on any error
        for study in studies:
            row, conditions = parse(study)
            old = conn.execute(
                "SELECT raw_json FROM trials WHERE nct_id = ?", (row["nct_id"],)
            ).fetchone()
            if old and old[0] == row["raw_json"]:
                counts["unchanged"] += 1
                continue
            conn.execute(UPSERT_TRIAL, row)
            conn.execute("DELETE FROM trial_conditions WHERE nct_id = ?", (row["nct_id"],))
            conn.executemany(
                "INSERT OR IGNORE INTO trial_conditions (nct_id, condition) VALUES (?, ?)",
                [(row["nct_id"], c) for c in conditions],
            )
            counts["updated" if old else "inserted"] += 1
    return counts


def query(conn, condition=None, phase=None, status=None, sponsor=None):
    sql = "SELECT nct_id, overall_status, lead_sponsor, title FROM trials t WHERE 1=1"
    args = []
    if condition:
        sql += """ AND EXISTS (SELECT 1 FROM trial_conditions c
                               WHERE c.nct_id = t.nct_id AND c.condition LIKE ?)"""
        args.append(f"%{condition}%")
    if phase:
        sql += " AND t.phase = ?"
        args.append(phase.upper())
    if status:
        sql += " AND t.overall_status = ?"
        args.append(status.upper().replace(" ", "_"))  # "not yet recruiting" -> NOT_YET_RECRUITING
    if sponsor:
        sql += " AND t.lead_sponsor LIKE ?"
        args.append(f"%{sponsor}%")
    sql += " ORDER BY t.last_update_post_date DESC"
    return conn.execute(sql, args).fetchall()


def main():
    ap = argparse.ArgumentParser(description="Phase 2 rheumatoid arthritis trials from ClinicalTrials.gov")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("sync", help="fetch from the API and upsert into trials.db")
    q = sub.add_parser("query", help="search stored trials")
    for f in ("condition", "phase", "status", "sponsor"):
        q.add_argument(f"--{f}")
    a = ap.parse_args()

    conn = connect()
    if a.cmd == "sync":
        print(sync(conn, list(fetch_all())))
    else:
        rows = query(conn, a.condition, a.phase, a.status, a.sponsor)
        for nct, status, sponsor, title in rows:
            print(f"{nct} | {status} | {sponsor} | {(title or '')[:70]}")
        print(f"{len(rows)} trials")


if __name__ == "__main__":
    main()