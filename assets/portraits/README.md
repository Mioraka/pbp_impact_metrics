# NBA player portraits

For generation and revisions, start with the [anime headshot guide](ANIME.md)
and [approved visual catalogue](GALLERY.md). For coverage, use [index.csv](index.csv).
It records NBA IDs, relative paths, SHA-256 checksums and original photo URLs.
Blank cells indicate missing assets for that style. The two sets can differ.

## Offline use

Keep this directory under the repository root. If supplied separately, extract
the portrait pack at the root so the paths below exist. Install the chart
dependencies from requirements-possessions.txt. Run from the repository root.

```python
from nba_hub.portraits import load_portrait

badge = load_portrait(2544, style="anime", size=120)
if badge is not None:
    badge.save("lebron-badge.png")
```

With [pressure analysis](../../docs/pressure.md), use these switches with an
existing query. They affect the leaderboard and individual distribution legends.
Aggregate lines have no player identity and keep their ordinary legend.

| Option | Behavior |
| --- | --- |
| `--portrait-style real` | Default. Reads `real/<NBA_ID>.png` |
| `--portrait-style anime` | Prefers `anime/<NBA_ID>.webp`, then `anime/<NBA_ID>.png` |
| `--portrait-style none` | Skips all image reads |
| `--portraits DIRECTORY` | Overrides either image folder with a flat directory of ID-named portraits |

Custom folders take priority and do not fall through to another source. Missing
or unreadable files leave labels in place. No downloads occur. Replays use the
saved style. Legacy settings use their custom folder or text-only rendering.

## Provenance and maintenance

Original NBA CDN photos retain their original bytes. The collection combines early
color-restored artwork and individually generated or revised anime portraits. The loader applies the circular
mask at render time. The source URLs can change, so use the hashes for exact
verification. Third-party photographs retain their original rights.

For new and revised anime portraits, publish only a 512 × 512 WebP in `assets/portraits/anime/<NBA_ID>.webp`. Preserve all existing PNGs unchanged. Update the index path, SHA-256 and gallery links together. The automated anime_512 previews only reflect legacy PNGs and may show outdated designs.
Real photos remain PNGs. Run
`python -m unittest discover -s tests -p test_portraits.py` to validate installed sets.
