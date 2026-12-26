"""Cross-check postseason partitions against game logs and award identifiers."""
from pathlib import Path
import pandas as pd
from models.contracts import api_season

D = Path('data')
logs = pd.read_parquet(D/'nba_player_game_logs.parquet', columns=['season','game_id','team_id','wl','team_off_rating','player_id','fga','min'],
                       filters=[('season_type','=','Playoffs')])
zones = pd.read_csv(D/'nba-shotdetail-player-season-shot-zones.csv')
play = pd.read_csv(D/'nba_player_playtypes.csv.gz')
stints = pd.read_csv(D/'career_backfill/career_stints.csv.gz')
award = set(stints.Player_id)
for name in ('league_player_on_off_volume_raw','player_on_off_volume','player_league_master'):
    print(name, pd.read_csv(D/(name+'.csv'), usecols=['SeasonType']).SeasonType.value_counts().to_dict())
columns = {'player_on_off': ['Player_id', 'Team_id'], 'raw_volume': ['Player_id', 'Team_id'],
           'team_metrics': ['Team_id'], 'league_metrics': ['SeasonType']}
years = set(logs.season.str[:4].astype(int))
for year in range(1979, max(years) + 1):
    s = api_season(year)
    if year not in years:
        raise ValueError(f'Missing playoff game logs for {s}')
    g = logs[logs.season.eq(s)]
    teams = g.drop_duplicates(['game_id','team_id'])
    pairs = teams.groupby('game_id').team_id.apply(lambda t: tuple(sorted(t)))
    wins = teams[teams.wl.eq('W')].groupby(['game_id','team_id']).size().reset_index()
    wins['pair'] = wins.game_id.map(pairs)
    series = wins.groupby(['pair','team_id']).size().groupby(level=0).max()
    print('PO',s,len(pairs),g.team_id.nunique(),len(series),series.value_counts().to_dict(),
          'ratings missing',teams.team_off_rating.isna().sum(),end=' ')
    if year >= 1996:
        z = zones[zones.season.eq(s) & zones.season_phase.eq('playoffs')].set_index('nba_player_id')
        attempts = g.groupby('player_id').fga.sum()
        diff = attempts.sub(z.total_fga,fill_value=0)
        if diff.ne(0).any():
            print('delta',diff[diff.ne(0)].to_dict(),end=' ')
        print('zones',len(z),'FGA missing/excess',int(diff.clip(lower=0).sum()),int(-diff.clip(upper=0).sum()),end=' ')
    if year >= 2000:
        base = D/'award_career_metrics'/s
        expected = set(zip(*[g.loc[g.player_id.isin(award) & g['min'].gt(0),c] for c in ['player_id','team_id']]))
        for file in ('player_on_off','team_metrics','league_metrics','raw_volume'):
            path = base/(file+'.parquet')
            if not path.exists():
                print(file,'absent',end=' ')
                continue
            data = pd.read_parquet(path, columns=columns[file], filters=[('SeasonType','=','Playoffs')])
            if 'Player_id' in data:
                keys = set(zip(data.Player_id,data.Team_id))
                print(file,len(keys),'missing',sorted(expected-keys)[:10],end=' ')
            elif 'Team_id' in data:
                print('missing teams',sorted(set(g.team_id)-set(data.Team_id)),end=' ')
            else:
                print('league',len(data),end=' ')
    if year >= 2012:
        p = play[play.season.eq(s) & play.season_type.eq('Playoffs')]
        print('playtypes',p.play_type.nunique(),end=' ')
    print()
