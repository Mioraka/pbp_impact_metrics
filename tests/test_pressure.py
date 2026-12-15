import hashlib
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from nba_hub.pressure_cohorts import cohort_data, eligible


class Cohorts(TestCase):
    def test_order_and_ties(self):
        rows = pd.DataFrame(
            {
                "player_id": [1] * 4,
                "regular_ppg": [9, 10, 10, 18],
                "season": [2001, 2003, 2002, 2004],
                "regular_gp": [10, 50, 60, 20],
            }
        )
        self.assertEqual(
            list(eligible(rows, 2, 40).reason),
            ["low_ppg", "low_ppg", "retained", "short"],
        )

    def test_award_years(self):
        for name, count in [
            ("mvp_season", 30),
            ("all_star_season", 758),
            ("all_defensive_season", 304),
            ("all_nba_season", 450),
        ]:
            with self.subTest(name=name):
                _, audit = cohort_data(name, range(1996, 2026), 0, 0)
                self.assertEqual(sum(audit.reason == "retained"), count)

    def test_first_team_cutoff(self):
        people, audit = cohort_data("ever_all_nba_first", range(1996, 2026), None, None)
        ids = set(people.player_id)
        self.assertTrue({165, 893} <= ids)
        self.assertTrue({121, 764, 937, 358}.isdisjoint(ids))
        self.assertTrue(set(audit.player_id) <= ids)

    def test_snapshot(self):
        p, a = cohort_data("ever_all_nba_first", range(1996, 2026), 2, 40)
        self.assertEqual((len(p), p.player_id.nunique(), len(a)), (117, 55, 663))
        self.assertEqual(len(a[a.reason == "low_ppg"]), 110)
        self.assertEqual(p.loc[p.player == "Michael Jordan", "player_id"].item(), 893)


