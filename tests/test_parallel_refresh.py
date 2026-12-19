import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from refresh_tasks import execute, Publisher, git


class RefreshTests(unittest.TestCase):
    def test_publish_before_slow_source(self):
        published = threading.Event()
        results = []

        def slow():
            self.assertTrue(published.wait(5))

        def record(key, paths, result, error, seconds):
            results.append(key)
            if key == "fast":
                published.set()

        jobs = {
            "slow": (set(), slow, []),
            "fast": (set(), lambda: 1, []),
            "aggregate": ({"fast", "slow"}, lambda: 2, []),
        }
        self.assertEqual(execute(jobs, record), set())
        self.assertEqual(results, ["fast", "slow", "aggregate"])

    def test_failure_and_resume(self):
        jobs = {
            "master": (set(), lambda: sys.exit(1), []),
            "league_volume": ({"master"}, lambda: 1, []),
            "game_logs": (set(), lambda: 1, []),
        }
        seen = []
        callback = lambda name, *rest: seen.append(name)
        self.assertEqual(execute(jobs, callback), {"master", "league_volume"})
        jobs["master"] = (set(), lambda: 1, [])
        seen.clear()
        self.assertFalse(execute(jobs, callback, {"game_logs"}))
        self.assertEqual(seen, ["master", "league_volume"])

    def test_separate_remote_commits(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(
            os.environ, PUBLISH_DAILY="1"
        ):
            cwd = Path.cwd()
            try:
                os.chdir(root)
                git("init", "--bare", "-q", "remote")
                git("init", "-q", "-b", "main", "working")
                os.chdir("working")
                git("config", "user.name", "Tests")
                git("config", "user.email", "tests@example.invalid")
                for key in ("fast", "slow"):
                    Path(key).write_text("prior")
                git("add", ".")
                git("commit", "-qm", "initial")
                git("remote", "add", "origin", "../remote")
                git("push", "origin", "main")
                publisher = Publisher()
                Path("fast").write_text("validated")
                Path("slow").write_text("incomplete")
                publisher.save("fast", ["fast"])
                self.assertEqual(git("show", "origin/main:slow"), b"prior")
                self.assertEqual(git("show", "origin/main:fast"), b"validated")
                Path("slow").write_text("ready")
                Publisher().save("slow", ["slow"])
                self.assertEqual(git("show", "origin/main:slow"), b"ready")
                self.assertEqual(git("show", "origin/main:fast"), b"validated")
            finally:
                os.chdir(cwd)

    def test_team_invalidation(self):
        import pandas as pd
        from incremental_teams import fingerprints

        frame = pd.DataFrame(
            dict(
                season_type=["RS"] * 3,
                team_id=[1, 1, 2],
                player_id=[1, 2, 3],
                game_id=["a"] * 3,
                pts=[1, 2, 3],
            )
        )
        before = fingerprints(frame)
        self.assertEqual(before, fingerprints(frame.iloc[::-1]))
        frame.loc[0, "pts"] = 4
        after = fingerprints(frame)
        self.assertNotEqual(before["RS:1"], after["RS:1"])
        self.assertEqual(before["RS:2"], after["RS:2"])

    def test_reuse_complete_unchanged_metrics_only(self):
        import pandas as pd
        from incremental_teams import reuse_players

        keys = ["Season", "SeasonType", "Player_id", "Team_id"]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "players.parquet"
            rows = []
            for player, team in [(7, 1), (8, 1), (9, 2), (10, 1)]:
                for status in ("On", "Off", "On-Off"):
                    if player == 8 and status == "Off":
                        continue
                    rows.append(
                        dict(
                            Season="2026-27",
                            SeasonType="RS",
                            Player_id=player,
                            Team_id=team,
                            Metric="PTS",
                            CourtStatus=status,
                            Value=2.0,
                        )
                    )
            pd.DataFrame(rows).to_parquet(path)
            tracked = ("2026-27", "RS", 10, 1)
            previous = {tracked: {("PTS", "On"): 3.0}}
            count = reuse_players(
                path, {"RS:1"}, previous, {"PTS"}, ("On", "Off", "On-Off"), keys
            )
            self.assertEqual(count, 1)
            self.assertEqual(previous[tracked][("PTS", "On")], 3.0)
            self.assertEqual(set(previous), {tracked, ("2026-27", "RS", 7, 1)})

    def test_published_team_replay(self):
        import pandas as pd
        from incremental_teams import fingerprints, reuse_players

        source = Path("data/nba_player_game_logs.parquet")
        if not source.exists():
            self.skipTest("Requires published archive")
        archive = Path("data/award_career_metrics")
        path = sorted(archive.glob("20??-??/player_on_off.parquet"))[-1]
        season = path.parent.name
        games = pd.read_parquet(source, filters=[("season", "=", season)])
        stable = fingerprints(games)
        metrics = set(pd.read_csv("data/metric_definitions.csv").metrics)
        keys = ["Season", "SeasonType", "Player_id", "Team_id"]
        previous = {}
        reused = reuse_players(
            path, stable, previous, metrics, ("On", "Off", "On-Off"), keys
        )
        print(f"{season} complete reusable award stints: {reused}", flush=True)
        self.assertGreater(reused, 0)
        for key in previous:
            self.assertEqual(len(previous[key]), 3 * len(metrics))
