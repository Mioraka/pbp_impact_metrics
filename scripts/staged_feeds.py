"""Import same-day, data-only checkpoints from the feed recovery branch."""
import base64
from datetime import date, datetime
import hashlib
import json
from pathlib import Path
import zipfile
from zoneinfo import ZoneInfo
import pandas as pd
import pyarrow.parquet as pq
import pyarrow.compute as pc

from pull_player_game_logs import SCHEMA, publish_refresh
from refresh_current_season import current_season
from refresh_shotdetail import ZONES, publish

ROOT = Path('.cache/staged')


def unpack(folder, cache, log):
    info = json.loads((folder/'manifest.json').read_text())
    today = datetime.now(ZoneInfo('America/Toronto')).date()
    if (info['date'] != today.isoformat() or info['season'] != current_season()
            or hashlib.sha256(log.read_bytes()).hexdigest() != info['baseline']):
        raise ValueError('Recovery date, season or archive hash changed')
    ROOT.mkdir(parents=True, exist_ok=True)
    bundle = ROOT/'snapshot.zip'
    bundle.write_bytes(base64.b64decode(''.join(p.read_text().strip() for p in sorted(folder.glob('part-*'))),validate=True))
    if hashlib.sha256(bundle.read_bytes()).hexdigest()!=info['sha256']:
        raise ValueError('Recovery checksum mismatch')
    with zipfile.ZipFile(bundle) as z:
        for name in z.namelist():
            if name in ('games.parquet','zones.csv'):
                target = ROOT/name
            elif name.endswith(('.json','.json.gz')) and name.startswith('pbp/'):
                target = cache/name[4:]
                if not target.resolve().is_relative_to(cache.resolve()):
                    raise ValueError('Invalid checkpoint path')
            else:
                raise ValueError('Unexpected checkpoint')
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(z.read(name))
    return info


def games(log, info):
    table = pq.read_table(ROOT/'games.parquet')
    if table.schema != SCHEMA:
        raise ValueError('Game schema changed')
    frame = table.to_pandas()
    if (frame.empty or frame.duplicated(['game_id','player_id','team_id']).any()
            or set(frame.season) != {info['season']} or set(frame.season_type) != {'Regular Season'}
            or set(frame.game_id) != set(info['completed_games'])
            or not frame.groupby('game_id').team_id.nunique().eq(2).all()
            or frame[['team_off_rating','team_def_rating']].isna().any().any()):
        raise ValueError('Incomplete staged NBA game data')
    old = pq.read_table(log)
    if pc.max(old['game_date']).as_py() > frame.game_date.max():
        raise ValueError('Stale staged game data')
    publish_refresh(log,old,date(int(info['season'][:4]),10,1),date.fromisoformat(info['date']),table)


def zones(log, season):
    frame = pd.read_csv(ROOT/'zones.csv')
    if (frame.nba_player_id.duplicated().any() or set(frame.season)!={season}
            or set(frame.season_phase)!={'regular_season'}):
        raise ValueError('Invalid ShotDetail phase')
    logs = pd.read_parquet(log,filters=[('season','=',season),('season_type','=','Regular Season')])
    for field in ('fga','fgm'):
        parts = frame[[z+'_'+field for z in ZONES]]
        expected = logs.groupby('player_id')[field].sum()
        actual = frame.set_index('nba_player_id')['total_'+field]
        if (parts.isna().any().any() or not parts.sum(axis=1).eq(frame['total_'+field]).all()
                or expected.sub(actual,fill_value=0).ne(0).any()):
            raise ValueError('ShotDetail differs from box scores')
    publish(season,frame)
