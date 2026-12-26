"""Build one validated PBPStats analytical table, streaming by season."""
import json
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from rim_rates import totals, rates
from models.contracts import STINT_KEY as KEY, VOLUME_COLUMNS, VOLUME_STATS as STATS
from models.impact import STATUS_FIELDS, career_metrics
from build_advanced_master import read_metric_definitions

DATA = Path('data')
OUTPUT = DATA / 'player_league_master.parquet'
INDEX = DATA / 'canonical_master.json'
ROW = KEY + ['metrics','Court Status']
FLAGS = {'All-Star':'ALL_STAR','All-NBA':'ALL_NBA','All-Defensive':'ALL_DEF','MVP':'MVP'}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def awards(tracked):
    a = pd.read_csv(DATA/'award_history.csv').dropna(subset=['NBA_ID'])
    a['Player_id'] = a.NBA_ID.astype(int)
    a['year'] = a.season.astype(int)
    table = pd.crosstab([a.Player_id,a.year],a.Award).clip(upper=1).rename(columns=FLAGS)
    dpoy = tracked.groupby(['Player_id','SEASON_YEAR']).DPOY.max().dropna()
    dpoy.index.names = ['Player_id','year']
    return table.join(dpoy, how='outer').reset_index(), int(a.year.max())


def volume(raw):
    require(set(raw.Stat) == set(STATS) and not raw.duplicated(KEY+['Stat']).any(),
            'Duplicate or unexpected volume stats')
    result = raw.pivot(index=KEY, columns='Stat', values=['On','Off']).astype(float)
    require(result.notna().all().all(), 'Incomplete volume')
    result.columns = [stat+'_'+side for side,stat in result.columns]
    minutes = raw.loc[raw.Stat.eq('FGA')].set_index(KEY)[['MinutesOn','MinutesOff']]
    return result.join(minutes).reset_index()


