import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from scripts import pull_playtypes as p


def payload(key):
    y, phase, play = key
    row = dict.fromkeys(p.FIELDS, 0)
    row.update(SEASON_ID=("2" if phase == p.RS else "4") + str(y),
               PLAYER_ID=42, TEAM_ID=1, PLAYER_NAME="Dončić", POSS=12, PTS=13,
               TYPE_GROUPING="Offensive", PLAY_TYPE=play.replace("Rollman", "RollMan"))
    return {"parameters": p.parameters(key), "resultSets": [
        {"name": "SynergyPlayType", "headers": p.FIELDS, "rowSet": [list(row.values())]}]}


def fixture(key):
    return p.parse(key, payload(key))


class PlayTypes(unittest.TestCase):
    def setUp(self):
        first_year = patch.object(p, "FIRST_YEAR", 2015)
        first_year.start()
        self.addCleanup(first_year.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "archive.csv.gz"

    def test_duplicates_and_wrong_season(self):
        key = (2025, p.PO, "Isolation")
        data = payload(key)
        data["resultSets"][0]["rowSet"] *= 2
        with self.assertRaises(ValueError):
            p.parse(key, data)
        with self.assertRaises(ValueError):
            p.parse((2024, p.PO, "Isolation"), payload(key))

    @patch.object(p, "fetch", side_effect=fixture)
    def test_incremental_and_round_trip(self, fetch):
        p.refresh(self.path, date(2016, 12, 1))
        self.assertEqual(fetch.call_count, 33)
        before = self.path.read_bytes()
        fetch.reset_mock()
        p.refresh(self.path, date(2016, 12, 2))
        self.assertEqual(fetch.call_count, 11)
        self.assertEqual(before, self.path.read_bytes())
        p.refresh(self.path, date(2017, 5, 1))
        groups = p.read_archive(self.path)
        self.assertEqual(len(groups), 44)
        self.assertEqual(groups[2016, p.PO, "PRRollman"][0]["player_name"], "Dončić")

    def test_empty_and_failure_preserve_snapshot(self):
        today = date(2015, 12, 1)
        with patch.object(p, "fetch", side_effect=fixture):
            p.refresh(self.path, today)
        before = self.path.read_bytes()
        for error in (None, RuntimeError("timeout")):
            with patch.object(p, "fetch", return_value=[], side_effect=error):
                with self.assertRaises((ValueError, RuntimeError)):
                    p.refresh(self.path, today)
            self.assertEqual(self.path.read_bytes(), before)

    @patch.object(p.time, "sleep")
    def test_retry(self, sleep):
        key = (2025, p.RS, "Isolation")
        with patch.object(p, "download", side_effect=[TimeoutError(), payload(key)]):
            self.assertEqual(p.fetch(key), fixture(key))

    @patch.object(p.time, "sleep")
    def test_serial_recovery(self, sleep):
        key = (2015, p.RS, "Cut")
        calls = []
        def transient(k):
            calls.append(k)
            if k == key and calls.count(k) == 1:
                raise RuntimeError("transport") from TimeoutError()
            return fixture(k)
        with patch.object(p, "fetch", side_effect=transient):
            p.refresh(self.path, date(2015, 12, 1))
        self.assertEqual(len(calls), len(p.PLAYS) + 1)
        self.assertEqual(calls[-1], key)
        self.assertEqual(len(p.read_archive(self.path)), len(p.PLAYS))

    def test_playoffs_before_first_game(self):
        def early(key):
            return [] if key[1] == p.PO else fixture(key)

        with patch.object(p, "fetch", side_effect=early):
            p.refresh(self.path, date(2016, 4, 1))
            self.assertEqual(len(p.read_archive(self.path)), 11)
            with self.assertRaises(ValueError):
                p.refresh(self.path, date(2016, 6, 1))

    def test_six_categories(self):
        expected = {
            "单打/背打": {"Isolation", "Postup"},
            "持球挡拆": {"PRBallHandler"},
            "无球投射": {"Spotup", "Handoff", "OffScreen"},
            "无球终结": {"Cut", "PRRollMan"},
            "转换进攻": {"Transition"},
            "补篮及其他": {"OffRebound", "Misc"},
        }
        actual = {}
        for play in p.PLAYS:
            row, = fixture((2025, p.RS, play))
            actual.setdefault(row["playtype_category"], set()).add(row["play_type"])
        self.assertEqual(actual, expected)

    def test_legacy_archive(self):
        import csv
        import gzip

        key = (2015, p.RS, "PRRollman")
        with gzip.open(self.path, "wt", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, p.SOURCE_COLUMNS, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(fixture(key))
        rows = p.read_archive(self.path, migrate=True)[key]
        self.assertEqual(rows[0]["playtype_category"], "无球终结")
        rows[0]["playtype_category"] = "无球投射"
        with self.assertRaises(ValueError):
            p.validate(key, rows)