@skipUnless(find_spec("duckdb"), "requires requirements-possessions.txt")
class Pressure(TestCase):
    def test_possession_grain_and_margins(self):
        from nba_hub.pressure import pressure_scoring

        def row(i, margin, stats, reverse=False, period=4, clock=2400):
            return {
                "game_id": "0022300001",
                "period": period,
                "season": "2023-24",
                "season_type": "Regular Season",
                "start_cs": clock,
                "start_margin": margin,
                "counted": True,
                "possession_number": i,
                "offense_team": 2 if reverse else 1,
                "defense_team": 1 if reverse else 2,
                "offense_players": [6, 7, 8, 9, 10] if reverse else [1, 2, 3, 4, 5],
                "defense_players": [1, 2, 3, 4, 5] if reverse else [6, 7, 8, 9, 10],
                "recovery_method": None,
                "events": [
                    {
                        "stat": s,
                        "player_id": p,
                        "team_id": 1 if p < 6 else 2,
                        "value": v,
                    }
                    for s, p, v in stats
                ],
            }

        rows = [
            row(1, 0, [("FGA", 1, 1)], period=1),
            row(2, -3, [("FGA", 1, 1), ("FGM", 1, 1), ("PTS", 1, 2)]),
            row(3, 1, [("FGA", 6, 1), ("BLK", 1, 1), ("DREB", 1, 1)], True),
            row(4, -1, [("AST", 1, 1), ("FGA", 2, 1), ("FGM", 2, 1), ("PTS", 2, 2)]),
            row(5, -1, [], clock=2401),
            row(6, 1, [], period=5, clock=30000),
        ]
        rows[4]["recovery_method"] = "same_game_lineup"
        rows.append(dict(rows[1], counted=False, possession_number=7))
        rows.append(
            dict(
                rows[1],
                possession_number=8,
                recovery_method="team_reconstructed",
                offense_players=None,
                defense_players=None,
            )
        )
        p = pd.DataFrame({"player_id": [1], "player": ["A"]})
        a = pd.DataFrame({"player_id": [1], "season": [2023], "reason": ["retained"]})
        with (
            TemporaryDirectory() as tmp,
            patch("nba_hub.pressure.cohort_data", return_value=(p, a)),
        ):
            pq.write_table(pa.Table.from_pylist(rows), Path(tmp) / "2023.parquet")
            x, _, c = pressure_scoring(
                seasons=(2023, 2023),
                phase="rs",
                folder=tmp,
                min_possessions=[2, 1],
                results="inferred",
            )
            r = x.iloc[0]
            self.assertEqual(
                (r.possessions, r.games, r.points, r.fga, r.team_wins), (2, 1, 2, 1, 1)
            )
            self.assertEqual(
                (r.baseline_possessions, r.pp75, r.team_win_pct), (5, 75, 100)
            )
            self.assertEqual(
                (r.defense_possessions, r.blk_pct, r.dreb_pct, r.ast_pct),
                (1, 100, 100, 100),
            )
            self.assertEqual(c.team_only.item(), 1)
            from nba_hub.pressure import main
            import io
            from contextlib import redirect_stderr

            out = Path(tmp) / "original"
            main(
                [
                    "--years",
                    "2023",
                    "2023",
                    "--phase",
                    "rs",
                    "--results",
                    "inferred",
                    "--charts",
                    "none",
                    "--folder",
                    tmp,
                    "--out",
                    str(out),
                ]
            )
            replay = ["--replay", str(out / "settings.json"), "--out"]
            main(replay + [str(Path(tmp) / "copy")])
            self.assertEqual(
                (out / "scores.csv").read_bytes(),
                (Path(tmp) / "copy/scores.csv").read_bytes(),
            )
            with (
                patch("nba_hub.pressure.digest", return_value="changed"),
                redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit),
            ):
                main(replay + [str(Path(tmp) / "changed")])
            with patch("nba_hub.pressure.ROOT", Path(tmp)):
                (Path(tmp) / "data").mkdir()
                logs = pd.DataFrame(
                    {
                        "game_id": ["0022300001"] * 3,
                        "team_id": [1, 1, 2],
                        "wl": ["L", "L", "W"],
                    }
                )
                path = Path(tmp) / "data/nba_player_game_logs.parquet"
                logs.to_parquet(path)
                y, _, _ = pressure_scoring(
                    seasons=(2023, 2023),
                    phase="rs",
                    folder=tmp,
                    by_season=True,
                    min_possessions=1,
                    metric="ts_pct",
                )
                self.assertEqual(
                    (y.iloc[0].season, y.iloc[0].team_win_pct, y.iloc[0]["rank"]),
                    (2023, 0, 1),
                )
                logs.loc[0, "wl"] = "W"
                logs.to_parquet(path)
                y, _, _ = pressure_scoring(
                    seasons=(2023, 2023),
                    phase="rs",
                    folder=tmp,
                    min_possessions=1,
                    min_games=2,
                )
                self.assertEqual(y.iloc[0].unknown_results, 1)
                self.assertFalse(y.qualified.any())
            self.assertTrue(pd.isna(x.iloc[1].pp75))
            with self.assertRaises(ValueError):
                pressure_scoring(margins=[(-3, 0), (0, 3)])

    @skipUnless(
        all(
            Path(f"data/hub/possessions/{y}.parquet").exists()
            for y in range(1996, 2026)
        ),
        "requires all 30 partitions",
    )
    def test_original_first_team_result(self):
        from nba_hub.pressure import pressure_scoring

        x, _, _ = pressure_scoring(
            seasons=(1996, 2025),
            results="inferred",
            exclude_lowest_ppg=2,
            min_regular_gp=40,
        )
        self.assertEqual(len(x), 234)
        counts = x.rename(
            columns={
                "baseline_points": "career_points",
                "baseline_possessions": "career_possessions",
            }
        )
        keys = ["player", "band"]
        fields = keys + [
            "points",
            "fga",
            "fta",
            "possessions",
            "games",
            "team_wins",
            "games_with_result",
            "career_points",
            "career_possessions",
        ]
        data = counts.sort_values(keys)[fields].to_csv(index=False, lineterminator="\n")
        self.assertEqual(
            hashlib.sha256(data.encode()).hexdigest(),
            "98de12d58d476d1b510f4113ee4161860f4c4e24249115cb67fe14d1c52c7868",
        )
        jordan = x[(x.player_id == 893) & (x.band == 1)].iloc[0]
        self.assertEqual((jordan.pp75, jordan.possessions, jordan.games), (82.5, 10, 9))

    @skipUnless(Path("data/hub/possessions/2023.parquet").exists(), "requires 2023")
    def test_recorded_lebron(self):
        from nba_hub.pressure import pressure_scoring

        frame, _, _ = pressure_scoring(
            seasons=(2023, 2023),
            phase="rs",
            seconds=120,
            players=[2544],
            exclude_lowest_ppg=0,
            min_regular_gp=0,
        )
        r = frame.iloc[0]
        self.assertEqual(
            (r.games, r.possessions, r.points, r.pp75, r.games_with_result),
            (9, 16, 8, 37.5, 9),
        )

    @skipUnless(Path("data/hub/possessions/2023.parquet").exists(), "requires 2023")
    def test_published_replay(self):
        from nba_hub.pressure import main

        with TemporaryDirectory() as tmp:
            first = Path(tmp) / "first"
            main(
                "--years 2023 2023 --phase rs --periods late --seconds 120 --band -3 -1 1 --players 2544 --cohort all --drop 0 --gp 0 --charts none --out".split()
                + [str(first)]
            )
            main(
                [
                    "--replay",
                    str(first / "settings.json"),
                    "--out",
                    str(Path(tmp) / "second"),
                ]
            )
            self.assertEqual(pd.read_csv(first / "leaders.csv").pp75.item(), 37.5)


