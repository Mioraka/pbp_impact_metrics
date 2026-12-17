"""Extract game-level defensive goaltending from the two local NBA archives."""
import duckdb
import gzip
import base64
from pathlib import Path

sql = """
with events as (
select game_id::int g, case when eventmsgtype=7 and eventmsgactiontype=2
 then if(player1_team_id is null,-player1_id,player1_id) else 0 end p
from 'nbastats.parquet' where _season between 2000 and 2024
union all
select gameId::int, case when actionType='violation' and subType='defensive goaltending'
 then personId else 0 end from '2025.parquet' where _season=2025 and _season_type='rg'
)
select g, string_agg(nullif(p,0)::varchar, ',' order by p)
from events group by g order by g
"""
rows = duckdb.sql(sql).fetchall()
data = ''.join(f'{g}:{players or ""}\n' for g, players in rows)
Path('dgt.txt').write_bytes(base64.encodebytes(gzip.compress(data.encode(),mtime=0)))
