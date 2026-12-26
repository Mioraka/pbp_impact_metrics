"""Publish award history, current stints and validated raw volume."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import shutil
import sys
import pandas as pd
from backfill_award_careers import DATA, KEYS, build
from refresh_current_season import current_season
from pull_on_off_volume import STATS

CAREERS = DATA / 'award_career_metrics'
INPUT = DATA / 'career_backfill'
STINTS = INPUT / 'career_stints.csv.gz'


def award_history():
    awards = pd.read_csv(INPUT / 'award_selections.csv.gz')
    ids = pd.read_csv(STINTS)[['Player', 'Player_id']].drop_duplicates()
    if ids.Player.duplicated().any() or awards.groupby('player').player_id.nunique().max() != 1:
        raise ValueError('Ambiguous award identities')
    awards = awards.merge(ids, left_on='player', right_on='Player', how='left', validate='m:1')
    awards['NBA_ID'] = awards.pop('Player_id').astype('Int64')
    awards.drop(columns='Player').to_csv(DATA / 'award_history.csv', index=False)
    print(len(awards), 'selections,', awards.NBA_ID.nunique(), 'matched NBA players')


def team_inputs(logs):
    # A DNP still changes off-court possessions. Include corrections to any box score.
    return {f'{phase}/{team}': hashlib.sha256(
        frame.sort_values(['game_id', 'player_id']).to_csv(index=False).encode()
    ).hexdigest() for (phase, team), frame in logs.groupby(['season_type', 'team_id'])}


def update_stints(season):
    old = pd.read_csv(STINTS)
    cohort = old.drop_duplicates('Player_id', keep='last').set_index('Player_id')
    logs = pd.read_parquet(DATA / 'nba_player_game_logs.parquet', filters=[('season', '=', season)])
    inputs = team_inputs(logs)
    inputs['definitions'] = hashlib.sha256((DATA / 'metric_definitions.csv').read_bytes()).hexdigest()
    logs = logs[logs.player_id.isin(cohort.index) & logs['min'].gt(0)]
    if logs.empty:
        raise ValueError('No current award player games')
    new = logs.groupby(['season','season_type','player_id','team_id'], as_index=False).agg(
        NBAName=('player_name','last'), Team=('team_abbreviation','last'),
        BoxScoreMinutes=('min','sum'), Games=('game_id','nunique'))
    new.columns = KEYS + list(new.columns[4:])
    for col in ('Player', 'Awards'):
        new[col] = new.Player_id.map(cohort[col])
    prior = old.loc[old.Season.eq(season)]
    if not prior.set_index(KEYS).index.isin(new.set_index(KEYS).index).all():
        raise ValueError('Game logs would remove an existing stint')
    pd.concat([old[old.Season.ne(season)], new], ignore_index=True).to_csv(
        STINTS, index=False, compression={'method':'gzip','mtime':0})
    return inputs


def current(cache):
    season = current_season()
    inputs = update_stints(season)
    folder = CAREERS / season
    build(season, folder, 1, cache, 2, fresh=True, inputs=inputs)
    index = CAREERS / 'manifest.json'
    entries = [m for m in json.loads(index.read_text()) if m['season'] != season]
    entries.append(json.loads((folder / 'manifest.json').read_text()))
    index.write_text(json.dumps(entries, indent=2) + '\n')


def verify():
    tracked = pd.read_csv(DATA / 'player_on_off_volume.csv')
    master = pd.read_csv(DATA / 'player_league_master.csv', usecols=KEYS)
    if set(map(tuple, master.values)) != set(map(tuple, tracked[KEYS].values)):
        raise ValueError('Master and tracked volume differ')
    for folder in sorted(CAREERS.glob('20??-??')):
        frame = pd.read_parquet(folder / 'raw_volume.parquet')
        stints = pd.read_parquet(folder / 'player_on_off.parquet', columns=KEYS).drop_duplicates()
        if (frame.duplicated(KEYS+['Stat']).any() or set(frame.Stat) != set(STATS)
                or not frame.groupby(KEYS).size().eq(len(STATS)).all()
                or set(map(tuple, frame[KEYS].values)) != set(map(tuple, stints.values))):
            raise ValueError(f'Incomplete raw volume {folder}')
        print(folder.name, len(stints), len(frame))


def stage_archive(staged, raw_only):
    """Validate the entire artifact set before copying into the disposable checkout."""
    index = CAREERS / 'manifest.json'
    seasons = [item['season'] for item in json.loads(index.read_text())]
    folders = {path.name.removeprefix('award-career-'): path for path in staged.glob('award-career-*')}
    if not seasons or len(folders) != len(seasons) or set(folders) != set(seasons):
        raise ValueError('Missing, duplicate or unexpected career seasons')
    names = ['raw_volume.parquet']
    if not raw_only:
        names += ['player_on_off.parquet', 'team_metrics.parquet', 'league_metrics.parquet', 'manifest.json']
    entries = []
    for season in seasons:
        folder = folders[season]
        if not all((folder / name).is_file() for name in names):
            raise ValueError(f'Incomplete artifact for {season}')
        if not raw_only:
            item = json.loads((folder / 'manifest.json').read_text())
            if (item['season'] != season or item['failed_requests']
                    or not item['expected_stints'] == item['completed_stints'] > 0):
                raise ValueError(f'Invalid career manifest for {season}')
            entries.append(item)
    for season in seasons:
        (CAREERS / season).mkdir(exist_ok=True)
        for name in names:
            shutil.copy2(folders[season] / name, CAREERS / season / name)
    verify()
    if not raw_only:
        index.write_text(json.dumps(entries, indent=2) + '\n')


if __name__ == '__main__':
    actions = {
        'history': award_history,
        'verify': verify,
        'stage-volume': lambda: stage_archive(Path('staged'), raw_only=True),
        'stage-full': lambda: stage_archive(Path('staged'), raw_only=False),
    }
    actions[sys.argv[1]]()
