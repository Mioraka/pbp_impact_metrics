import contextlib
import csv
import gzip
import io
from pathlib import Path
import re
from unittest import TestCase

import pyarrow.parquet as pq

from nba_hub.research import TABLES, rates, impact


class ResearchTests(TestCase):
    def test_catalog_contracts(self):
        covered = set()
        for name, entry in TABLES.items():
            with self.subTest(table=name):
                self.assertTrue(entry["grain"] and entry["refresh"] and entry["coverage"])
                self.assertTrue(set(entry["key"] or []) <= set(entry["columns"]))
                if "schema_ref" in entry:
                    self.assertTrue(Path(entry["schema_ref"]).is_file())
                if entry["storage"] != "git":
                    continue
                paths = list(Path().glob(entry["path"]))
                if name != "career_missing_stints":
                    self.assertTrue(paths)
                for path in paths:
                    covered.add(path)
                    if path.suffix == ".parquet":
                        columns = pq.ParquetFile(path).schema_arrow.names
                    elif path.suffix in (".csv", ".gz"):
                        opener = gzip.open if path.suffix == ".gz" else open
                        with opener(path, "rt", encoding="utf-8-sig") as reader:
                            columns = next(csv.reader(reader))
                    else:
                        continue
                    expected = entry["columns"]
                    if "api_columns" in entry:
                        self.assertTrue(set(expected) <= set(entry["api_columns"]))
                        if "team_id" in columns:
                            expected = entry["api_columns"]
                    self.assertEqual(columns, expected, str(path))
        for path in Path("data").rglob("*"):
            if "hub" not in path.parts and path.name.endswith((".csv",".csv.gz",".parquet")):
                self.assertIn(path, covered)

    def test_recipes(self):
        blocks = re.findall(r"```python\n(.*?)```", Path("QUERY_RECIPES.md").read_text(), re.S)
        self.assertEqual(len(blocks), 7)
        for code in blocks:
            with self.subTest(recipe=code[:80]), contextlib.redirect_stdout(io.StringIO()):
                if "close_scoring" in code and not Path("data/hub/possessions/2023.parquet").exists():
                    with self.assertRaisesRegex(FileNotFoundError, "Missing local possession"):
                        exec(code, {})
                else:
                    exec(code, {})

    def test_reference_season(self):
        x = rates("2023-24").loc[2544]
        self.assertEqual((x.gp, x.pts), (71, 1822))
        self.assertAlmostEqual(x.ts, 1822 / (2 * (1269 + .44 * 404)))
        y = impact("2023-24").loc[(2544, 1610612747)]
        self.assertAlmostEqual(y.net_swing, 9.591, places=2)
