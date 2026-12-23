"""Refresh NBA ShotChartDetail for the active season by month."""
from pathlib import Path
import pandas as pd
import os
import json
from pull_player_game_logs import request_logs
from refresh_current_season import current_season

DATA = Path(__file__).resolve().parents[1] / 'data'
TARGET = DATA / 'nba-shotdetail-player-season-shot-zones.csv'
ZONES = ('0_3','3_10','10_16','16_to_3p','arc_3','corner_3','unclassified')


def zone(row):
    if row.SHOT_TYPE == '3PT Field Goal':
        if 'Corner 3' in row.SHOT_ZONE_BASIC:
            return 'corner_3'
        return 'arc_3'
    if row.SHOT_TYPE != '2PT Field Goal' or pd.isna(row.SHOT_DISTANCE):
        return 'unclassified'
    d = row.SHOT_DISTANCE
    return ZONES[int(d >= 3) + int(d >= 10) + int(d >= 16)]


def fetch(season, phase, dates):
    params = dict.fromkeys(('ContextFilter DateFrom DateTo GameID GameSegment LastNGames '
        'Location Month OpponentTeamID Outcome Period Position PositionID RangeType '
        'RookieYear SeasonSegment StartPeriod EndPeriod StartRange EndRange VsConference '
        'VsDivision').split(), '')
    params.update(Season=season, SeasonType=phase, LeagueID='00', PlayerID=0, TeamID=0,
                  ContextMeasure='FGA', LastNGames=0, Month=0, OpponentTeamID=0, Period=0,
                  DateFrom=dates.min().strftime('%m/%d/%Y'), DateTo=dates.max().strftime('%m/%d/%Y'))
    result = next(r for r in request_logs('shotchartdetail', params)['resultSets']
                  if r['name'] == 'Shot_Chart_Detail')
    frame = pd.DataFrame(result['rowSet'], columns=result['headers'])
    if frame.empty or not frame.SHOT_MADE_FLAG.isin([0,1]).all():
        raise ValueError('Missing or invalid shot events')
    return frame


def summarize(shots, season, phase):
    if shots.duplicated(['GAME_ID','GAME_EVENT_ID']).any():
        raise ValueError('Duplicate shot events')
    shots = shots.assign(zone=[zone(r) for r in shots.itertuples()])
    for pid, group in shots.groupby('PLAYER_ID'):
        row = dict(season_end_year=int(season[:4])+1, season=season,
                   season_phase=phase.lower().replace(' ','_'), nba_player_id=pid,
                   player=group.PLAYER_NAME.iloc[-1], games_with_fga=group.GAME_ID.nunique())
        for label in ('total', *ZONES):
            subset = group if label == 'total' else group[group.zone.eq(label)]
            makes = int(subset.SHOT_MADE_FLAG.sum())
            row[label+'_fga'], row[label+'_fgm'] = len(subset), makes
            if label != 'unclassified':
                row[label+'_fg_pct'] = round(100*makes/len(subset),4) if len(subset) else ''
        yield row


def event_path(season, phase):
    folder = {'Regular Season': 'regular_season', 'Playoffs': 'playoffs'}[phase]
    return DATA / 'shotdetail' / folder / (season[:4] + '.parquet')


def validate_events(shots, group):
    required = ['GAME_ID', 'GAME_EVENT_ID', 'PLAYER_ID', 'ACTION_TYPE', 'SHOT_TYPE',
                'SHOT_DISTANCE', 'SHOT_MADE_FLAG']
    if shots.empty or shots[required].isna().any().any() or shots.ACTION_TYPE.str.strip().eq('').any():
        raise ValueError('Missing ShotDetail fields')
    if not shots.SHOT_TYPE.isin(['2PT Field Goal', '3PT Field Goal']).all():
        raise ValueError('Invalid shot type')
    if shots.duplicated(['GAME_ID', 'GAME_EVENT_ID']).any() or not shots.SHOT_MADE_FLAG.isin([0,1]).all():
        raise ValueError('Invalid or duplicate events')
    expected = group.groupby('game_id').fga.sum().to_dict()
    if expected != shots.groupby('GAME_ID').size().to_dict():
        raise ValueError('ShotDetail totals differ from game logs')

    if 'player_id' in group:
        cols = ['fga'] + (['fgm'] if 'fgm' in group else [])
        expected = group.groupby(['game_id', 'player_id'])[cols].sum()
        actual = shots.groupby(['GAME_ID', 'PLAYER_ID']).SHOT_MADE_FLAG.agg(fga='size', fgm='sum')
        actual.index.names = expected.index.names
        if expected.sub(actual[cols], fill_value=0).ne(0).any().any():
            raise ValueError('ShotDetail player totals differ from game logs')


