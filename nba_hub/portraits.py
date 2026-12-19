"""Offline NBA player badges. IDs are canonical, never derived from names."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "assets" / "portraits"
STYLES = ("real", "anime", "none")


def portrait_path(player_id, style="real", folder=None):
    """Resolve an ID in the selected asset set or an explicit flat directory."""
    if style not in STYLES:
        raise ValueError(f"Unknown portrait style: {style!r}")
    if style == "none":
        return None
    key = str(player_id)
    if not key.isascii() or not key.isdecimal() or int(key) <= 0:
        return None
    path = (Path(folder) if folder is not None else ROOT / style) / f"{int(key)}.png"
    if style == "anime" and path.with_suffix(".webp").is_file():
        return path.with_suffix(".webp")
    return path if path.is_file() else None


def load_portrait(player_id, style="real", folder=None, size=120):
    """Return a square RGBA circular badge or None for text-only rendering."""
    path = portrait_path(player_id, style, folder)
    if path is None:
        return None
    from PIL import Image, ImageDraw, ImageOps

    try:
        with Image.open(path) as image:
            face = ImageOps.fit(
                image.convert("RGBA"), (size, size), Image.Resampling.LANCZOS
            )
    except (OSError, Image.DecompressionBombError):
        return None
    badge = Image.new("RGBA", face.size, "#e0edf4")
    badge.alpha_composite(face)
    mask = Image.new("L", (size * 4, size * 4))
    ImageDraw.Draw(mask).ellipse((0, 0, size * 4 - 1, size * 4 - 1), fill=255)
    badge.putalpha(mask.resize(face.size, Image.Resampling.LANCZOS))
    return badge
