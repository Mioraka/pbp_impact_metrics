import csv
import hashlib
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from nba_hub.portraits import ROOT, STYLES, load_portrait, portrait_path


class PortraitTests(TestCase):
    def test_index(self):
        with (ROOT / "index.csv").open(encoding="utf-8") as stream:
            rows = list(csv.DictReader(stream))
        ids = {r["nba_player_id"] for r in rows}
        self.assertEqual(len(rows), len(ids))
        with (ROOT.parents[1] / "data/award_history.csv").open(encoding="utf-8") as f:
            mvps = {
                r["NBA_ID"]
                for r in csv.DictReader(f)
                if r["Award"] == "MVP" and 1980 <= int(r["season"]) <= 2026
            }
        self.assertLessEqual(
            mvps | {"1641705", "1629029"},
            {r["nba_player_id"] for r in rows if r["anime"] and r["real"]},
        )
        for style in STYLES[:2]:
            files = {ROOT / r[style]: r for r in rows if r[style]}
            if not (ROOT / style).exists():
                continue
            active = {p.stem: p for p in (ROOT / style).glob("*.png")}
            if style == "anime":
                active.update({p.stem: p for p in (ROOT / style).glob("*.webp")})
            self.assertEqual(set(files), set(active.values()))
            for path, row in files.items():
                self.assertEqual(path, portrait_path(row["nba_player_id"], style))
                self.assertEqual(
                    hashlib.sha256(path.read_bytes()).hexdigest(),
                    row[style + "_sha256"],
                )

    def test_webp_priority(self):
        with TemporaryDirectory() as tmp:
            png = Path(tmp) / "23.png"
            png.touch()
            self.assertEqual(portrait_path(23, "anime", tmp), png)
            webp = png.with_suffix(".webp")
            webp.touch()
            self.assertEqual(portrait_path(23, "anime", tmp), webp)
            self.assertEqual(portrait_path(23, "real", tmp), png)
            png.unlink()
            self.assertEqual(portrait_path(23, "anime", tmp), webp)

    def test_fallback(self):
        for key in ("../2544", None, -1, 0, "absent"):
            self.assertIsNone(load_portrait(key))
        self.assertIsNone(load_portrait(2544, "none"))
        with self.assertRaises(ValueError):
            portrait_path(2544, "invalid")

    @skipUnless(find_spec("PIL"), "requires Pillow")
    def test_custom(self):
        from PIL import Image

        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "2544.png"
            p.write_bytes(b"broken")
            self.assertIsNone(load_portrait(2544, folder=tmp))
            Image.new("RGB", (52, 32), "red").save(p)
            for style in STYLES[:2]:
                face = load_portrait("2544", style, tmp, 40)
                self.assertEqual(face.size, (40, 40))
                self.assertEqual(face.getpixel((0, 0))[3], 0)
                self.assertEqual(face.getpixel((20, 20)), (255, 0, 0, 255))
            self.assertIsNone(load_portrait(2544, "none", tmp))
            self.assertIsNone(load_portrait(893, "anime", tmp))

    @skipUnless(find_spec("matplotlib"), "requires chart dependencies")
    def test_render(self):
        import pandas as pd
        from PIL import Image

        from nba_hub.pressure_charts import board, distribution

        with TemporaryDirectory() as tmp:
            Image.new("RGB", (64, 64), "orange").save(Path(tmp) / "2544.png")
            frame = pd.DataFrame(
                [
                    {
                        "player_id": i,
                        "player": str(i),
                        "points": 8,
                        "possessions": 10,
                        "games": 1,
                        "band": 1,
                        "lo": 0,
                        "hi": 0,
                        "selected": True,
                        "minimum": 1,
                        "rank": j,
                        "pp75": 60,
                        "pp75_change_pct": 1,
                        "ts_pct": 50,
                        "team_win_pct": 50,
                    }
                    for j, i in enumerate((2544, 893), 1)
                ]
            )
            for render in (board, distribution):
                for style in STYLES:
                    output = Path(tmp) / f"{style}.png"
                    render(frame, output, "Test", False, tmp, style)
                    with Image.open(output) as im:
                        self.assertEqual(
                            bytes((255, 165, 0, 255)) in im.tobytes(), style != "none"
                        )
