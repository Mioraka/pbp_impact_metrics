#!/usr/bin/env python3
"""Preview and publish helper for NBA anime portraits (512x512 WebP pipeline)."""

from __future__ import annotations

import argparse
import csv
import hashlib
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

REPO_ROOT = Path(__file__).resolve().parents[4]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from PIL import Image, ImageDraw, ImageOps  # noqa: E402

from nba_hub.portraits import ROOT as PORTRAIT_ROOT, load_portrait, portrait_path  # noqa: E402

INDEX_PATH = PORTRAIT_ROOT / "index.csv"
GALLERY_PATH = PORTRAIT_ROOT / "GALLERY.md"
DEFAULT_STYLE_REF = PORTRAIT_ROOT / "references" / "expression-3.webp"
TARGET_SIZE = (512, 512)
WEBP_QUALITY = 92
WEBP_METHOD = 6
GALLERY_COLUMNS = 4
GALLERY_HEADER = (
    "# Approved anime portraits\n\n"
    "See the [generation guide](ANIME.md) for the primary references. "
    "This catalogue follows [index.csv](index.csv) in numeric NBA ID order. "
    "Click a portrait to inspect the indexed portrait.\n\n"
    "| Portrait | Portrait | Portrait | Portrait |\n"
    "| --- | --- | --- | --- |\n"
)


def _read_index() -> tuple[list[str], list[dict[str, str]]]:
    with INDEX_PATH.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        fieldnames = list(reader.fieldnames or [])
        rows = list(reader)
    return fieldnames, rows


def _player_name_map() -> dict[int, str]:
    _, rows = _read_index()
    return {int(r["nba_player_id"]): r["player"] for r in rows}


def _write_index(fieldnames: list[str], rows: list[dict[str, str]]) -> None:
    rows.sort(key=lambda r: int(r["nba_player_id"]))
    with INDEX_PATH.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _rebuild_gallery(rows: list[dict[str, str]]) -> None:
    anime_rows = sorted(
        (r for r in rows if r.get("anime")),
        key=lambda r: int(r["nba_player_id"]),
    )
    cells = [
        f"[![{r['player']}]({r['anime']})]({r['anime']})<br>{r['player']} · {r['nba_player_id']}"
        for r in anime_rows
    ]
    lines = [GALLERY_HEADER.rstrip("\n")]
    for i in range(0, len(cells), GALLERY_COLUMNS):
        chunk = cells[i : i + GALLERY_COLUMNS]
        while len(chunk) < GALLERY_COLUMNS:
            chunk.append("")
        lines.append("| " + " | ".join(chunk) + " |")
    GALLERY_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _render_circular_badge(source: Path, size: int) -> Image.Image:
    with TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        ext = source.suffix.lower() if source.suffix.lower() in {".png", ".webp"} else ".png"
        staged = tmp_dir / f"1{ext}"
        if ext == source.suffix.lower():
            shutil.copyfile(source, staged)
        else:
            with Image.open(source) as im:
                im.convert("RGBA").save(staged, "PNG")
        badge = load_portrait(1, style="anime", folder=tmp_dir, size=size)
        if badge is None:
            raise RuntimeError(f"Failed to render badge from {source}")
        return badge


