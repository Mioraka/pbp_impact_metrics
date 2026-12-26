"""Offline regression checks for shared calculations and retry boundaries."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import coverage_refresh
from daily_data import start_step
from models import fantasy, impact
from models.contracts import VOLUME_STATS


class Calculations(unittest.TestCase):
    def test_career_contract_matches_published_metrics(self):
        base = pd.read_csv('data/metric_definitions.csv').metrics
        sample = pd.read_parquet('data/award_career_metrics/2000-01/player_on_off.parquet',
                                 columns=['Metric'])
        self.assertEqual(impact.career_metrics(base), set(sample.Metric))
        self.assertEqual(len(impact.career_metrics(base)), 105)

    def test_cache_keeps_formulas_independent_of_values(self):
        definition = {'metrics': 'rate', 'api_stat_id': 'PtsPer100Poss'}
        for points in (92, 110):
            self.assertEqual(impact.calculate_metric(definition, {'OffPoss': 100, 'Points': points}, {}), points)

    def test_volume_denominators_and_unavailable_swing(self):
        raw = dict(zip(VOLUME_STATS, [100, 80, 60, 20, 50, 12], strict=True))
        volume = {name: {'On': value, 'Off': 0} for name, value in raw.items()}
        volume['FGA'].update(MinutesOn=48, MinutesOff=0)
        metrics = {name + suffix: {'On': .4, 'Off': 0}
                   for name in ['3PAr', *(z + ' Shot Frequency' for z in impact.ZONES)]
                   for suffix in ('', ' - Defense')}
        impact.attach_volume(metrics, volume)
        self.assertEqual(metrics['2PA per 100 Possessions']['On'], 36)
        self.assertEqual(metrics['3PA per 100 Possessions - Defense'],
                         {'On': 25, 'Off': None, 'On-Off': None})
        self.assertEqual(metrics['FTA per 100 Possessions - Defense']['On'], 15)
        self.assertEqual(metrics['Minutes']['On-Off'], 48)

    def test_fantasy_turnovers_and_zero_attempts(self):
        stats = pd.DataFrame(0., index=[1, 2], columns=fantasy.BOX)
        stats['tov'] = [1, 3]
        scores = fantasy.category_scores(stats, stats)
        self.assertGreater(scores.loc[1, 'tov'], scores.loc[2, 'tov'])
        self.assertTrue(scores[['fg_pct', 'ft_pct']].eq(0).all().all())


class Pipeline(unittest.TestCase):
    def test_retry_after_rim_failure(self):
        states = {'rim_events': {'status': 'failed'}, 'award_careers': {'status': 'success'}}
        self.assertFalse(start_step(states, 'canonical_master', '1-1'))
        self.assertEqual(states['canonical_master']['status'], 'skipped')
        self.assertTrue(start_step(states, 'rim_events', '1-1'))
        states['rim_events']['status'] = 'success'
        self.assertTrue(start_step(states, 'canonical_master', '1-1'))
        self.assertNotIn('reason', states['canonical_master'])
        states['canonical_master']['status'] = 'success'
        self.assertFalse(start_step(states, 'canonical_master', '1-1'))
        self.assertTrue(start_step(states, 'canonical_master', '1-2'))

    def test_log_failure_blocks_dependents_only(self):
        states = {'game_logs': {'status': 'failed'}, 'master': {'status': 'success'}}
        for name in ('shotdetail', 'fantasy_rankings', 'award_careers', 'rim_events', 'canonical_master'):
            self.assertFalse(start_step(states, name, '-'))
        self.assertTrue(start_step(states, 'league_volume', '-'))

    def test_missing_artifact_cannot_reuse_old_partition(self):
        with TemporaryDirectory() as tmp, patch.object(coverage_refresh, 'CAREERS', Path(tmp)):
            index = Path(tmp) / 'manifest.json'
            index.write_text(json.dumps([{'season': '2025-26'}, {'season': '2026-27'}]))
            (Path(tmp) / 'award-career-2025-26').mkdir()
            for raw in (False, True):
                with self.assertRaisesRegex(ValueError, 'career seasons'):
                    coverage_refresh.stage_archive(Path(tmp), raw)
