from tempfile import TemporaryDirectory
from pathlib import Path
from unittest import TestCase

import pyarrow as pa
import pyarrow.parquet as pq

from nba_hub.archive import batches, inspect, summary


class LocalArchive(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.parquet"
        pq.write_table(pa.table(dict(_season=[1996,1996,1996,1997],
                                     _season_type=["rg","po","rg","rg"],
                                     GAME_ID=[29600001,49600001,29600001,29700001],
                                     SHOT_MADE_FLAG=[1,1,0,1], EVENTMSGTYPE=[1,1,2,1])),
                       self.path, row_group_size=2)

    def test_projection(self):
        self.assertEqual(inspect(self.path)["rows"], 4)
        rows = list(batches(self.path, "nbastats", 1996, "po", ["EVENTMSGTYPE"]))
        self.assertEqual(rows[0].to_pylist(), [dict(season="1996-97", season_type="Playoffs",
                                                     game_id="0049600001", EVENTMSGTYPE=1)])
        self.assertEqual(summary(self.path,"nbastats",1996,"rg")["games_represented"], 1)
        self.assertEqual(summary(self.path,"shotdetail",1996,"rg")["fg_pct"], .5)

    def test_reject_remote_and_missing(self):
        for path in ["https://example.invalid/a.parquet","hf://datasets/example/a.parquet",
                     "s3://example/a.parquet", "//server/share/a.parquet"]:
            with self.assertRaisesRegex(ValueError, "Only local"):
                inspect(path)
        with self.assertRaisesRegex(ValueError, "Missing fields"):
            list(batches(self.path, "nbastats", 1996, "rg"))
        with self.assertRaisesRegex(ValueError, "No matching"):
            summary(self.path, "nbastats", 2001, "rg")

    def test_all_feeds(self):
        from nba_hub.archive import DATASETS, resolve
        from nba_hub.archive_match import audit
        root = Path(self.path).parent
        logs = root / "logs.parquet"
        pq.write_table(pa.table(dict(season=["1996-97"],season_type=["Regular Season"],
                                     game_id=["0029600001"],player_id=[23],team_id=[1],
                                     player_name=["Jordan"])), logs)
        for kind, spec in DATASETS.items():
            game = {"pbpstats":"GAMEID", "nbastatsv3":"gameId","cdnnba":"gameId"}.get(kind,"GAME_ID")
            fields = {f:[1,1] for f in spec["fields"]}
            fields.update({a[0]:[23,None] for a in spec["roles"].values()})
            data = pa.table({**fields,game:[29600001]*2,"_season":[1996]*2,"_season_type":["rg"]*2})
            dest = root / "merged" / (kind+".parquet")
            dest.parent.mkdir(exist_ok=True)
            pq.write_table(data,dest)
            self.assertEqual(sum(len(b) for b in batches(root,kind,1996,"rg")),2)
            self.assertEqual(audit(root,kind,1996,"rg",logs,"game")["matched"],2)
            for role in spec["roles"]:
                self.assertEqual(audit(root,kind,1996,"rg",logs,role)["unmatched"],1)
            part = root / "per_season" / kind / "po_1996.parquet"
            part.parent.mkdir(parents=True)
            pq.write_table(data,part)
            self.assertEqual(resolve(root,kind,1996,"po"),str(part))
            self.assertEqual(resolve(root,kind,1996,"rg"),str(dest))

    def test_link_rejects_duplicates(self):
        import pandas as pd
        from nba_hub.archive_match import link
        rows = pd.DataFrame({"id":[1,1]})
        with self.assertRaises(ValueError):
            link(rows,rows,["id"])

    def test_shards(self):
        import json
        from nba_hub.shot_shards import shots, aggregates
        root = Path(self.path).parent
        spec = dict(version=2,fields=["s","po","g","m"],lookup_tables={"g":"game_codes"})
        (root/"format.json").write_text(json.dumps(spec))
        shard = root/"players"/"0"/"23.json"
        shard.parent.mkdir(parents=True)
        shard.write_text(json.dumps(dict(s=[1996],po=[0],g=[0],m=[1],game_codes=[29600001])))
        self.assertEqual(next(shots(root,23,1996,"rg"))["game_id"],"0029600001")
        (root/"aggregates.csv").write_text("id,count\n23,1\n")
        self.assertEqual(next(aggregates(root))["count"],"1")
