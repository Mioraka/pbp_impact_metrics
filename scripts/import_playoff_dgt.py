"""Import a local NBA CDN playoff archive into the game's DGT index."""
import json
from pathlib import Path
import sys

import pyarrow.parquet as pq


def extract(actions, expected):
    games = {}
    seen = set()
    finished = set()
    for row in actions:
        game = int(row['gameId'])
        if game not in expected:
            raise ValueError(f'Unexpected game {game}')
        ids = games.setdefault(game, [])
        kind = row['actionType'], row['subType']
        if kind == ('game', 'end'):
            finished.add(game)
        if kind != ('violation', 'defensive goaltending'):
            continue
        event = game, int(row['actionNumber'])
        player = int(row['personId'])
        if event in seen or not 0 < player < 10_000_000:
            raise ValueError(f'Invalid DGT {event}')
        seen.add(event)
        ids.append(player)
    return {str(g): games[g] for g in sorted(finished)}


if __name__ == '__main__':
    expected = set(map(int, Path('scripts/possessions/expected-playoffs-2025-26.txt').read_text().split()))
    columns = ['gameId','actionNumber','actionType','subType','personId']
    rows = pq.read_table(sys.argv[1], columns=columns).to_pylist()
    data = extract(rows, expected)
    print('Complete games', len(data), 'DGT', sum(map(len,data.values())))
    print('Missing', sorted(expected - set(map(int,data))))
    if not data:
        raise ValueError('No complete playoff games')
    Path('data/rim/live-2025-playoffs.json').write_text(json.dumps(data, indent=1)+'\n')
