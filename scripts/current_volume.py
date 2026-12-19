"""Use the same daily team responses for league, tracked and career datasets."""
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from pull_on_off_volume import STATS, get_payload, norm_name

RAW = Path('data/league_player_on_off_volume_raw.csv')
STATUS = Path('state/league_volume/status.json')


def refresh_league(season, cache, fingerprints=None, force=False):
    teams = {r['Team_id']:r['Team'] for r in json.loads(Path(
        'data/league_team_seasons.json').read_text()) if r['Season'] == season}
    if len(teams) != 30:
        raise ValueError(f'Update league team inventory for {season}')

    def collect(job):
        team, stat = job
        payload, _, _ = get_payload(season, team, stat, timeout=75, attempts=3,
                                    cache=cache/'volume', wait_seconds=3)
        return [dict(Season=season, SeasonType='Regular Season', Team_id=team, Team=teams[team],
                     PlayerName=r['Name'], ResponseRow=i, Stat=stat, On=r['On'], Off=r['Off'],
                     OnOff=r['On-Off'], MinutesOn=r['MinutesOn'], MinutesOff=r['MinutesOff'])
                for i,r in enumerate(payload['results'],1)]

    from incremental_teams import unchanged
    previous = pd.read_csv(RAW, dtype=str, keep_default_na=False)
    stable = set() if force else unchanged(STATUS, fingerprints or {})
    rows, failures = [], []
    for team in teams:
        old = previous[previous.Season.eq(season) & previous.Team_id.eq(str(team))
                       & previous.SeasonType.eq('Regular Season')]
        if (f'Regular Season:{team}' in stable and set(old.Stat) == set(STATS)
                and not list((cache/'volume'/season/str(team)).glob('*.json'))):
            rows.extend(old.to_dict('records'))
            print('[league] reused unchanged team',team,flush=True)
            continue
        print('[league] collecting team',team,flush=True)
        for stat in STATS:
            try:
                rows.extend(collect((team,stat)))
            except (ValueError,RuntimeError,OSError) as exc:
                failures.append((team,stat,str(exc)))
        print('Volume checkpoint',team,len(rows),'rows',len(failures),'pending',flush=True)
    if failures:
        raise RuntimeError(f'Incomplete volume, retry {len(failures)} requests: {failures[:3]}')
    fresh = pd.DataFrame(rows)
    tracked = pd.read_csv('data/player_on_off_volume.csv', dtype=str)
    coverage = set(zip(fresh.Team_id, fresh.PlayerName.map(norm_name), fresh.Stat))
    for r in tracked[tracked.Season.eq(season)].itertuples():
        if any((r.Team_id, norm_name(r.API_PLAYER_NAME), stat) not in coverage for stat in STATS):
            raise ValueError(f'Missing tracked volume {r.Player_id} on {r.Team_id}')
    result = pd.concat([previous[previous.Season.ne(season)], fresh], ignore_index=True)
    state = json.loads(STATUS.read_text())
    if len(result[['Season','Team_id','Stat']].drop_duplicates()) != state['total_requests']:
        raise ValueError('Incomplete team responses')
    state['team_fingerprints'] = fingerprints or {}
    state.update(raw_rows=len(result), updated_at_utc=datetime.now(timezone.utc).isoformat())
    result.to_csv(RAW, index=False)
    STATUS.write_text(json.dumps(state, indent=2)+'\n')
