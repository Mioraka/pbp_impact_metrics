"""Publish only successful datasets, recording failures in the freshness report."""
import hashlib
import os
import staged_feeds
import json
import subprocess
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path


import pandas as pd

import canonical_master as canonical
import fantasy_rankings
from current_volume import RAW, STATUS, refresh_league
from coverage_refresh import DATA, CAREERS, current
from refresh_current_season import current_season, refresh
from refresh_shotdetail import main as shots

LOG = DATA / 'nba_player_game_logs.parquet'
ZONES = DATA / 'nba-shotdetail-player-season-shot-zones.csv'
REPORT = DATA / 'freshness.json'


def git(*args):
    subprocess.run(['git', *args], check=True)


def stamp():
    return datetime.now(timezone.utc).isoformat()


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def snapshot():
    logs = pd.read_parquet(LOG, columns=['game_date','game_id'])
    zones = pd.read_csv(ZONES)
    master = json.loads((DATA / 'run_manifest.json').read_text())
    archive = json.loads((CAREERS / 'manifest.json').read_text())
    play = pd.read_csv(DATA / 'nba_player_playtypes.csv.gz')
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
                award_history=dict(rows=len(pd.read_csv(DATA / 'award_history.csv')),
                                   through=int(pd.read_csv(DATA / 'award_history.csv').season.max())),
                playtypes=dict(rows=len(play), sha256=digest(DATA / 'nba_player_playtypes.csv.gz')),
                espn_pbp=dict(status='disabled'))


def daily(cache):
    season = current_season()
    report = json.loads(REPORT.read_text()) if REPORT.exists() else {}
    states = report.setdefault('refresh', {})
    failures = []
    os.environ.setdefault('NBA_LIVE_FALLBACK','1')

    def run(name, action, paths):
        state = states.setdefault(name, {})
        attempt = os.getenv('GITHUB_RUN_ID','')+'-'+os.getenv('GITHUB_RUN_ATTEMPT','')
        if attempt != '-' and state.get('run') == attempt and state.get('status') == 'success':
            print('Reusing successful output',name)
            return
        state['run'] = attempt
        state.update(attempted_at=stamp(), status='failed')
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
        except Exception as exc:
            traceback.print_exc()
            failures.append(name)
            state['error'] = str(exc)[:300]
            # Limit restoration to the failed step in the clean Actions checkout.
            git('restore','--worktree','--', *paths)
        else:
            state.update(status='success', last_success=stamp())
            state.pop('error', None)
            state.pop('reason', None)

    def skip(name, reason):
        state = states.setdefault(name, {})
        state.update(status='skipped', reason=reason)
        state.pop('error', None)

    if os.getenv('STAGED_INPUT'):
        info = staged_feeds.unpack(Path(os.environ['STAGED_INPUT']),cache,LOG)
        run('game_logs', lambda: staged_feeds.games(LOG, info), [LOG])
        def shot_action():
            return staged_feeds.zones(LOG, season)
    else:
        run('game_logs', lambda: subprocess.run([sys.executable, 'scripts/pull_player_game_logs.py',
                                                 '--incremental'], check=True), [LOG])
        shot_action = shots
    if 'game_logs' in failures:
        skip('shotdetail', 'game logs unavailable')
        skip('rim_events', 'game logs unavailable')
    else:
        run('shotdetail', shot_action, [ZONES])
        run('rim_events', lambda: subprocess.run(
            [sys.executable, 'scripts/refresh_rim.py'], check=True),
            [DATA/'rim/live-cdn.json',DATA/'rim/counts-live.json'])
    # Recovery bundles can carry the same validated daily PBPStats checkpoints.
    # Rebuild the tracked master from them when the scheduled job missed it.
    master = states.get('master', {})
    if (not os.getenv('STAGED_INPUT') or master.get('status') != 'success'
            or master.get('last_success', '')[:10] != stamp()[:10]):
        run('master', lambda: refresh(DATA, season, cache), [DATA / name for name in (
            'player_advanced_metrics.csv', 'league_season_averages.csv', 'player_on_off_volume.csv',
            'player_league_master.csv', 'run_manifest.json', 'request_log.json')])
    if 'game_logs' in failures:
        skip('fantasy_rankings', 'game logs unavailable')
    else:
        run('fantasy_rankings', lambda: fantasy_rankings.refresh(LOG, season, fantasy_rankings.OUTPUT),
            [fantasy_rankings.OUTPUT])
    if 'master' not in failures:
        run('league_volume', lambda: refresh_league(season, cache), [RAW, STATUS])
        if 'game_logs' in failures:
            skip('award_careers', 'game logs unavailable')
        else:
            run('award_careers', lambda: current(cache), [CAREERS, DATA/'career_backfill/career_stints.csv.gz'])
    else:
        for key in ('award_careers', 'league_volume'):
            skip(key, 'master failed')
    if not {'master','award_careers','game_logs'}.intersection(failures):
        run('canonical_master', canonical.build, [canonical.OUTPUT,canonical.INDEX])
    else:
        skip('canonical_master', 'incomplete PBP inputs')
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

