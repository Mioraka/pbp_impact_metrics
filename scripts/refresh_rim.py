"""Supplement missing NBA Stats games from finalized NBA CDN play-by-play."""
import json
from concurrent.futures import ThreadPoolExecutor
import requests
from event_counts import cdn
import pandas as pd
from rim_rates import Path, read_events

root = Path('data/rim')
games = read_events(root)
logs = pd.read_parquet('data/nba_player_game_logs.parquet', columns=['season','game_id','game_date'])
logs = logs[logs.season.ge('2000-01')].sort_values('game_date')
ids = logs.game_id.astype(int).unique().tolist()
if not ids or not games:
    raise ValueError('Missing game log or historical index')
target = root/'live-cdn.json'
cache = json.loads(target.read_text()) if target.exists() else {}


count_path = root/'counts-live.json'
counts = json.loads(count_path.read_text()) if count_path.exists() else {}
for path in root.glob("counts-playoffs.json"):
    existing = set(json.loads(path.read_text()))
    break
else:
    existing = set()


def fetch(game):
    try:
        url = f'https://cdn.nba.com/static/json/liveData/playbyplay/playbyplay_{game:010d}.json'
        res = requests.get(url, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://www.nba.com/",
                         "Origin": "https://www.nba.com", "Accept": "application/json"}, timeout=15)
        res.raise_for_status()
        data = res.json()['game']
        actions = data['actions']
        if int(data['gameId']) != game or not any(a['actionType']=='game' and a.get('subType')=='end' for a in actions):
            raise ValueError('incomplete game')
        players = [int(a['personId']) for a in actions if a['actionType']=='violation'
                   and a.get('subType')=='defensive goaltending']
        if all(0 < p < 10000000 for p in players):
            return players, cdn(actions)
    except (ValueError,KeyError,TypeError,requests.RequestException) as exc:
        print(game, str(exc)[:80])
    return None


needed = {int(g) for g in logs.loc[logs.season.gt('2025-26') | (logs.game_id.astype(str).str.zfill(10).str.startswith('00425')), 'game_id']
          if str(int(g)) not in existing and str(int(g)) not in counts}
pending = sorted(set(ids).difference(games).union(ids[-3:], needed))
with ThreadPoolExecutor(5) as pool:
    for game, result in zip(pending, pool.map(fetch,pending)):
        if result is not None:
            cache[str(game)], counts[str(game)] = result
if pending and not any(str(g) in cache for g in pending):
    print('::warning::NBA CDN supplement unavailable. Missing DGT rates remain null.')
count_path.write_text(json.dumps(counts,sort_keys=True)+'\n')
target.write_text(json.dumps(cache,sort_keys=True,indent=1)+'\n')
print('Missing games', sorted(set(ids).difference(read_events(root))))
