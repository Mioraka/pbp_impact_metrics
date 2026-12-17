"""Individual defensive events, repeated as stint attributes on every metric row."""
import base64
import gzip
import json
from collections import Counter
from pathlib import Path

import pandas as pd

KEY = ['Season', 'SeasonType', 'Player_id', 'Team_id']


def read_events(root):
    games = {}
    for path in sorted(root.glob('dgt-*.txt')):
        for line in gzip.decompress(base64.decodebytes(path.read_bytes())).decode().splitlines():
            game, ids = line.split(':')
            games[int(game)] = Counter(map(int, filter(None, ids.split(','))))
    for path in sorted(root.glob('live-*.json')):
        for game, ids in json.loads(path.read_text()).items():
            games[int(game)] = Counter(ids)
    return games


def totals(stints, data=Path('data')):
    games = read_events(data/'rim')
    logs = pd.read_parquet(data/'nba_player_game_logs.parquet', columns=[
        'season','season_type','player_id','team_id','game_id','blk','min'])
    logs.columns = KEY + ['game','BLK','minutes']
    logs = logs.loc[logs.minutes.gt(0)].merge(stints[KEY], validate='m:1')
    logs['game'] = logs.game.astype(int)
    if logs.duplicated(KEY+['game']).any():
        raise ValueError('Duplicate player-game')
    logs['DGT'] = [
        games[g][p] if g in games and not games[g][-t] else float('nan')
        for p,t,g in zip(logs.Player_id, logs.Team_id, logs.game)]
    group = logs.groupby(KEY)
    out = group[['BLK','DGT']].sum()
    expected = stints.set_index(KEY).Games
    for stat in ('BLK','DGT'):
        valid = group[stat].count().eq(expected.reindex(out.index)) & group.size().eq(expected.reindex(out.index))
        out[stat] = out[stat].where(valid).astype('Int64')
    return out.reset_index()


def rates(meta):
    possessions = meta.DefPoss_On.where(meta.DefPoss_On.gt(0))
    for stat in ('BLK','DGT'):
        meta[stat+'/100'] = meta[stat].astype(float)*100/possessions
    return meta
