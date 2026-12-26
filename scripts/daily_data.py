"""Publish only successful datasets, recording failures in the freshness report."""
from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory
from threading import Lock
from time import monotonic
import refresh_stats
import hashlib
import json
import os
import subprocess
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

import canonical_master as canonical
import fantasy_rankings
import staged_feeds
from current_volume import RAW, STATUS, refresh_league
from coverage_refresh import DATA, CAREERS, current
from refresh_current_season import TRACKED_OUTPUTS, current_season, refresh
from refresh_shotdetail import main as shots

LOG = DATA / 'nba_player_game_logs.parquet'
ZONES = DATA / 'nba-shotdetail-player-season-shot-zones.csv'
REPORT = DATA / 'freshness.json'

# Each provider runs in dependency order. Independent siblings still publish on failure.
DEPENDENCIES = {
    'game_logs': (),
    'shotdetail': ('game_logs',),
    'master': (),
    'fantasy_rankings': ('game_logs',),
    'league_volume': ('master',),
    'award_careers': ('master', 'game_logs'),
    'rim_events': ('award_careers',),
    'canonical_master': ('rim_events',),
}


def start_step(states, name, attempt):
    state = states.setdefault(name, {})
    blocked = [key for key in DEPENDENCIES[name] if states.get(key, {}).get('status') != 'success']
    if blocked:
        state.update(run=attempt, status='skipped', reason='Unavailable: ' + ', '.join(blocked))
        state.pop('error', None)
        return False
    if attempt != '-' and state.get('run') == attempt and state.get('status') == 'success':
        print('Reusing successful output', name)
        return False
    state.pop('reason', None)
    state.update(run=attempt, attempted_at=stamp(), status='failed')
    return True


_index_lock = Lock()


def git(*args):
    with _index_lock:
        subprocess.run(['git', *args], check=True)


def stamp():
    return datetime.now(timezone.utc).isoformat()


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def snapshot():
    logs = pd.read_parquet(LOG, columns=['game_date','game_id'])
    zones = pd.read_csv(ZONES, usecols=['season'])
    awards = pd.read_csv(DATA / 'award_history.csv', usecols=['season'])
    master = json.loads((DATA / 'run_manifest.json').read_text())
    archive = json.loads((CAREERS / 'manifest.json').read_text())
    play = pd.read_csv(DATA / 'nba_player_playtypes.csv.gz', usecols=[0])
    return dict(game_logs=dict(through=str(logs.game_date.max()), games=logs.game_id.nunique(),
                               rows=len(logs), sha256=digest(LOG)),
                shotdetail=dict(season=zones.season.max(), rows=len(zones), sha256=digest(ZONES)),
                master=dict(season=master['refreshed_season'], rows=master['master_rows'],
                            published_input_time=master['finished_at_utc']),
                tracked_volume=master['volume_join'], league_volume=json.loads(
                    Path('state/league_volume/status.json').read_text()),
                award_careers=dict(seasons=len(archive), season=max(m['season'] for m in archive),
                                   completed_stints=sum(m['completed_stints'] for m in archive),
                                   raw_partitions=len(list(CAREERS.glob('*/raw_volume.parquet')))),
                award_history=dict(rows=len(awards),
                                   through=int(awards.season.max())),
                playtypes=dict(rows=len(play), sha256=digest(DATA / 'nba_player_playtypes.csv.gz')),
                espn_pbp=dict(status='disabled'))


def daily(cache):
    started = monotonic()
    states, durations = {}, {}
    with TemporaryDirectory() as folder:
        path = Path(folder) / 'events'
        path.touch()
        old = os.environ.get('DAILY_EVENT_LOG')
        os.environ['DAILY_EVENT_LOG'] = str(path)
        try:
            _daily(cache, states, durations)
        finally:
            if old is None:
                del os.environ['DAILY_EVENT_LOG']
            else:
                os.environ['DAILY_EVENT_LOG'] = old
            refresh_stats.summary(path, durations, states, started)


