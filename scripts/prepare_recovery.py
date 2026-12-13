"""Prepare a current regular-season recovery bundle without modifying published files."""
import base64
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import zipfile
from zoneinfo import ZoneInfo

import pandas as pd
import pyarrow.parquet as pq
import requests

from pull_player_game_logs import (HEADERS, request_player_logs, fetch_team_ratings,
                                   parse_logs, game_teams)
from refresh_current_season import current_season
from refresh_shotdetail import fetch, summarize, validate_events


def pack(root, output, season, games, day, baseline):
    output.mkdir(exist_ok=True,parents=True)
    archive = root/'snapshot.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
        for path in sorted((root/'pbp').rglob('*')):
            if path.is_file() and path.name.endswith(('.json','.json.gz')):
                z.write(path,path.relative_to(root).as_posix())
        for name in ('zones.csv','games.parquet','shots.parquet'):
            z.write(root/name,name)
    data = archive.read_bytes()
    encoded = base64.b64encode(data).decode()
    for p in output.glob('part-*'):
        p.unlink()
    for i in range(0,len(encoded),96000):
        (output/f'part-{i//96000:03}').write_text(encoded[i:i+96000])
    info = dict(season=season,date=day.isoformat(),baseline=baseline,
                sha256=hashlib.sha256(data).hexdigest(),completed_games=sorted(games))
    (output/'manifest.json').write_text(json.dumps(info)+'\n')


def prepare():
    day = datetime.now(ZoneInfo('America/Toronto')).date()
    season, phase = current_season(), 'Regular Season'
    root = Path('.cache/daily')/day.isoformat()
    root.mkdir(parents=True,exist_ok=True)
    os.environ['NBA_CACHE'] = str(root/'nba')
    payload = request_player_logs(season,phase)
    ratings = fetch_team_ratings(season,phase,None,season)
    table = parse_logs(payload,season,phase,ratings)
    frame = table.to_pandas()
    url = 'https://cdn.nba.com/static/json/staticData/scheduleLeagueV2.json'
    result = requests.get(url,headers=HEADERS,timeout=60)
    result.raise_for_status()
    schedule = result.json()['leagueSchedule']['gameDates']
    games = {g['gameId'] for d in schedule for g in d['games']
             if g['gameId'].startswith('002') and g['gameStatus']==3}
    if not games or games!=set(frame.game_id) or game_teams(table)!=set(ratings):
        raise ValueError('Game log, schedule or advanced team coverage mismatch')
    dates = pd.to_datetime(frame.game_date)
    shots = pd.concat([fetch(season,phase,d) for _,d in dates.groupby(dates.dt.month)])
    if shots.groupby('GAME_ID').size().to_dict()!=frame.groupby('game_id').fga.sum().to_dict():
        raise ValueError('ShotDetail differs from game attempts')
    validate_events(shots, frame)
    shots.to_parquet(root/'shots.parquet', index=False, compression='zstd')
    pd.DataFrame(summarize(shots,season,phase)).to_csv(root/'zones.csv',index=False)
    pq.write_table(table,root/'games.parquet',compression='zstd')
    baseline = hashlib.sha256(Path('data/nba_player_game_logs.parquet').read_bytes()).hexdigest()
    pack(root,Path('feed-input'),season,games,day,baseline)


if __name__=='__main__':
    prepare()
