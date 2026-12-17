"""Count committed events and link blocked attempts to the first rebound."""
from collections import defaultdict, Counter

FIELDS = ['SHOOT_FOUL','OFF_FOUL','TRAVEL','DEF_3SEC','BLK_REC']


def cdn(actions):
    buckets = defaultdict(Counter)
    boards = defaultdict(list)
    attempts = {}
    for a in actions:
        kind, sub, detail = a['actionType'], a.get('subType'), a.get('descriptor')
        pid = int(a.get('personId') or 0)
        if kind == 'rebound':
            boards[a.get('shotActionNumber')].append(a)
        if a.get('isFieldGoal') and a.get('blockPersonId'):
            attempts[a['actionNumber']] = a
        stat = None
        if kind == 'foul':
            if sub == 'personal' and detail == 'shooting':
                stat = 'SHOOT_FOUL'
            elif sub == 'offensive':
                stat = 'OFF_FOUL'
            elif sub == 'technical' and detail == 'defensive-3-second':
                stat = 'DEF_3SEC'
        elif kind == 'turnover' and sub == 'traveling':
            stat = 'TRAVEL'
        if stat:
            buckets[pid if 0 < pid < 10000000 else -int(a['teamId'])][stat] += 1
    for number, shot in attempts.items():
        row = buckets[int(shot['blockPersonId'])]
        row['blocks'] += 1
        rebounds = boards[number]
        if len(rebounds) != 1 or not rebounds[0].get('teamId') or not shot.get('teamId'):
            row['unknown'] += 1
        elif rebounds[0]['teamId'] != shot['teamId']:
            row['BLK_REC'] += 1
    return {str(k):dict(v) for k,v in buckets.items()}


def import_cdn(path):
    import pyarrow.parquet as pq
    cols = 'gameId actionNumber actionType subType descriptor personId teamId isFieldGoal blockPersonId shotActionNumber'.split()
    games = defaultdict(list)
    for batch in pq.ParquetFile(path).iter_batches(columns=cols):
        for a in batch.to_pylist():
            games[int(a['gameId'])].append(a)
    return {str(g):cdn(rows) for g,rows in games.items()
            if any(a['actionType']=='game' and a['subType']=='end' for a in rows)}
