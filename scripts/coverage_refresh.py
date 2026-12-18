"""Publish award history, current stints and validated raw volume."""
import json
from datetime import datetime, timezone
from pathlib import Path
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


def update_stints(season):
    old = pd.read_csv(STINTS)
    cohort = old.drop_duplicates('Player_id', keep='last').set_index('Player_id')
    logs = pd.read_parquet(DATA / 'nba_player_game_logs.parquet', filters=[('season', '=', season)])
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


def current(cache, fingerprints=None, reuse_league=False, force=False):
    season = current_season()
    update_stints(season)
    folder = CAREERS / season
    build(season, folder, 1, cache, 2, fresh=True, fingerprints=fingerprints, reuse_league=reuse_league, force=force)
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


if __name__ == '__main__':
    {'history':award_history, 'verify':verify}[sys.argv[1]]()
