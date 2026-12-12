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