def cached_events(group):
    # Reuse validated game partitions from the daily feed, even across monthly cutoffs.
    frames = []
    needed = group.groupby('game_id').fga.sum().to_dict()
    root = Path(os.environ.get('SHOT_CACHE_ROOT', '.cache/daily'))
    for path in sorted(root.glob('*/nba/*.json'), reverse=True):
        if not needed:
            break
        try:
            payload = json.loads(path.read_bytes())
            for table in payload.get('resultSets', []):
                if table['name'] != 'Shot_Chart_Detail':
                    continue
                frame = pd.DataFrame(table['rowSet'], columns=table['headers'])
                for game, block in frame.groupby('GAME_ID'):
                    if needed.get(game) == len(block):
                        try:
                            validate_events(block, group.loc[group.game_id.eq(game)])
                        except (KeyError, ValueError):
                            continue
                        frames.append(block)
                        del needed[game]
        except (KeyError, AttributeError, TypeError, ValueError, OSError):
            continue
    return frames, needed


def live_window(path, group, needed):
    from concurrent.futures import ThreadPoolExecutor
    from live_fallback import events
    frames = []
    if path.exists():
        old = pd.read_parquet(path)
        for gid, block in old.groupby('GAME_ID'):
            if needed.get(gid) == len(block):
                try:
                    validate_events(block, group.loc[group.game_id.eq(gid)])
                except (KeyError, ValueError):
                    continue
                frames.append(block)
                del needed[gid]
    names = group.set_index(['game_id','player_id']).player_name.to_dict()
    dates = group.set_index('game_id').game_date.to_dict()
    with ThreadPoolExecutor(4) as pool:
        for batch in pool.map(events, sorted(needed)):
            for shot in batch:
                gid = shot['GAME_ID']
                shot['PLAYER_NAME'] = names.get((gid, shot['PLAYER_ID']), shot['PLAYER_NAME'])
                shot['GAME_DATE'] = str(dates[gid]).replace('-','')
            frames.append(pd.DataFrame(batch))
    return frames


def main():
    season = current_season()
    logs = pd.read_parquet(DATA / 'nba_player_game_logs.parquet', filters=[('season','=',season)])
    rows, files = [], []
    for phase, group in logs.groupby('season_type'):
        path = event_path(season, phase)
        frames, needed = cached_events(group)
        dates = pd.to_datetime(group.loc[group.game_id.isin(needed), 'game_date'])
        try:
            for _, part in dates.groupby(dates.dt.month):
                fetched = fetch(season, phase, part)
                block = fetched[fetched.GAME_ID.isin(needed)]
                for gid, game in block.groupby('GAME_ID'):
                    if len(game) == needed[gid]:
                        frames.append(game)
                        del needed[gid]
            if needed:
                raise RuntimeError(f'Incomplete ShotDetail response for {len(needed)} games')
        except RuntimeError as exc:
            if os.getenv('NBA_LIVE_FALLBACK') != '1':
                raise
            print('Using provisional CDN events:', exc, flush=True)
            frames.extend(live_window(path, group, needed.copy()))
        shots = pd.concat(frames, ignore_index=True).sort_values(['GAME_ID','GAME_EVENT_ID'])
        if 'GAME_DATE' in shots:
            shots['GAME_DATE'] = pd.to_numeric(shots.GAME_DATE, errors='raise').astype('Int64')
        shots['_season'] = int(season[:4])
        shots['_season_type'] = {'Regular Season': 'rg', 'Playoffs': 'po'}[phase]
        shots['SOURCE'] = shots['SOURCE'].fillna('nba_stats') if 'SOURCE' in shots else 'nba_stats'
        metadata = ['_season', '_season_type', 'SOURCE']
        shots = shots[[c for c in shots if c not in metadata] + metadata]
        validate_events(shots, group)
        rows.extend(summarize(shots, season, phase))
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix('.tmp')
        shots.to_parquet(tmp, index=False, compression='zstd')
        validate_events(pd.read_parquet(tmp), group)
        files.append((tmp, path))
        print(phase, len(shots), 'shots', shots.ACTION_TYPE.nunique(), 'action types')
    publish(season,pd.DataFrame(rows))
    for tmp, path in files:
        tmp.replace(path)
    return [path for _, path in files]


def publish(season,fresh):
    previous = pd.read_csv(TARGET, dtype=str, keep_default_na=False)
    if fresh.empty or set(fresh) != set(previous):
        raise ValueError('Empty season or schema mismatch')
    old = previous[previous.season.eq(season)]
    if not set(old.season_phase).issubset(fresh.season_phase):
        raise ValueError('Lost an existing phase')
    history = previous[previous.season.ne(season)]
    out = fresh if history.empty else pd.concat([history, fresh])
    tmp = TARGET.with_suffix('.tmp')
    out.to_csv(tmp, index=False)
    tmp.replace(TARGET)
    print(season, len(fresh), 'player phases', fresh.total_fga.sum(), 'shots')


if __name__ == '__main__':
    main()

