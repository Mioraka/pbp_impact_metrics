"""Build current-season nine-category fantasy rankings from NBA game logs."""
import argparse
from pathlib import Path

import pandas as pd

COUNTS = ('fg3m', 'pts', 'reb', 'ast', 'stl', 'blk', 'tov')
SHOOTING = (('fgm', 'fga', 'fg_pct'), ('ftm', 'fta', 'ft_pct'))
BOX = (*COUNTS, 'fgm', 'fga', 'ftm', 'fta')
CATEGORIES = (*COUNTS, 'fg_pct', 'ft_pct')
POPULATION_SIZE = 150
OUTPUT = Path('data/fantasy_zscore_current.csv')
LOGS = Path('data/nba_player_game_logs.parquet')


def standardize(values, reference, center):
    deviation = reference.std(ddof=1)
    if pd.isna(deviation) or deviation == 0:
        return 0.0
    return (values - center) / deviation


def category_scores(stats, reference):
    scores = pd.DataFrame(index=stats.index)
    for category in COUNTS:
        scores[category] = standardize(stats[category], reference[category],
                                         reference[category].mean())
    scores['tov'] *= -1
    for makes, attempts, category in SHOOTING:
        volume = reference[attempts].sum()
        baseline = reference[makes].sum() / volume if volume else 0.0
        impact = stats[makes] - baseline * stats[attempts]
        reference_impact = reference[makes] - baseline * reference[attempts]
        scores[category] = standardize(impact, reference_impact, 0.0)
    return scores


def rank_players(games, season):
    if games.empty:
        raise ValueError(f'{season}: no regular-season player game logs')
    required = ['game_id', 'game_date', 'player_id', 'player_name', 'team_id', *BOX]
    if games[required].isna().any().any() or games.duplicated(['game_id', 'player_id']).any():
        raise ValueError(f'{season}: incomplete or duplicate player game logs')

    team_games = int(games.groupby('team_id')['game_id'].nunique().max())
    # Ceiling of 50/82 times the games played by the team furthest into its schedule.
    min_gp = (50 * team_games + 81) // 82
    by_player = games.sort_values(['game_date', 'game_id']).groupby('player_id')
    gp = by_player['game_id'].nunique()
    stats = by_player[list(BOX)].sum().div(gp, axis=0)
    qualified = stats.loc[gp >= min_gp]
    if qualified.empty:
        raise ValueError(f'{season}: no players qualify at {min_gp} games')

    preliminary = category_scores(qualified, qualified).mean(axis=1)
    # groupby sorts by player ID, so stable sorting resolves cutoff ties by ID.
    reference_ids = preliminary.sort_values(ascending=False, kind='stable').head(POPULATION_SIZE).index
    scores = category_scores(stats, stats.loc[reference_ids])
    result = stats.copy()
    for makes, attempts, category in SHOOTING:
        result[category] = (stats[makes] / stats[attempts].where(stats[attempts] > 0)).fillna(0)
    result = result.join(scores.add_suffix('_z'))
    result.insert(0, 'season', season)
    result.insert(1, 'player_name', by_player['player_name'].last())
    result['gp'] = gp
    result['qualified'] = gp >= min_gp
    result['reference_population'] = result.index.isin(reference_ids)
    result['average_9_cat_value'] = scores.mean(axis=1)
    result['season_rank'] = result['average_9_cat_value'].where(result['qualified']).rank(
        method='min', ascending=False).astype('Int64')
    result['min_gp'] = min_gp
    result['max_team_gp'] = team_games
    result['through'] = games['game_date'].max()
    return result.sort_values(['qualified', 'average_9_cat_value'], ascending=False, kind='stable')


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