def _daily(cache, states, durations):
    season = current_season()
    report = json.loads(REPORT.read_text()) if REPORT.exists() else {}
    states.update(report.get('refresh', {}))
    report['refresh'] = states
    failures = []
    attempt = os.getenv('GITHUB_RUN_ID', '') + '-' + os.getenv('GITHUB_RUN_ATTEMPT', '')
    os.environ.setdefault('NBA_LIVE_FALLBACK','1')
    os.environ.setdefault('NBA_FAST_FALLBACK', '1')

    def run(name, action, paths):
        if not start_step(states, name, attempt):
            return
        state = states[name]
        started = monotonic()
        print(f"Starting {name}", flush=True)
        try:
            result = action()
            extra = result if name == 'shotdetail' and result else []
            if name == 'shotdetail':
                state['event_partitions'] = [str(path.relative_to(DATA)) for path in extra]
            if name == 'game_logs':
                games = pd.read_parquet(LOG, filters=[('season','=',season)],
                                        columns=['team_off_rating','game_id'])
                state['pending_official_ratings'] = sorted(games.loc[games.team_off_rating.isna(),'game_id'].unique())
            if name == 'shotdetail':
                state['provisional_games'] = []
                for file in extra:
                    frame = pd.read_parquet(file)
                    if 'SOURCE' in frame:
                        state['provisional_games'].extend(sorted(frame.loc[frame.SOURCE.eq('nba_cdn'),'GAME_ID'].unique()))
            git('add','-f','--', *paths, *extra)
        except (Exception, SystemExit) as exc:
            traceback.print_exc()
            failures.append(name)
            state['error'] = str(exc)[:300]
            # Limit restoration to the failed step in the clean Actions checkout.
            git('restore','--worktree','--', *paths)
        else:
            state.update(status='success', last_success=stamp())
            state.pop('error', None)
            state.pop('reason', None)
        finally:
            durations[name] = monotonic() - started
            print(f"{name} {state['status']} in {durations[name]:.1f}s", flush=True)

    staged = os.getenv('STAGED_INPUT')
    if staged:
        info = staged_feeds.unpack(Path(staged), cache, LOG)

    def nba():
        if staged:
            run('game_logs', lambda: staged_feeds.games(LOG, info), [LOG])
            run('shotdetail', lambda: staged_feeds.zones(LOG, season), [ZONES])
        else:
            run('game_logs', lambda: subprocess.run(
                [sys.executable, 'scripts/pull_player_game_logs.py', '--incremental'], check=True), [LOG])
            run('shotdetail', shots, [ZONES])
        run('fantasy_rankings', lambda: fantasy_rankings.refresh(LOG, season, fantasy_rankings.OUTPUT),
            [fantasy_rankings.OUTPUT])

    # One lane per provider. Only the main thread runs PBPStats collectors.
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(nba)
        master = states.get('master', {})
        if (not staged or master.get('status') != 'success'
                or master.get('last_success', '')[:10] != stamp()[:10]):
            run('master', lambda: refresh(DATA, season, cache), [DATA / name for name in TRACKED_OUTPUTS])
        run('league_volume', lambda: refresh_league(season, cache), [RAW, STATUS])
        pending.result()
    run('award_careers', lambda: current(cache), [CAREERS, DATA/'career_backfill/career_stints.csv.gz'])
    run('rim_events', lambda: subprocess.run(
        [sys.executable, 'scripts/refresh_rim.py'], check=True),
        [DATA/'rim/live-cdn.json', DATA/'rim/counts-live.json'])
    run('canonical_master', canonical.build, [canonical.OUTPUT, canonical.INDEX])
    report.update(checked_at=stamp(), datasets=snapshot())
    if canonical.INDEX.exists():
        report['datasets']['canonical_master'] = json.loads(canonical.INDEX.read_text())
    REPORT.write_text(json.dumps(report, indent=2, default=str)+'\n')
    git('add','-f',REPORT)
    if failures:
        raise SystemExit('Failed refreshes: '+', '.join(failures))


if __name__ == '__main__':
    root = Path('.cache/daily') / stamp()[:10]
    os.environ['NBA_CACHE'] = str(root/'nba')
    os.environ.setdefault('PBP_INTERVAL','3')
    daily(root/'pbp')

