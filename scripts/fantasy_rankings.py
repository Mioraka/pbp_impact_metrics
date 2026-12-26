"""Build current-season nine-category fantasy rankings from NBA game logs."""
import argparse
from pathlib import Path

import pandas as pd

if __package__:
    from .models.fantasy import BOX, rank_players
else:
    from models.fantasy import BOX, rank_players

OUTPUT = Path('data/fantasy_zscore_current.csv')
LOGS = Path('data/nba_player_game_logs.parquet')


def refresh(logs, season, output):
    games = pd.read_parquet(logs, columns=['game_id', 'game_date', 'team_id', 'player_id',
                                           'player_name', *BOX],
                            filters=[('season', '==', season), ('season_type', '==', 'Regular Season')])
    rankings = rank_players(games, season)
    temporary = output.with_suffix('.tmp')
    rankings.to_csv(temporary)
    temporary.replace(output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--season', required=True, help='NBA season in YYYY-YY format')
    parser.add_argument('--logs', type=Path, default=LOGS)
    parser.add_argument('--out', type=Path, default=OUTPUT)
    args = parser.parse_args()
    refresh(args.logs, args.season, args.out)
