#!/usr/bin/env python3
"""Backfill a season of award recipients' career on/off and team context."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from functools import partial
import gzip
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlencode

import pandas as pd

from build_advanced_master import (
    ApiClient, LEAGUE_ENDPOINT, STATUS_FIELDS, calculate_metric, extract_totals_row,
    fetch_player_metrics, read_metric_definitions,
)
from pull_on_off_volume import API as VOLUME_ENDPOINT
from pull_on_off_volume import STATS as VOLUME_STATS
from pull_on_off_volume import cache_path, get_payload as get_volume_payload, norm_name
from pull_on_off_volume import validate_payload as validate_volume

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'
KEYS = ['Season', 'SeasonType', 'Player_id', 'Team_id']
ZONES = {'At Rim': 'AtRim', 'Short Mid Range': 'ShortMidRange', 'Long Mid Range': 'LongMidRange',
         'Corner 3': 'Corner3', 'Arc 3': 'Arc3'}


def name_key(name):
    key = norm_name(name)
    return {'jimmybutleriii': 'jimmybutler', 'stevensmith': 'stevesmith'}.get(key, key)


def cache_volume(season):
    raw = pd.read_csv(DATA / 'league_player_on_off_volume_raw.csv', low_memory=False)
    raw = raw.loc[raw.Season.eq(season)].assign(NameKey=lambda rows: rows.PlayerName.map(name_key))
    by_key = {}
    for key, group in raw.groupby(['SeasonType', 'Team_id', 'NameKey']):
        by_key[key] = {row.Stat: dict(On=row.On, Off=row.Off, MinutesOn=row.MinutesOn,
                                     MinutesOff=row.MinutesOff) for row in group.itertuples()}
    return by_key


def fetch_volume(cache, season, task):
    season_type, team_id, stat = task
    # The first run cached these same API responses in ApiClient's gzip format.
    # Import them into the shared volume cache before considering a network pull.
    query = urlencode(dict(Season=season, SeasonType=season_type, TeamId=team_id, Stat=stat))
    digest = hashlib.sha256(f'{VOLUME_ENDPOINT}?{query}'.encode()).hexdigest()
    old_path = cache.parent / f'{digest}.json.gz'
    season_cache = cache if season_type == 'Regular Season' else cache / season_type
    new_path = cache_path(season_cache, season, str(team_id), stat)
    if old_path.is_file() and not new_path.exists():
        try:
            with gzip.open(old_path, 'rt', encoding='utf-8') as source:
                saved = json.load(source)['payload']
            validate_volume(saved)
        except (OSError, EOFError, KeyError, TypeError, ValueError):
            pass
        else:
            new_path.parent.mkdir(parents=True, exist_ok=True)
            temporary = new_path.with_suffix('.tmp')
            temporary.write_text(json.dumps(saved), encoding='utf-8')
            temporary.replace(new_path)
    payload, _, _ = get_volume_payload(
        season, str(team_id), stat, timeout=35, attempts=3, cache=cache,
        wait_seconds=3, season_type=season_type,
    )
    return {
        (season_type, team_id, name_key(row['Name'])): row for row in payload['results']
    }


def fetch_player(client, expected, key):
    season, season_type, player_id, team_id = key
    payload = fetch_player_metrics(client, season, team_id, player_id, expected, season_type)
    return {row['Stat']: {status: float(row[status]) for status in STATUS_FIELDS}
            for row in payload}


def validate_context(payload):
    league = extract_totals_row(payload)
    teams = payload.get('multi_row_table_data')
    if not isinstance(teams, list) or len(teams) < 16:
        raise ValueError('Team-context response is missing teams')
    ids = [int(team['TeamId']) for team in teams]
    if len(set(ids)) != len(ids) or not league.get('OffPoss'):
        raise ValueError('Duplicate teams or absent league possessions')
    return league, dict(zip(ids, teams))


def fetch_context(client, season, task):
    season_type, side = task
    group_by = 'Team'
    params = dict(Season=season, SeasonType=season_type, StartType='All', GroupBy=group_by, Type=side)
    try:
        payload, _ = client.get_json('context', LEAGUE_ENDPOINT, params, validate_context)
    except RuntimeError:
        params['GroupBy'] = 'Season'
        payload, _ = client.get_json('context', LEAGUE_ENDPOINT, params, validate_context)
    return validate_context(payload)


def run_tasks(tasks, function, results, errors, category, workers):
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {executor.submit(function, task): task for task in tasks}
        for i, future in enumerate(as_completed(futures), 1):
            task = futures[future]
            try:
                results[task] = future.result()
                errors.pop((category, task), None)
            except Exception as exc:
                print(category, task, "failed", exc, flush=True)
                errors[category, task] = str(exc)
            if i % 5 == 0 or i == len(futures):
                print(category, i, '/', len(futures), 'complete', flush=True)


def ratio(numerator, denominator, scale=1):
    return scale * numerator / denominator if denominator else None


def contextual_metrics(definitions, offense, opponent, league=False):
    result = {}
    for definition in definitions:
        metric = definition['metrics']
        identifier = definition['api_stat_id']
        if identifier.startswith('league_symmetry:'):
            definition = by_metric[identifier.split(':', 1)[1]]
            raw = opponent
        else:
            raw = offense
        try:
            result[metric] = calculate_metric(definition, raw, {})
        except (KeyError, ValueError, ZeroDivisionError):
            result[metric] = None
    if not league:
        result['DReb%'] = ratio(offense['DefRebounds'], offense['DefRebounds'] + opponent['OffRebounds'])
        result['OReb%'] = ratio(offense['OffRebounds'], offense['OffRebounds'] + opponent['DefRebounds'])
    result['Minutes'] = None if league else offense['SecondsPlayed'] / 60
    for label, raw in (('', offense), (' - Defense', opponent)):
        for metric, field in (('2PA', 'FG2A'), ('3PA', 'FG3A'), ('FTA', 'FTA')):
            result[f'{metric} per 100 Possessions{label}'] = ratio(raw[field], raw['OffPoss'], 100)
        for zone, field in ZONES.items():
            result[f'{zone} FGA per 100 Possessions{label}'] = ratio(raw[field + 'FGA'], raw['OffPoss'], 100)
    return result


def attach_volume(metrics, volume):
    missing = set(VOLUME_STATS) - volume.keys()
    if missing:
        raise ValueError(f'Missing volume fields {sorted(missing)}')
    on_off = {}
    for status in ('On', 'Off'):
        rates = {'Minutes': float(volume['FGA']['Minutes' + status])}
        for suffix, possession, fga, fta in (
            ('', 'OffPoss', 'FGA', 'FTA'),
            (' - Defense', 'DefPoss', 'OpponentFGA', 'OpponentFTA'),
        ):
            poss = float(volume[possession][status])
            field_goals = float(volume[fga][status])
            threes = field_goals * metrics['3PAr' + suffix][status]
            rates[f'2PA per 100 Possessions{suffix}'] = ratio(field_goals - threes, poss, 100)
            rates[f'3PA per 100 Possessions{suffix}'] = ratio(threes, poss, 100)
            rates[f'FTA per 100 Possessions{suffix}'] = ratio(float(volume[fta][status]), poss, 100)
            for zone in ZONES:
                frequency = metrics[f'{zone} Shot Frequency{suffix}'][status]
                rates[f'{zone} FGA per 100 Possessions{suffix}'] = ratio(field_goals * frequency, poss, 100)
        on_off[status] = rates
    for metric, on in on_off['On'].items():
        off = on_off['Off'][metric]
        metrics[metric] = {'On': on, 'Off': off, 'On-Off': on - off if on is not None and off is not None else None}
    return metrics


def player_rows(key, metrics, league, team, previous):
    for metric, values in metrics.items():
        for status, value in values.items():
            if (metric, status) in previous:
                value = previous[metric, status]
            average = league[metric]
            yield dict(zip(KEYS, key), Metric=metric, CourtStatus=status, Value=value,
                       LeagueAverage=average, TeamAverage=team[metric])


def save_parquet(rows, path):
    if rows:
        frame = pd.DataFrame(rows)
        frame.to_parquet(path, index=False)


def build(season, output, workers, cache, rounds, fresh=False, raw_only=False, fingerprints=None, reuse_league=False, force=False):
    stints = pd.read_csv(DATA / 'career_backfill/career_stints.csv.gz').query('Season == @season')
    assert not stints.empty and not stints.duplicated(KEYS).any()
    definitions = read_metric_definitions(DATA / 'metric_definitions.csv')
    expected = {row['metrics'] for row in definitions}
    existing = pd.read_csv(DATA / 'player_league_master.csv', low_memory=False).query('Season == @season')
    duplicate_values = existing.groupby(KEYS + ['metrics', 'Court Status']).PlayerValue.nunique(dropna=False)
    if duplicate_values.gt(1).any():
        raise ValueError('Conflicting player metrics in the existing master')
    previous = {
        key: {(metric, status): value for metric, status, value in
              frame[['metrics', 'Court Status', 'PlayerValue']].itertuples(index=False, name=None)}
        for key, frame in existing.groupby(KEYS)
    }
    if fingerprints is not None:
        from incremental_teams import unchanged, reuse_players
        stable = set() if force else unchanged(output / 'manifest.json', fingerprints)
        reused = reuse_players(output / 'player_on_off.parquet', stable, previous,
                               expected, STATUS_FIELDS, KEYS)
        print(f'[awards] reused {reused} player stints across {len(stable)} unchanged team phases', flush=True)
    volume = {} if fresh else cache_volume(season)
    if reuse_league:
        volume = {key: value for key, value in cache_volume(season).items()
                  if key[0] == 'Regular Season'}
    todo = list(stints[KEYS].itertuples(index=False, name=None))
    source_names = {}
    for *key, nba_name, player_name in stints[KEYS + ['NBAName', 'Player']].itertuples(index=False, name=None):
        source_names[tuple(key)] = tuple(dict.fromkeys(map(name_key, (nba_name, player_name))))
    for key in todo:
        names = source_names[key]
        candidates = [volume.get((key[1], key[3], name), {}) for name in names]
        volume[key[1], key[3], names[0]] = max(candidates, key=len)
    missing_volume = sorted({
        (key[1], key[3], stat)
        for key in todo for stat in VOLUME_STATS
        if stat not in volume[key[1], key[3], source_names[key][0]]
    })
    context_keys = [(season_type, side) for season_type in stints.SeasonType.unique()
                    for side in ('Team', 'Opponent')]
    player_keys = [key for key in todo if key not in previous]
    print(season, 'stints', len(todo), 'player calls', len(player_keys),
          'volume calls', len(missing_volume), 'context calls', len(context_keys), flush=True)
    client = ApiClient(cache, attempts=3, timeout=35)
    errors, context, players, volume_results = {}, {}, {}, {}
    jobs = [
        ('context', context_keys, partial(fetch_context, client, season), context),
        ('player', player_keys, partial(fetch_player, client, expected), players),
        ('volume', missing_volume, partial(fetch_volume, cache / 'volume', season), volume_results),
    ]
    if raw_only:
        jobs = jobs[-1:]
    for attempt in range(rounds):
        for category, keys, function, results in jobs:
            run_tasks([key for key in keys if key not in results], function, results, errors, category, workers)
        if not errors:
            break
        print(f'{len(errors)} requests failed on pass {attempt + 1}', flush=True)
    for task, values in volume_results.items():
        for key, result in values.items():
            volume.setdefault(key, {})[task[2]] = result

    output.mkdir(parents=True, exist_ok=True)
    raw = []
    for key in todo:
        for stat in VOLUME_STATS:
            for alias in source_names[key]:
                record = volume.get((key[1], key[3], alias), {}).get(stat)
                if record is not None:
                    raw.append(dict(zip(KEYS, key), Stat=stat, **{
                        field: float(record[field]) for field in ('On', 'Off', 'MinutesOn', 'MinutesOff')}))
                    break
            else:
                raise ValueError(f'Missing raw {key} {stat}: {errors}')
    save_parquet(raw, output / 'raw_volume.parquet')
    if raw_only:
        return
    rows, context_rows, league_rows, missing_stints = [], [], [], []
    baselines, teams = {}, {}
    for season_type in stints.SeasonType.unique():
        if any((season_type, side) not in context for side in ('Team', 'Opponent')):
            continue
        offense, offense_teams = context[season_type, 'Team']
        opponent, opponent_teams = context[season_type, 'Opponent']
        baselines[season_type] = contextual_metrics(definitions, offense, opponent, league=True)
        for metric, value in baselines[season_type].items():
            league_rows.append(dict(Season=season, SeasonType=season_type, Metric=metric, Value=value))
        if offense_teams.keys() != opponent_teams.keys():
            raise ValueError(f'Team and opponent totals keys differ for {season} {season_type}')
        for team_id, team_totals in offense_teams.items():
            metrics = contextual_metrics(definitions, team_totals, opponent_teams[team_id])
            teams[season_type, team_id] = metrics
            for metric, value in metrics.items():
                context_rows.append(dict(Season=season, SeasonType=season_type, Team_id=team_id,
                                         Metric=metric, Value=value))
    for key in todo:
        _, season_type, _, team_id = key
        if key not in previous and key not in players:
            missing_stints.append((*key, 'Player metrics'))
            continue
        if (season_type, team_id) not in teams:
            missing_stints.append((*key, 'Team or league context'))
            continue
        volume_key = (season_type, team_id, source_names[key][0])
        for alias in source_names[key][1:]:
            for stat, value in volume.get((season_type, team_id, alias), {}).items():
                volume[volume_key].setdefault(stat, value)
        if key in previous:
            metrics = {metric: {status: previous[key][metric, status] for status in STATUS_FIELDS}
                       for metric in expected}
        else:
            metrics = players[key]
        try:
            attach_volume(metrics, volume[volume_key])
        except ValueError as exc:
            missing_stints.append((*key, str(exc)))
            continue
        rows.extend(player_rows(key, metrics, baselines[season_type], teams[season_type, team_id], previous.get(key, {})))
    output.mkdir(parents=True, exist_ok=True)
    save_parquet(rows, output / 'player_on_off.parquet')
    save_parquet(context_rows, output / 'team_metrics.parquet')
    save_parquet(league_rows, output / 'league_metrics.parquet')
    pd.DataFrame(missing_stints, columns=KEYS+['Missing']).to_csv(output / 'missing_stints.csv', index=False)
    report = dict(season=season, expected_stints=len(todo), completed_stints=len(todo)-len(missing_stints),
                  expected_metrics=len(expected) + 16, failed_requests=len(errors), failures=[
                      dict(category=category, key=task, error=error)
                      for (category, task), error in sorted(errors.items())])
    if fingerprints is not None or reuse_league:
        report['team_fingerprints'] = fingerprints or {}
    (output / 'manifest.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k != 'failures'}), flush=True)
    if errors or missing_stints:
        raise SystemExit(1)


by_metric = {
    row['metrics']: row for row in read_metric_definitions(DATA / 'metric_definitions.csv')
}

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--season', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--cache', type=Path, default=Path('.cache/career-backfill'))
    parser.add_argument('--workers', type=int, default=3)
    parser.add_argument('--rounds', type=int, default=2)
    parser.add_argument('--raw-only', action='store_true')
    args = parser.parse_args()
    if not re.fullmatch(r'20\d\d-\d\d', args.season):
        parser.error('Expected NBA season such as 2025-26')
    build(args.season, args.output, args.workers, args.cache, args.rounds, raw_only=args.raw_only)
