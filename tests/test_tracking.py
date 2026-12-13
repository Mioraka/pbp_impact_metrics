import tempfile
import unittest
from datetime import date
from pathlib import Path
from scripts import pull_tracking as t


def response(key):
    return {"parameters": t.params(key), "resultSets": [{
        "headers": ["PLAYER_ID", t.MEASURES[key[2]].upper()], "rowSet": [[1, 12]]}]}


class Tracking(unittest.TestCase):
    def test_resume(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            calls = []
            def fetch(key):
                calls.append(key)
                if key[2] == "Passing" and key[1] == t.PO:
                    raise TimeoutError
                return response(key)
            args = (date(2014, 12, 1), root)
            with self.assertRaises(RuntimeError):
                t.refresh(*args, fetch, lambda _: None)
            self.assertEqual(len(calls), 15)
            self.assertEqual(len(list(root.glob("*/*.gz"))), 11)
            calls.clear()
            t.refresh(*args, lambda k: calls.append(k) or response(k), lambda _: None)
            self.assertEqual(len(calls), 5)
            self.assertFalse((root / "pending.json").exists())

    def test_coverage(self):
        self.assertEqual(len(list(t.targets(date(2026, 12, 13)))), 108)

    def test_bad_data(self):
        key = ("2013-14", t.RS, "Drives")
        for rows in ([], [[1, 2], [1, 3]], [[2, -1]]):
            data = response(key)
            data["resultSets"][0]["rowSet"] = rows
            with self.assertRaises(ValueError):
                t.parse(key, data)

    def test_outage_keeps_retry_queue(self):
        with tempfile.TemporaryDirectory() as d:
            def offline(key):
                raise TimeoutError
            with self.assertRaises(RuntimeError):
                t.refresh(date(2015, 12, 1), Path(d), offline, lambda _: None)
            self.assertTrue((Path(d) / "pending.json").exists())
