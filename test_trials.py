import copy
import json
import unittest
from pathlib import Path

import trials

SAMPLE = json.loads((Path(__file__).parent / "samples" / "study.json").read_text())["studies"]


class SyncTest(unittest.TestCase):
    def setUp(self):
        self.conn = trials.connect(":memory:")  # fresh throwaway DB per test

    def counts(self):
        return [self.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                for t in ("trials", "trial_conditions")]

    def test_resync_creates_no_duplicates(self):
        first = trials.sync(self.conn, SAMPLE)
        before = self.counts()
        second = trials.sync(self.conn, SAMPLE)

        self.assertEqual(first["inserted"], len(SAMPLE))
        self.assertEqual(second, {"inserted": 0, "updated": 0, "unchanged": len(SAMPLE)})
        self.assertEqual(self.counts(), before)

    def test_changed_trial_is_updated_in_place(self):
        trials.sync(self.conn, SAMPLE)
        changed = copy.deepcopy(SAMPLE)
        changed[0]["protocolSection"]["statusModule"]["overallStatus"] = "TEST_STATUS"
        nct = changed[0]["protocolSection"]["identificationModule"]["nctId"]

        result = trials.sync(self.conn, changed)

        self.assertEqual(result["updated"], 1)
        self.assertEqual(self.counts()[0], len(SAMPLE))  # still no new rows
        status = self.conn.execute(
            "SELECT overall_status FROM trials WHERE nct_id = ?", (nct,)).fetchone()[0]
        self.assertEqual(status, "TEST_STATUS")

    def test_condition_filter_returns_each_trial_once(self):
        two_conditions = copy.deepcopy(SAMPLE)
        two_conditions[0]["protocolSection"]["conditionsModule"]["conditions"] = [
            "Rheumatoid Arthritis", "Psoriatic Arthritis"]  # both match "arthritis"
        trials.sync(self.conn, two_conditions)

        ids = [row[0] for row in trials.query(self.conn, condition="arthritis")]

        self.assertEqual(len(ids), len(set(ids)))  # a JOIN would list the first trial twice
        self.assertEqual(len(ids), len(SAMPLE))

    def test_user_input_cannot_change_the_query(self):
        trials.sync(self.conn, SAMPLE)
        self.assertEqual(trials.query(self.conn, sponsor="x' OR '1'='1"), [])


if __name__ == "__main__":
    unittest.main()