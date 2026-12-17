"""Individual defensive events, repeated as stint attributes on every metric row."""
import base64
import gzip
import json
from collections import Counter
from event_counts import FIELDS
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
        'season','season_type','player_id','team_id','game_id','blk','min','pf'])
    logs.columns = KEY + ['game','BLK','minutes','PF']
    logs = logs.loc[logs.minutes.gt(0)].merge(stints[KEY], validate='m:1')
    logs['game'] = logs.game.astype(int)
    if logs.duplicated(KEY+['game']).any():
        raise ValueError('Duplicate player-game')
    logs['DGT'] = [
        games[g][p] if g in games and not games[g][-t] else float('nan')
        for p,t,g in zip(logs.Player_id, logs.Team_id, logs.game)]
    archived = logs.Season.lt('2025-26') | (logs.Season.eq('2025-26') & logs.SeasonType.eq('Regular Season'))
    live = {}
    for path in sorted((data/'rim').glob('counts-*.json')):
        live.update(json.loads(path.read_text()))
    def lookup(g,p,t,blk):
        game = live.get(str(g))
        if game is None:
            return [None]*4 + [0 if blk == 0 else None]
        row = game.get(str(p), {})
        bad = game.get(str(-t), {})
        result = [row.get(k,0) if not bad.get(k) else None for k in FIELDS]
        if row.get('blocks',0) != blk or row.get('unknown'):
            result[-1] = None
        return result
    subset = logs.loc[~archived]
    events = [lookup(g,p,t,b) for g,p,t,b in zip(subset.game,subset.Player_id,subset.Team_id,subset.BLK)]
    logs[FIELDS] = pd.DataFrame(events,columns=FIELDS,index=subset.index,dtype=float)
    group = logs.groupby(KEY)
    stats = ['BLK','DGT','PF',*FIELDS]
    expected = stints.set_index(KEY).Games
    valid = group.size().eq(expected.reindex(group.size().index))
    out = group[stats].sum().where(group[stats].count().eq(group.size(),axis=0)).astype('Int64')
    hist = pd.read_csv(data/'rim/historical-events.csv').set_index(KEY).reindex(out.index)
    covered = hist.GP.eq(group.size())
    for stat in FIELDS:
        ok = covered & hist.official.eq(out.BLK) if stat=='BLK_REC' else covered
        out.loc[ok,stat] = hist.loc[ok,stat].astype('Int64')
    out.loc[~valid,:] = pd.NA
    if (out.BLK_REC > out.BLK).any():
        raise ValueError('Recoveries exceed official blocks')
    return out.reset_index()


def rates(meta):
    for stat in ['BLK','DGT','PF',*FIELDS]:
        poss = meta.OffPoss_On if stat in ('OFF_FOUL','TRAVEL') else meta.DefPoss_On
        meta[stat+'/100'] = meta[stat].astype(float)*100/poss.where(poss.gt(0))
    meta['BLK_REC%'] = meta.BLK_REC.astype(float)*100/meta.BLK.astype(float).where(meta.BLK.gt(0))
    return meta
