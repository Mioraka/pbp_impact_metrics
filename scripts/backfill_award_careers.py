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
    ApiClient, LEAGUE_ENDPOINT, extract_totals_row,
    fetch_player_metrics, read_metric_definitions,
)
from pull_on_off_volume import API as VOLUME_ENDPOINT
from models.contracts import STINT_KEY as KEYS, VOLUME_STATS
from models.impact import STATUS_FIELDS, attach_volume, career_metrics, contextual_metrics
from pull_on_off_volume import cache_path, get_payload as get_volume_payload, norm_name
from pull_on_off_volume import validate_payload as validate_volume

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'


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
                errors[category, task] = str(exc)
            if i % 25 == 0 or i == len(futures):
                print(category, i, '/', len(futures), 'complete', flush=True)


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


def reusable_players(output, inputs, raw, expected, candidates):
    """Reuse base values only when games and all six on/off volume rows agree."""
    manifest = output / 'manifest.json'
    values = output / 'player_on_off.parquet'
    counts = output / 'raw_volume.parquet'
    if not all(path.exists() for path in (manifest, values, counts)):
        return {}
    prior = json.loads(manifest.read_text()).get('team_inputs', {})
    if inputs.get('definitions') != prior.get('definitions'):
        return {}
    eligible = {key for key in candidates if (team := f'{key[1]}/{key[3]}') in inputs
                and prior.get(team) == inputs[team]}
    if not eligible:
        return {}
    old = {key: frame for key, frame in pd.read_parquet(counts).groupby(KEYS)}

    def ordered(frame):
        return frame.sort_values('Stat').reset_index(drop=True)

    unchanged = {key for key, frame in pd.DataFrame(raw).groupby(KEYS)
                 if key in eligible and key in old and ordered(frame).equals(ordered(old[key]))}
    result = {}
    for key, frame in pd.read_parquet(values).groupby(KEYS):
        if key not in unchanged or frame.duplicated(['Metric', 'CourtStatus']).any():
            continue
        lookup = frame.set_index(['Metric', 'CourtStatus']).Value.to_dict()
        if all((m, status) in lookup for m in expected for status in STATUS_FIELDS):
            result[key] = {m: {status: lookup[m, status] for status in STATUS_FIELDS}
                           for m in sorted(expected)}
    return result


def build(season, output, workers, cache, rounds, fresh=False, raw_only=False, inputs=None):
    stints = pd.read_csv(DATA / 'career_backfill/career_stints.csv.gz').query('Season == @season')
    if stints.empty or stints.duplicated(KEYS).any():
        raise ValueError(f'Missing or duplicate stints for {season}')
    volume = {} if fresh else cache_volume(season)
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
    errors, context, players, volume_results = {}, {}, {}, {}
    jobs = []
    if not raw_only:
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
        context_keys = [(phase, side) for phase in stints.SeasonType.unique()
                        for side in ('Team', 'Opponent')]
        player_keys = [key for key in todo if key not in previous]
        client = ApiClient(cache / 'advanced-cache' if fresh else cache, attempts=3, timeout=35)
        jobs.append(('context', context_keys, partial(fetch_context, client, season), context))
        if inputs is None:
            jobs.append(('player', player_keys, partial(fetch_player, client, expected), players))
    jobs.append(('volume', missing_volume, partial(fetch_volume, cache / 'volume', season), volume_results))
    print(season, 'stints', len(todo), 'requests', {name: len(keys) for name, keys, *_ in jobs}, flush=True)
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
    if inputs is not None and not raw_only:
        players.update(reusable_players(output, inputs, raw, expected, player_keys))
        print('Award player metrics reused', len(players), 'of', len(player_keys), flush=True)
        from refresh_stats import count
        for _ in players:
            count('Award player requests avoided')
        for attempt in range(rounds):
            pending = [key for key in player_keys if key not in players]
            if not pending:
                break
            run_tasks(pending, partial(fetch_player, client, expected), players, errors, 'player', workers)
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
                  expected_metrics=len(career_metrics(expected)), failed_requests=len(errors), failures=[
                      dict(category=category, key=task, error=error)
                      for (category, task), error in sorted(errors.items())])
    if inputs is not None and not errors and not missing_stints:
        report['team_inputs'] = inputs
    (output / 'manifest.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k not in ('failures', 'team_inputs')}), flush=True)
    if errors or missing_stints:
        raise SystemExit(1)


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