def _render_qa_strip(
    player_id: int,
    candidate: Path,
    original: Path | None,
    style_ref: Path | None,
    player_name: str | None = None,
    tile: int = 320,
) -> Image.Image:
    pad = 18
    header_h = 30
    badge_col_w = 172

    panels: list[tuple[str, Image.Image]] = []
    if style_ref and style_ref.is_file():
        with Image.open(style_ref) as im:
            panels.append(
                ("Style ref", ImageOps.contain(im.convert("RGBA"), (tile, tile), Image.Resampling.LANCZOS))
            )
    if original and original.is_file():
        with Image.open(original) as im:
            label = f"{player_name} ({player_id}) — Current" if player_name else f"Current ({original.name})"
            panels.append(
                (label, ImageOps.contain(im.convert("RGBA"), (tile, tile), Image.Resampling.LANCZOS))
            )
    with Image.open(candidate) as im:
        cand_w, cand_h = im.size
        cand_label = (
            f"Candidate ({cand_w}x{cand_h})"
            if original and original.is_file()
            else f"{player_name or player_id} — Candidate ({cand_w}x{cand_h})"
        )
        panels.append(
            (cand_label, ImageOps.contain(im.convert("RGBA"), (tile, tile), Image.Resampling.LANCZOS))
        )

    badge_120 = _render_circular_badge(candidate, 120)
    badge_48 = _render_circular_badge(candidate, 48)

    total_w = pad + len(panels) * (tile + pad) + badge_col_w + pad
    total_h = pad + header_h + tile + pad
    canvas = Image.new("RGBA", (total_w, total_h), "#f4f6f8")
    draw = ImageDraw.Draw(canvas)

    x = pad
    for label, img in panels:
        draw.text((x, pad + 5), label, fill="#1f2937")
        box_y = pad + header_h
        draw.rectangle((x, box_y, x + tile, box_y + tile), fill="#ffffff", outline="#d1d5db")
        ox = x + (tile - img.width) // 2
        oy = box_y + (tile - img.height) // 2
        canvas.alpha_composite(img, (ox, oy))
        x += tile + pad

    draw.text((x, pad + 5), "Badges (120 / 48)", fill="#1f2937")
    box_y = pad + header_h
    draw.rectangle((x, box_y, x + badge_col_w, box_y + tile), fill="#e0edf4", outline="#cbd5e1")
    canvas.alpha_composite(badge_120, (x + (badge_col_w - 120) // 2, box_y + 28))
    draw.text((x + 60, box_y + 156), "120 px", fill="#334155")
    canvas.alpha_composite(badge_48, (x + (badge_col_w - 48) // 2, box_y + 196))
    draw.text((x + 64, box_y + 252), "48 px", fill="#334155")
    return canvas


def cmd_batch_inputs(args: argparse.Namespace) -> int:
    names = _player_name_map()
    tile = args.tile_size
    pad = 16
    header_h = 28

    tiles: list[tuple[str, Image.Image]] = []
    if not args.no_style_ref:
        style_ref = Path(args.style_ref).resolve() if args.style_ref else DEFAULT_STYLE_REF
        if style_ref.is_file():
            with Image.open(style_ref) as im:
                tiles.append(
                    ("Style ref (expression-3)", ImageOps.contain(im.convert("RGBA"), (tile, tile), Image.Resampling.LANCZOS))
                )

    for pid in args.player_ids:
        path = portrait_path(pid, "anime")
        if path is None or not path.is_file():
            raise FileNotFoundError(f"Current anime portrait not found for player ID {pid}")
        label = f"{names.get(pid, str(pid))} · {pid}"
        with Image.open(path) as im:
            tiles.append((label, ImageOps.contain(im.convert("RGBA"), (tile, tile), Image.Resampling.LANCZOS)))

    cols = min(args.columns, len(tiles))
    rows_n = (len(tiles) + cols - 1) // cols
    cell_w = tile + pad
    cell_h = tile + header_h + pad
    canvas = Image.new("RGBA", (pad + cols * cell_w, pad + rows_n * cell_h), "#f4f6f8")
    draw = ImageDraw.Draw(canvas)

    for idx, (label, img) in enumerate(tiles):
        r, c = divmod(idx, cols)
        x = pad + c * cell_w
        y = pad + r * cell_h
        draw.text((x, y + 4), label, fill="#1f2937")
        box_y = y + header_h
        draw.rectangle((x, box_y, x + tile, box_y + tile), fill="#ffffff", outline="#d1d5db")
        canvas.alpha_composite(img, (x + (tile - img.width) // 2, box_y + (tile - img.height) // 2))

    out_path = Path(args.out).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(out_path, "PNG")
    print(f"Wrote batch input sheet ({len(tiles)} tiles): {out_path}")
    return 0


def cmd_preview(args: argparse.Namespace) -> int:
    candidate = Path(args.candidate).resolve()
    if not candidate.is_file():
        raise FileNotFoundError(f"Candidate not found: {candidate}")

    names = _player_name_map()
    style_ref = Path(args.style_ref).resolve() if args.style_ref else DEFAULT_STYLE_REF
    original = Path(args.original).resolve() if args.original else portrait_path(args.player_id, "anime")
    canvas = _render_qa_strip(
        player_id=args.player_id,
        candidate=candidate,
        original=original,
        style_ref=style_ref,
        player_name=names.get(args.player_id),
    )

    out_path = Path(args.out).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(out_path, "PNG")
    print(f"Wrote QA preview: {out_path}")
    return 0


def cmd_batch_preview(args: argparse.Namespace) -> int:
    names = _player_name_map()
    style_ref = Path(args.style_ref).resolve() if args.style_ref else None
    strips: list[Image.Image] = []

    for item in args.items:
        if "=" not in item:
            raise ValueError(f"Expected PLAYER_ID=PATH, got: {item!r}")
        pid_str, path_str = item.split("=", 1)
        pid = int(pid_str)
        cand = Path(path_str).resolve()
        if not cand.is_file():
            raise FileNotFoundError(f"Candidate not found for {pid}: {cand}")
        orig = portrait_path(pid, "anime")
        strips.append(
            _render_qa_strip(
                player_id=pid,
                candidate=cand,
                original=orig,
                style_ref=style_ref,
                player_name=names.get(pid),
                tile=args.tile_size,
            )
        )

    max_w = max(s.width for s in strips)
    gap = 6
    total_h = sum(s.height for s in strips) + gap * (len(strips) - 1)
    stacked = Image.new("RGBA", (max_w, total_h), "#cbd5e1")
    y = 0
    for s in strips:
        stacked.alpha_composite(s, (0, y))
        y += s.height + gap

    out_path = Path(args.out).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    stacked.convert("RGB").save(out_path, "PNG")
    print(f"Wrote stacked batch QA preview ({len(strips)} players): {out_path}")
    return 0


def cmd_publish(args: argparse.Namespace) -> int:
    player_id = int(args.player_id)
    if player_id <= 0:
        raise ValueError(f"Invalid NBA player ID: {player_id}")

    source = Path(args.source).resolve()
    if not source.is_file():
        raise FileNotFoundError(f"Source image not found: {source}")

    with Image.open(source) as im:
        width, height = im.size
        src_format = im.format
        if width != height:
            raise ValueError(
                f"Portrait must be square before publishing; got {width}x{height} ({source})"
            )
        already_compliant = src_format == "WEBP" and (width, height) == TARGET_SIZE

    fieldnames, rows = _read_index()
    row = next((r for r in rows if int(r["nba_player_id"]) == player_id), None)
    if row is None:
        if not args.player_name:
            raise ValueError(
                f"Player ID {player_id} not in index.csv; pass --player-name to add a new row."
            )
        row = {field: "" for field in fieldnames}
        row["nba_player_id"] = str(player_id)
        row["player"] = args.player_name
        rows.append(row)

    dest = PORTRAIT_ROOT / "anime" / f"{player_id}.webp"
    if args.dry_run:
        action = "copy compliant WebP" if already_compliant else f"resize {width}x{height} -> 512x512 WebP"
        print(f"[dry-run] Would {action}: {dest}")
        print(f"[dry-run] Would update index.csv row for {player_id} ({row['player']}) and GALLERY.md")
        return 0

    dest.parent.mkdir(parents=True, exist_ok=True)
    if already_compliant:
        if source != dest:
            shutil.copyfile(source, dest)
    else:
        with Image.open(source) as im:
            resized = im.resize(TARGET_SIZE, Image.Resampling.LANCZOS)
            resized.save(dest, "WEBP", quality=WEBP_QUALITY, method=WEBP_METHOD)

    sha256 = hashlib.sha256(dest.read_bytes()).hexdigest()
    row["anime"] = f"anime/{player_id}.webp"
    row["anime_sha256"] = sha256

    _write_index(fieldnames, rows)
    _rebuild_gallery(rows)

    with Image.open(dest) as verify_im:
        assert verify_im.format == "WEBP" and verify_im.size == TARGET_SIZE
        verify_im.verify()

    for size in (48, 120):
        badge = load_portrait(player_id, style="anime", size=size)
        if badge is None or badge.size != (size, size) or badge.getpixel((0, 0))[3] != 0:
            raise RuntimeError(f"Badge verification failed for {player_id} at {size}px")

    print(f"Published {dest.relative_to(REPO_ROOT)}")
    print(f"SHA-256:  {sha256}")
    print(f"Player:   {row['player']} ({player_id})")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_in = sub.add_parser("batch-inputs", help="Tile style ref + current portraits into one sheet (1 view_file call).")
    p_in.add_argument("--player-ids", type=int, nargs="+", required=True, help="Numeric NBA player IDs.")
    p_in.add_argument("--out", required=True, help="Output PNG path for the tiled input sheet.")
    p_in.add_argument("--style-ref", help="Optional override path for style reference image.")
    p_in.add_argument("--no-style-ref", action="store_true", help="Omit style reference tile.")
    p_in.add_argument("--columns", type=int, default=3, help="Grid columns (default: 3).")
    p_in.add_argument("--tile-size", type=int, default=320, help="Tile size in px (default: 320).")
    p_in.set_defaults(func=cmd_batch_inputs)

    p_prev = sub.add_parser("preview", help="Build a visual QA contact sheet for one draft portrait.")
    p_prev.add_argument("--player-id", type=int, required=True, help="Numeric NBA player ID.")
    p_prev.add_argument("--candidate", required=True, help="Path to generated candidate image.")
    p_prev.add_argument("--out", required=True, help="Output PNG path for the QA preview sheet.")
    p_prev.add_argument("--original", help="Optional override path for current portrait.")
    p_prev.add_argument("--style-ref", help="Optional override path for style reference image.")
    p_prev.set_defaults(func=cmd_preview)

    p_bprev = sub.add_parser("batch-preview", help="Stack multiple players into one combined QA sheet for user review.")
    p_bprev.add_argument("--items", nargs="+", required=True, help="List of PLAYER_ID=CANDIDATE_PATH pairs.")
    p_bprev.add_argument("--out", required=True, help="Output PNG path for the stacked QA sheet.")
    p_bprev.add_argument("--style-ref", help="Optional style ref column on each row (omitted by default to keep width compact).")
    p_bprev.add_argument("--tile-size", type=int, default=320, help="Tile size in px (default: 320).")
    p_bprev.set_defaults(func=cmd_batch_preview)

    p_pub = sub.add_parser("publish", help="Convert approved draft to 512x512 WebP and update index/gallery.")
    p_pub.add_argument("--player-id", type=int, required=True, help="Numeric NBA player ID.")
    p_pub.add_argument("--source", required=True, help="Path to approved square portrait image.")
    p_pub.add_argument("--player-name", help="UTF-8 player name (required only for brand-new players).")
    p_pub.add_argument("--dry-run", action="store_true", help="Validate inputs without writing files.")
    p_pub.set_defaults(func=cmd_publish)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