def build():
    root = DATA/'award_career_metrics'
    tracked = pd.read_csv(DATA/'player_league_master.csv', low_memory=False)
    require(not tracked.groupby(ROW).PlayerValue.nunique(dropna=False).gt(1).any(),
            'Conflicting tracked duplicates')
    flags, through = awards(tracked)
    tracked = tracked.drop_duplicates(ROW)
    counts = pd.read_csv(DATA/'player_on_off_volume.csv')
    cols = {prefix+'_'+side.upper():stat+'_'+side for stat,prefix in VOLUME_COLUMNS.items()
            for side in ('On','Off')}
    cols.update(MIN_ON='MinutesOn',MIN_OFF='MinutesOff')
    counts = counts[KEY+list(cols)].drop_duplicates().rename(columns=cols).set_index(KEY).astype(float)
    require(counts.index.equals(counts.index.unique()) and counts.notna().all().all()
            and tracked.set_index(KEY).index.isin(counts.index).all(),'Missing or conflicting tracked raw counts')
    stints = pd.read_csv(DATA/'career_backfill/career_stints.csv.gz')
    stints = stints.loc[stints.Season.ge('2000-01'), KEY+['NBAName','Team','Games','BoxScoreMinutes']]
    stints = stints.rename(columns={'NBAName':'PLAYER_NAME'})
    require(not stints.duplicated(KEY).any(), 'Duplicate career stints')
    stints['year'] = stints.Season.str[:4].astype(int)+1
    stints = stints.merge(flags, on=['Player_id','year'], how='left', validate='m:1')
    for flag in FLAGS.values():
        stints.loc[stints.year.le(through),flag] = stints.loc[stints.year.le(through),flag].fillna(0)
    known = stints.year.isin(flags.loc[flags.DPOY.eq(1),'year'])
    stints.loc[known,'DPOY'] = stints.loc[known,'DPOY'].fillna(0)
    for flag in [*FLAGS.values(),'DPOY']:
        stints[flag] = stints[flag].astype('Int8')
    stints['SEASON_YEAR'] = stints.pop('year')
    require(tracked.set_index(KEY).index.isin(stints.set_index(KEY).index).all(),
            'Tracked stint missing from career inputs')
    stints = stints.merge(totals(stints, DATA), on=KEY, how='left', validate='1:1')
    temp = OUTPUT.with_suffix('.tmp')
    definitions = read_metric_definitions(DATA / 'metric_definitions.csv')
    expected_metrics = career_metrics(row['metrics'] for row in definitions)
    rows_per_stint = len(expected_metrics) * len(STATUS_FIELDS)
    manifest = []
    writer = None
    try:
        for season, meta in stints.groupby('Season'):
            path = root/season
            frame = pd.read_parquet(path/'player_on_off.parquet').rename(columns={
                'Metric':'metrics','Value':'PlayerValue','CourtStatus':'Court Status'})
            require(not frame.duplicated(ROW).any() and set(frame.metrics)==expected_metrics
                    and set(frame['Court Status'])==set(STATUS_FIELDS)
                    and frame.groupby(KEY).size().eq(rows_per_stint).all(), f'Invalid metrics {season}')
            raw = volume(pd.read_parquet(path/'raw_volume.parquet'))
            raw = raw.set_index(KEY).astype(float)
            raw.update(counts)
            raw = raw.reset_index()
            expected = set(map(tuple,meta[KEY].values))
            require(expected == set(map(tuple,raw[KEY].values)) == set(map(tuple,frame[KEY].values)),
                    f'Stint mismatch {season}')
            legacy = tracked.loc[tracked.Season.eq(season),ROW+['PlayerValue','source_row']]
            frame = frame.merge(legacy.rename(columns={'PlayerValue':'tracked_value'}),
                                on=ROW,how='left',validate='1:1')
            require(frame.source_row.count()==len(legacy), f'Missing tracked metrics {season}')
            frame['source_row'] = frame.source_row.astype('Int64')
            frame['PlayerValue'] = frame.pop('tracked_value').combine_first(frame.PlayerValue)
            frame['PlayerMinusLeague'] = (frame.PlayerValue-frame.LeagueAverage).where(frame['Court Status'].ne('On-Off'))
            frame['PlayerMinusTeam'] = (frame.PlayerValue-frame.TeamAverage).where(frame['Court Status'].ne('On-Off'))
            frame = frame.merge(rates(meta.merge(raw,on=KEY,validate='1:1')), on=KEY,validate='m:1')
            frame['Tracked'] = frame.source_row.notna().groupby([frame[k] for k in KEY]).transform('any')
            frame = frame.sort_values(ROW).reset_index(drop=True)
            table = pa.Table.from_pandas(frame,preserve_index=False)
            if writer is None:
                writer = pq.ParquetWriter(temp,table.schema,compression='zstd')
            writer.write_table(table)
            manifest.append(dict(season=season,stints=len(meta),playoffs=int(meta.SeasonType.eq('Playoffs').sum()),
                                 rows=len(frame),tracked_rows=len(legacy)))
    finally:
        if writer is not None:
            writer.close()
    result = dict(players=int(stints.Player_id.nunique()), stints=len(stints), rows=len(stints)*rows_per_stint,
                  tracked_stints=len(tracked.drop_duplicates(KEY)), metrics=len(expected_metrics), seasons=manifest)
    require(pq.read_metadata(temp).num_rows==result['rows'], 'Readback count mismatch')
    rate_columns = ["BLK/100","DGT/100","PF","SHOOT_FOUL","OFF_FOUL","TRAVEL","DEF_3SEC","BLK_REC","PF/100","SHOOT_FOUL/100","OFF_FOUL/100","TRAVEL/100","DEF_3SEC/100","BLK_REC/100","BLK_REC%"]
    check = pq.read_table(temp, columns=KEY + ['Tracked', *rate_columns],
                          filters=[('Court Status','=','On'),('metrics','=','Minutes')]).to_pandas()
    require(len(check)==len(stints) and not check.duplicated(KEY).any()
            and int(check.Tracked.sum())==result['tracked_stints'], 'Readback cohort mismatch')
    result['playoff_stints'] = sum(entry['playoffs'] for entry in manifest)
    result['regular_stints'] = len(stints)-result['playoff_stints']
    result['rate_coverage'] = {k:int(v) for k,v in check[rate_columns].count().items()}
    result['bytes'] = temp.stat().st_size
    temp.replace(OUTPUT)
    INDEX.write_text(json.dumps(result,indent=2)+'\n')
    print('Canonical master', {k:v for k,v in result.items() if k!='seasons'},OUTPUT.stat().st_size)


if __name__=='__main__':
    build()
