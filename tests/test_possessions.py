"""Offline possession pipeline tests."""

import json
import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

import pyarrow.parquet as pq


def game():
    actions = []
    score = [0, 0]
    for q in range(1, 5):

        def add(kind, sub, minute, q=q, **kw):
            n = len(actions) + 1
            actions.append(
                dict(
                    period=q,
                    actionNumber=n,
                    orderNumber=n * 10000,
                    clock=f"PT{minute:02}M00.00S",
                    actionType=kind,
                    subType=sub,
                    scoreHome=str(score[0]),
                    scoreAway=str(score[1]),
                    **kw,
                )
            )

        add("period", "start", 12, personId=0, teamId=0, possession=1610612747)
        for i in range(10):
            side = i % 2
            value = 3 if i == 0 else 2
            score[side] += value
            add(
                f"{value}pt",
                "Jump Shot",
                11 - i,
                personId=1000 + i,
                teamId=1610612747 + side,
                possession=1610612747 + side,
                shotResult="Made",
                description="Jump Shot",
                xLegacy=0,
                yLegacy=40,
            )
        add("period", "end", 0, personId=0, teamId=0, possession=1610612747)
    add("game", "end", 0, personId=0, teamId=0, possession=1610612747)
    return {"game": {"gameId": "0022600001", "actions": actions}}


class TestSnapshot(TestCase):
    def test_reference(self):
        ref = json.loads(Path("scripts/possessions/reviewed.json").read_text())
        self.assertEqual(list(map(int, ref)), list(range(1996, 2026)))
        for key, total in [
            ("games", 37983),
            ("rows", 7145126),
            ("counted", 7119226),
            ("estimated", 19952),
        ]:
            self.assertEqual(
                sum(r[key] for year in ref.values() for r in year.values()), total
            )


@skipUnless(
    find_spec("duckdb") and find_spec("pbpstats"),
    "requires requirements-possessions.txt",
)
class TestStore(TestCase):
    def test_update(self):
        import pandas as pd

        from nba_hub.possession_store import coverage, digest, sync

        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            path = folder / "2026.parquet"
            source = folder / "game.json"
            data = game()
            # Live CDN omits period actor IDs and can post a corrected
            # scoring play after its period end in orderNumber order.
            opening, basket = data["game"]["actions"][:2]
            del opening["personId"]
            opening["teamId"] = None
            basket["orderNumber"] = 9900000
            source.write_text(json.dumps(data))
            cmd = [
                sys.executable,
                "-m",
                "nba_hub.possession_store",
                "update",
                "--folder",
                tmp,
                source,
            ]
            subprocess.run(cmd, check=True)
            first = coverage(path)
            self.assertEqual(first["Regular Season"]["games"], 1)
            self.assertEqual(first["Regular Season"]["counted"], 44)
            rows = pq.read_table(path).to_pylist()
            self.assertEqual(
                sum(
                    e["value"] for r in rows for e in r["events"] if e["stat"] == "PTS"
                ),
                84,
            )
            with (
                patch(
                    "nba_hub.cdn.calendar",
                    return_value=pd.DataFrame(
                        [{"status": 3, "date": "2026-11-02", "game_id": "0022600001"}]
                    ),
                ),
                patch("nba_hub.cdn.get", return_value=data) as get,
            ):
                sync(folder, 2026, 0)
                get.assert_not_called()
                sync(folder, 2026, 1)
                get.assert_called_once()
            self.assertEqual(coverage(path), first)
            before = digest(path)
            for bad in [data["game"]["actions"][:-1], data["game"]["actions"]]:
                bad[-1]["scoreAway"] = "101"
                source.write_text(
                    json.dumps({"game": {"gameId": "0022600001", "actions": bad}})
                )
                self.assertNotEqual(
                    subprocess.run(cmd, capture_output=True, check=False).returncode, 0
                )
                self.assertEqual(digest(path), before)

    def test_bad_manifest(self):
        from nba_hub.possession_store import fetch

        with TemporaryDirectory() as tmp:

            def fake(cmd, **kwargs):
                (Path(cmd[cmd.index("--dir") + 1]) / "manifest.json").write_text("{}")

            with (
                patch("subprocess.run", side_effect=fake),
                self.assertRaisesRegex(ValueError, "Untrusted"),
            ):
                fetch(Path(tmp), "possessions-test", [2023], "bad")
            self.assertFalse(list(Path(tmp).iterdir()))


class TestIndividual(TestCase):
    def test_single_actor(self):
        from nba_hub.individual_possessions import actor

        def event(stat, player):
            return dict(stat=stat, player_id=player, team_id=1, clock_cs=400)

        row = dict(offense_team=1, end_cs=400, events=[event("FGA", 2), event("OREB", 3)])
        self.assertEqual(actor(row), (None, "unassigned"))
        row["events"] += [event("FTA", 4), event("FTA", 4)]
        self.assertEqual(actor(row), (4, "foul"))
        row["events"].append(event("TOV", 5))
        self.assertEqual(actor(row), (5, "TOV"))
