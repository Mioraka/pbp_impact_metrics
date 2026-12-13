"""Current ESPN field-goal technique counts. Never substitute for NBA ACTION_TYPE."""
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo
from urllib.error import HTTPError
import pandas as pd
from espn_shot_mix import classify, read_season, read_supplement, columns
from sync_espn_pbp import get_season, write_tail


def main():
    today = datetime.now(ZoneInfo('America/Toronto')).date()
    year = today.year + (today.month >= 10)
    tables = []
    with TemporaryDirectory() as temp:
        folder = Path(temp)
        games, through = set(), None
        try:
            path, games, _, through = get_season(folder, year)
            tables.append(read_season(path))
        except HTTPError as exc:
            if exc.code != 404:
                raise
        tail, n, end = write_tail(folder,today,year,games,through)
        if n:
            tables.append(read_supplement(tail,year,games))
    if not tables:
        raise ValueError('No current games')
    raw = pd.concat(tables, ignore_index=True)
    raw = raw[raw.season_type.isin([2,3])]
    shots = classify(raw)
    if shots.empty or set(shots.game_id) != set(raw.game_id):
        raise ValueError('Incomplete game coverage')
    shots['type_text'] = shots.type_text.fillna('Unknown')
    shots['player'] = shots.athlete_id_1.map(shots.groupby('athlete_id_1').athlete_name_1.first())
    keys = ['season_phase','athlete_id_1','player','type_text']
    out = shots.groupby(keys,dropna=False).size().reset_index(name='fga')
    out['season_start'] = year-1
    out['source'] = 'ESPN'
    out['through'] = str(end)
    out['phase_games'] = out.season_phase.map(shots.groupby('season_phase').game_id.nunique())
    if out.fga.sum()!=len(shots) or out.type_text.nunique()<5:
        raise ValueError('Invalid shot-type totals')
    target = Path('data/shot_types_espn') / f'{year-1}.csv.gz'
    target.parent.mkdir(exist_ok=True)
    if target.exists():
        old = pd.read_csv(target)
        if not set(old.season_phase).issubset(out.season_phase) or old.through.max()>str(end):
            raise ValueError('Refusing stale shot data')
        for phase,part in old.groupby('season_phase'):
            if out.loc[out.season_phase.eq(phase),'phase_games'].max()<part.phase_games.max():
                raise ValueError('Lost games')
    out.to_csv(target,index=False,compression={'method':'gzip','mtime':0})
    print(target,len(shots),shots.game_id.nunique(),out.type_text.nunique(),end)


if __name__ == '__main__':
    main()