class CurrentEligibility(TestCase):
    def test_award_override(self):
        from nba_hub.pressure_prime import SNAPSHOT, select

        a = select(pd.read_csv(SNAPSHOT))
        self.assertEqual(a.award_override.sum(), 34)
        self.assertEqual(a.reason.eq("retained").sum(), 370)
        self.assertTrue(
            a.loc[a.qualifying_awards.ne(""), "reason"].eq("retained").all()
        )
        rows = a.set_index(["player_id", "season"])
        for key, award in [
            ((202695, 2013), "finals_mvp"),
            ((959, 2004), "mvp"),
            ((467, 2002), "second_team"),
            ((708, 2007), "first_team"),
        ]:
            self.assertIn(award, rows.at[key, "qualifying_awards"])
            self.assertTrue(rows.at[key, "award_override"])
        self.assertFalse(rows.at[(959, 2008), "award_override"])
        self.assertFalse(a.loc[a.season.eq(2026), "award_override"].any())

    def test_prime_snapshot(self):
        from nba_hub.pressure_prime import SNAPSHOT, select

        a = select(pd.read_csv(SNAPSHOT))
        kept = a[a.reason == "retained"]
        self.assertEqual(
            set(kept[kept.season == 2026].player_id),
            {
                201939,
                203076,
                203507,
                203999,
                1626164,
                1628369,
                1628378,
                1628983,
                1629029,
                1630595,
                1641705,
            },
        )
        self.assertIn(1999, kept[kept.player_id == 977].season.tolist())
        self.assertEqual(
            [
                int((kept.player_id == i).sum())
                for i in [893, 203954, 2544, 201142, 977, 201939, 201935]
            ],
            [2, 8, 21, 17, 14, 14, 12],
        )
        self.assertEqual(
            a[(a.player_id == 203954) & (a.season == 2024)].reason.item(),
            "low_availability_and_performance",
        )

    def test_provisional_season(self):
        rows = pd.DataFrame(
            {
                "player_id": [1] * 4,
                "season": [2023, 2024, 2025, 2026],
                "regular_gp": [60, 65, 70, 1],
                "regular_ppg": [15, 18, 20, 9],
            }
        )
        self.assertEqual(
            eligible(rows, 2, None).reason.tolist(),
            ["low_ppg", "low_ppg", "retained", "retained"],
        )
        self.assertEqual(eligible(rows, 2, 40).reason.iloc[-1], "short")

    def test_scoring_choice(self):
        rows = pd.DataFrame(
            {
                "player_id": [1, 1, 1],
                "season": [2024, 2025, 2026],
                "regular_gp": [60, 65, 20],
                "regular_ppg": [15, 18, 20],
                "regular_pp75": [30, 25, 28],
            }
        )
        self.assertEqual(
            eligible(rows, 1, 40).reason.tolist(), ["low_ppg", "retained", "short"]
        )
        self.assertEqual(
            eligible(rows, 1, 40, "pp75").reason.tolist(),
            ["retained", "low_pp75", "short"],
        )

    def test_current_first_team(self):
        logs = pd.DataFrame(
            {
                "season": ["2026-27"] * 2,
                "game_id": ["a", "b"],
                "player_id": [201939, 201939],
                "pts": [10, 30],
            }
        )
        with patch("pandas.read_parquet", return_value=logs):
            _, rows = cohort_data("ever_all_nba_first", [2026], 2, None, [201939])
            self.assertEqual(rows.regular_ppg.item(), 20)
            self.assertEqual(rows.regular_gp.item(), 2)
        with self.assertRaises(ValueError):
            cohort_data("first_season", [2026], 0, 0)


def project_hashes(db):
    """Hash normalized rows in key order, including uncounted segments and events."""
    rows = db.sql("""
        WITH normalized AS (
            SELECT season,season_type,game_id,period,possession_number,
                   offense_team,defense_team,start_cs,end_cs,start_margin,counted,
                   offense_players,defense_players,events,recovery_method
            FROM p
        ), games AS (
            SELECT season,game_id,
                   sha256(string_agg(sha256(to_json(n)), '' ORDER BY period,possession_number)) AS h
            FROM normalized n GROUP BY season,game_id
        )
        SELECT season,sha256(string_agg(h, '' ORDER BY game_id))
        FROM games GROUP BY season ORDER BY season
    """).fetchall()
    return dict(rows)


class ProjectParity(TestCase):
    @skipUnless(Path("data/hub/possessions/1996.parquet").exists(), "needs v1")
    def test_all_project_rows(self):
        import duckdb
        import json

        folder = Path("data/hub/possessions")
        expected = json.loads(
            Path("scripts/possessions/project_hashes.json").read_text()
        )
        with duckdb.connect(config={"threads": 3, "memory_limit": "3GB"}) as db:
            db.from_parquet(
                [str(folder / f"{y}.parquet") for y in range(1996, 2026)]
            ).create_view("p")
            self.assertEqual(project_hashes(db), expected)
            actual = db.sql("""
                SELECT if(period=4,'Q4','OT') stage,recovery_method,
                       count(distinct (game_id,period)),count(*),sum(counted)
                FROM p WHERE recovery_method IS NOT NULL AND period>=4
                GROUP BY ALL ORDER BY 1,2
            """).fetchall()
            self.assertEqual(
                actual,
                [
                    ("OT", "estimated_count", 22, 428, 428),
                    ("OT", "same_game_lineup", 22, 398, 394),
                    ("OT", "team_reconstructed", 307, 5734, 5692),
                    ("Q4", "estimated_count", 415, 19524, 19524),
                    ("Q4", "team_reconstructed", 25, 1154, 1152),
                ],
            )
