"""Refresh NBA ShotChartDetail for the active season by month."""
from pathlib import Path
import pandas as pd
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


def main():
    season = current_season()
    logs = pd.read_parquet(DATA / 'nba_player_game_logs.parquet', filters=[('season','=',season)])
    rows = []
    for phase, group in logs.groupby('season_type'):
        dates = pd.to_datetime(group.game_date)
        shots = pd.concat([fetch(season, phase, part) for _, part in dates.groupby(dates.dt.month)])
        expected = group.groupby('game_id').fga.sum().sort_index()
        actual = shots.groupby('GAME_ID').size().sort_index()
        if expected.to_dict() != actual.to_dict():
            raise ValueError('ShotDetail totals differ from game logs')
        rows.extend(summarize(shots, season, phase))
    publish(season,pd.DataFrame(rows))


def publish(season,fresh):
    previous = pd.read_csv(TARGET, dtype=str, keep_default_na=False)
    if fresh.empty or set(fresh) != set(previous):
        raise ValueError('Empty season or schema mismatch')
    old = previous[previous.season.eq(season)]
    if not set(old.season_phase).issubset(fresh.season_phase):
        raise ValueError('Lost an existing phase')
    out = pd.concat([previous[previous.season.ne(season)], fresh])
    tmp = TARGET.with_suffix('.tmp')
    out.to_csv(tmp, index=False)
    tmp.replace(TARGET)
    print(season, len(fresh), 'player phases', fresh.total_fga.sum(), 'shots')


if __name__ == '__main__':
    main()
