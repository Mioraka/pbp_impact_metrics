import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import live_fallback as live


class LiveTests(unittest.TestCase):
    def test_coordinate_distance_and_provenance(self):
        action = dict(isFieldGoal=1, xLegacy=30, yLegacy=40, shotDistance=5.7,
                      actionType='2pt', shotResult='Made', subType='Jump Shot',
                      actionNumber=11, personId=7, teamId=3, period=2)
        with patch.object(live, 'game', return_value={'actions':[action]}):
            row, = live.events('0022600341')
            self.assertEqual((row['SOURCE'], row['SHOT_DISTANCE']), ('nba_cdn', 5))

    def test_corrected_event_is_never_duplicated(self):
        with patch.object(live, 'game', return_value={'actions':[]}):
            row, = live.events('0022600345')
            self.assertEqual(row['GAME_EVENT_ID'], 702)
            self.assertEqual(row['SOURCE'], 'nba_stats')
        action = dict(isFieldGoal=1, xLegacy=-5, yLegacy=0, actionType='2pt',
                      shotResult='Missed', subType='Layup', actionNumber=702,
                      personId=203507, teamId=1610612748, period=4)
        with patch.object(live, 'game', return_value={'actions':[action]}):
            self.assertEqual(len(live.events('0022600345')), 1)

    def test_unfinished_game_rejected(self):
        with patch.object(live, 'game', return_value={'gameStatus':2}):
            with self.assertRaises(ValueError):
                live.box(('0022600345', None, '2026-27'))
