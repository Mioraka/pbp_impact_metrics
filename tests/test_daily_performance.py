import json
import os
from pathlib import Path
import sys
import tempfile
from threading import Barrier
import unittest
from unittest.mock import patch

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import daily_data as daily
import pull_player_game_logs as games
from backfill_award_careers import KEYS, STATUS_FIELDS, VOLUME_STATS, reusable_players
from coverage_refresh import team_inputs


class DailyPerformance(unittest.TestCase):
    def test_short_retry_only_with_fallback(self):
        for enabled, attempts in [('1', 2), ('0', 4)]:
            with patch.dict(os.environ, NBA_LIVE_FALLBACK=enabled, NBA_FAST_FALLBACK='1', NBA_CACHE=''), \
                    patch.object(games, 'urlopen', side_effect=TimeoutError) as first, \
                    patch('requests.get', side_effect=TimeoutError) as alternate, patch.object(games, 'sleep'):
                with self.assertRaises(RuntimeError):
                    games.request_logs('leaguegamelog', dict(Season='2026-27', SeasonType='Regular Season'))
                self.assertEqual(first.call_count + alternate.call_count, attempts)
                self.assertEqual(first.call_args.kwargs['timeout'], 10 if enabled == '1' else 35)
                self.assertEqual(alternate.call_args.kwargs['timeout'], 15 if enabled == '1' else 60)

    def test_off_court_changes_and_incomplete_values(self):
        key = ('2026-27', 'Regular Season', 9, 1)
        logs = pd.DataFrame(dict(season_type=[key[1]], team_id=[1], game_id=[1], player_id=[9]))
        inputs = team_inputs(logs)
        raw = [dict(zip(KEYS, key), Stat=stat, On=1., Off=2.) for stat in VOLUME_STATS]
        metrics = [dict(zip(KEYS, key), Metric='x', CourtStatus=status, Value=1.) for status in STATUS_FIELDS]
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'manifest.json').write_text(json.dumps(dict(team_inputs=inputs)))
            pd.DataFrame(raw).to_parquet(root / 'raw_volume.parquet')
            pd.DataFrame(metrics).to_parquet(root / 'player_on_off.parquet')
            def reuse(snapshot):
                return reusable_players(root, snapshot, raw, {'x'}, [key])
            self.assertIn(key, reuse(inputs))
            dnp = pd.concat([logs, logs.assign(game_id=2, player_id=10)])
            self.assertFalse(reuse(team_inputs(dnp)))
            with patch.dict(raw[0], Off=3.):
                self.assertFalse(reuse(inputs))
            pd.DataFrame(metrics[:-1]).to_parquet(root / 'player_on_off.parquet')
            self.assertFalse(reuse(inputs))

    def test_concurrent_sources_and_summary(self):
        barrier = Barrier(2, timeout=5)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            with patch.dict(os.environ, STAGED_INPUT='', GITHUB_STEP_SUMMARY=str(path/'summary')), \
                    patch.object(daily, 'REPORT', path/'report'), patch.object(daily, 'git'), \
                    patch.object(daily, 'snapshot', return_value={}), patch.object(daily, 'shots', return_value=[]), \
                    patch.object(daily, 'refresh', side_effect=lambda *_: barrier.wait()), \
                    patch.object(daily, 'refresh_league'), patch.object(daily, 'current'), \
                    patch.object(daily.canonical, 'build'), patch.object(daily.fantasy_rankings, 'refresh'), \
                    patch.object(daily.pd, 'read_parquet', return_value=pd.DataFrame(columns=['team_off_rating','game_id'])), \
                    patch.object(daily.subprocess, 'run', side_effect=lambda cmd, **kw: barrier.wait() if '--incremental' in cmd else None):
                daily.daily(path)
            summary = (path/'summary').read_text()
            for step in daily.DEPENDENCIES:
                self.assertIn(f'| {step} | success |', summary)
