"""Read the existing release without invoking the ESPN updater."""
from pathlib import Path
import subprocess
import tempfile
import pandas as pd

logs = pd.read_parquet('data/nba_player_game_logs.parquet', columns=['season','game_id'],
                       filters=[('season_type','=','Playoffs')])
counts = logs.groupby('season').game_id.nunique()
with tempfile.TemporaryDirectory() as tmp:
    def download(name):
        subprocess.run(['gh','release','download','espn-nba-play-by-play','--pattern',name,
                        '--dir',tmp], check=True)
        return Path(tmp)/name

    zones = pd.read_csv(download('espn-nba-player-season-shot-zones.csv'))
    for year in range(2002,2027):
        path = download(f'play_by_play_{year}.parquet')
        frame = pd.read_parquet(path, columns=['season_type','game_id'])
        n = frame[frame.season_type.eq(3)].game_id.nunique()
        z = zones[zones.season_end_year.eq(year) & zones.season_phase.eq('playoffs')]
        season = f'{year-1}-{year%100:02}'
        print('ESPN',season,'games',n,'NBA',counts.get(season,0),'zone rows',len(z),flush=True)
        path.unlink()
