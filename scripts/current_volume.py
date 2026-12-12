"""Use the same daily team responses for league, tracked and career datasets."""
from concurrent.futures import ThreadPoolExecutor
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from pull_on_off_volume import STATS, get_payload, norm_name

RAW = Path('data/league_player_on_off_volume_raw.csv')
STATUS = Path('state/league_volume/status.json')


def refresh_league(season, cache):
    teams = {r['Team_id']:r['Team'] for r in json.loads(Path(
        'data/league_team_seasons.json').read_text()) if r['Season'] == season}
    if len(teams) != 30:
        raise ValueError(f'Update league team inventory for {season}')

    def collect(job):
        team, stat = job
        payload, _, _ = get_payload(season, team, stat, timeout=35, attempts=3,
                                    cache=cache/'volume', wait_seconds=3)
        return [dict(Season=season, SeasonType='Regular Season', Team_id=team, Team=teams[team],
                     PlayerName=r['Name'], ResponseRow=i, Stat=stat, On=r['On'], Off=r['Off'],
                     OnOff=r['On-Off'], MinutesOn=r['MinutesOn'], MinutesOff=r['MinutesOff'])
                for i,r in enumerate(payload['results'],1)]

    with ThreadPoolExecutor(3) as pool:
        batches = pool.map(collect, [(team,stat) for team in teams for stat in STATS])
        fresh = pd.DataFrame([row for batch in batches for row in batch])
    tracked = pd.read_csv('data/player_on_off_volume.csv', dtype=str)
    coverage = set(zip(fresh.Team_id, fresh.PlayerName.map(norm_name), fresh.Stat))
    for r in tracked[tracked.Season.eq(season)].itertuples():
        if any((r.Team_id, norm_name(r.API_PLAYER_NAME), stat) not in coverage for stat in STATS):
            raise ValueError(f'Missing tracked volume {r.Player_id} on {r.Team_id}')
    previous = pd.read_csv(RAW, dtype=str, keep_default_na=False)
    result = pd.concat([previous[previous.Season.ne(season)], fresh], ignore_index=True)
    state = json.loads(STATUS.read_text())
    if len(result[['Season','Team_id','Stat']].drop_duplicates()) != state['total_requests']:
        raise ValueError('Incomplete team responses')
    state.update(raw_rows=len(result), updated_at_utc=datetime.now(timezone.utc).isoformat())
    result.to_csv(RAW, index=False)
    STATUS.write_text(json.dumps(state, indent=2)+'\n')
