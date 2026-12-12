import sqlite3
from pathlib import Path
import json 
import time 
import urllib.error 
import urllib.parse 
import urllib.request 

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
        except urllib.error.URLError:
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