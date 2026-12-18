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
