"""Run locally with nbastats.parquet and 2025.parquet. Requires duckdb."""
import duckdb
from event_counts import FIELDS, import_cdn
import pandas as pd
from pathlib import Path
import sys

root = Path('data')
con = duckdb.connect()
con.execute("set threads=3; set memory_limit='3GB'")
# Preserve feed order except when a delayed board precedes the next play by event ID.
con.execute("""
create temp table plays as
select game_id::int g, period,eventnum, row_number() over () seq, eventmsgtype k,
eventmsgactiontype a,player1_id p, coalesce(player1_team_id,player1_id)::bigint t,
player3_id blocker, player3_team_id defense
from 'nbastats.parquet' where _season between 2000 and 2024
and eventmsgtype in (1,2,3,4,5,6,7,10,13);
create temp table blocked as
with ordered as (select *,lead(k) over w nk,lead(if(k=10,defense,t)) over w rawboard,
lead(eventnum) over w nextid,lead(eventnum,2) over w laterid,lead(k,2) over w laterkind,lead(t,2) over w laterteam
from plays window w as (partition by g,period order by seq)), repaired as (select *,
if(nk in (1,2,5) and laterkind=4 and eventnum<laterid and laterid<nextid,4,nk) nextkind,
if(nk in (1,2,5) and laterkind=4 and eventnum<laterid and laterid<nextid,laterteam,rawboard) board from ordered)
select g,blocker p,count(*) blocks,
countif(nextkind in (4,10) and board=defense) BLK_REC,
countif(nextkind is null or nextkind not in (4,10) or defense is null or board is null
or board not in (t,defense)) as unresolved
from repaired where k=2 and blocker>0 group by all;
""")
events=con.sql("""
with fouls as (
select g,p,countif(k=6 and a in (2,29)) SHOOT_FOUL,
countif(k=6 and a in (4,26)) OFF_FOUL,
countif(k=5 and a=4) TRAVEL,countif(k=6 and a=17) DEF_3SEC
from plays where (k=6 and a in (2,29,4,26,17)) or (k=5 and a=4)
group by all)
select * from fouls full join blocked using(g,p)
""").df()
recent=import_cdn('2025.parquet')
records=[dict(g=int(g),p=int(p),**counts) for g,rows in recent.items() for p,counts in rows.items()]
ev=pd.concat([events,pd.DataFrame(records).rename(columns={'unknown':'unresolved'})],ignore_index=True).fillna(0)
covered=set(con.sql('select distinct g from plays').df().g)|set(map(int,recent))
cols=['season','season_type','player_id','team_id']
logs=pd.read_parquet(root/'nba_player_game_logs.parquet',columns=cols+['game_id','blk','min'])
logs=logs[(logs['min']>0)&(logs.season>='2000-01')&((logs.season<'2025-26')|((logs.season=='2025-26')&(logs.season_type=='Regular Season')))].copy()
logs['g']=logs.game_id.astype(int)
logs=logs.merge(ev,left_on=['g','player_id'],right_on=['g','p'],how='left',validate='1:1')
logs[FIELDS+['blocks','unresolved']]=logs[FIELDS+['blocks','unresolved']].fillna(0)
for stat in FIELDS:
    missing=~logs.g.isin(covered)
    if stat=='BLK_REC':
        logs['resolved'] = logs.blocks - logs.unresolved
        continue
    else:
        team=ev.loc[(ev.p.abs()>10000000)&ev[stat].gt(0)]
        missing |= pd.MultiIndex.from_frame(logs[['g','team_id']]).isin(list(zip(team.g,team.p.abs())))
    logs.loc[missing,stat]=float('nan')
group=logs.groupby(cols)
counts=group[FIELDS].sum().where(group[FIELDS].count().eq(group.size(),axis=0)).astype('Int64')
counts['GP']=group.size()
counts['official']=group.blk.sum().astype(int)
counts['complete']=logs.resolved.eq(logs.blk).groupby([logs[c] for c in cols]).all().astype(int)
counts['resolved']=group.resolved.sum().astype(int)
counts=counts.reset_index()
counts.columns=['Season','SeasonType','Player_id','Team_id',*FIELDS,'GP','official','complete','resolved']
counts.loc[counts.Season=='2000-01','DEF_3SEC']=pd.NA
print(counts.count(),counts.loc[(counts.Player_id==1641705)&(counts.Season=='2025-26')].to_string())
counts.to_csv(root/'rim/historical-events.csv',index=False)
