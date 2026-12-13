"""Render pressure tables offline. Player portraits are optional local assets."""

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import font_manager
from matplotlib.image import BboxImage
from matplotlib.legend_handler import HandlerLine2D
from matplotlib.offsetbox import AnnotationBbox, OffsetImage
from matplotlib.transforms import Bbox, TransformedBbox

from .portraits import load_portrait

INK = "#172e46"
BLUE = "#176fa5"
GREEN = "#007f70"
RED = "#aa4131"


def setup(zh):
    names = {f.name for f in font_manager.fontManager.ttflist}
    if zh:
        choices = [
            "Noto Sans CJK SC",
            "Noto Sans CJK JP",
            "Microsoft YaHei",
            "PingFang SC",
            "SimHei",
        ]
        found = next((n for n in choices if n in names), None)
        if not found:
            raise RuntimeError("Install Noto Sans CJK or choose --language en")
        plt.rcParams["font.family"] = found
    else:
        plt.rcParams["font.family"] = "DejaVu Sans"
    plt.rcParams["axes.unicode_minus"] = False


def band_name(row, zh):
    lo, hi = int(row.lo), int(row.hi)
    if lo == hi == 0:
        return "平分" if zh else "Tied"
    if hi < 0:
        return (
            f"落后 {abs(hi)}–{abs(lo)} 分" if zh else f"Trailing by {abs(hi)}–{abs(lo)}"
        )
    if lo > 0:
        return f"领先 {lo}–{hi} 分" if zh else f"Leading by {lo}–{hi}"
    return f"{lo:+d} … {hi:+d}"


def label(r, zh):
    return r.zh if zh and pd.notna(r.zh) else r.player


def badge(ax, r, y, folder, style):
    image = load_portrait(int(r.player_id), style, folder)
    if image is not None:
        ax.add_artist(
            AnnotationBbox(
                OffsetImage(np.asarray(image), zoom=0.18), (0.025, y), frameon=False
            )
        )


def board(frame, path, title, zh=True, portraits=None, portrait_style="real"):
    setup(zh)
    parts = list(frame.groupby("band", sort=True))
    sizes = [max(1, int(g.selected.sum())) + 1.8 for _, g in parts]
    fig, axes = plt.subplots(
        len(parts),
        1,
        figsize=(12, 1.2 + 0.48 * sum(sizes)),
        squeeze=False,
        gridspec_kw={"height_ratios": sizes},
        layout="constrained",
    )
    fig.suptitle(title, fontsize=16, color=INK, fontweight="bold")
    maximum = max(1, frame.loc[frame.selected, "pp75"].max())
    for ax, (_, group), height in zip(axes[:, 0], parts, sizes):
        ax.set(xlim=(0, 1), ylim=(height - 0.5, -0.5))
        ax.axis("off")
        row = group.iloc[0]
        subtitle = (
            band_name(row, zh)
            + ("  ·  最少 " if zh else "  ·  Minimum ")
            + str(row.minimum)
            + (" 回合" if zh else " possessions")
        )
        ax.text(0.005, 0.08, subtitle, color=INK, weight="bold", fontsize=12)
        for x, cn, en in [
            (0.28, "每75回合得分", "PTS / 75"),
            (0.62, "较生涯", "vs baseline"),
            (0.74, "真实命中率", "TS%"),
            (0.855, "回合 / 场次", "Poss / GP"),
            (0.965, "胜率", "Win%"),
        ]:
            ax.text(x, 0.08, cn if zh else en, ha="center", color=INK, fontsize=10)
        data = group[group.selected]
        if data.empty:
            ax.text(0.05, 1.2, "无符合条件的球员" if zh else "No qualifying players")
        for j, r in enumerate(data.itertuples()):
            y = j + 1.12
            if j % 2 == 0:
                ax.axhspan(y - 0.48, y + 0.48, color="#f2f7fa", zorder=0)
            badge(ax, r, y, portraits, portrait_style)
            ax.text(
                0.05,
                y,
                f"{r.rank}  {label(r, zh)}",
                va="center",
                fontsize=10,
                color=INK,
            )
            width = 0.245 * r.pp75 / maximum
            ax.barh(y, width, left=0.25, height=0.46, color=BLUE)
            ax.text(
                0.26 + width, y, f"{r.pp75:.1f}", va="center", color=INK, weight="bold"
            )
            for x, value, fmt, color in [
                (
                    0.62,
                    r.pp75_change_pct,
                    "+.0f",
                    GREEN if r.pp75_change_pct >= 0 else RED,
                ),
                (0.74, r.ts_pct, ".1f", INK),
                (0.965, r.team_win_pct, ".1f", INK),
            ]:
                ax.text(
                    x,
                    y,
                    format(value, fmt) + "%" if pd.notna(value) else "—",
                    ha="center",
                    va="center",
                    color=color,
                )
            ax.text(
                0.855,
                y,
                f"{r.possessions} / {r.games}",
                ha="center",
                va="center",
                color=INK,
            )
    fig.savefig(path, dpi=155, bbox_inches="tight")
    plt.close(fig)


class PortraitKey(HandlerLine2D):
    """Keep the line color visible beside the portrait."""

    def __init__(self, face):
        super().__init__()
        self.face = face

    def create_artists(self, legend, orig, xd, yd, width, height, fontsize, trans):
        side = 1.8 * height
        line = super().create_artists(
            legend, orig, xd, yd, width - side, height, fontsize, trans
        )
        bounds = Bbox.from_bounds(width - side - xd, -yd - 0.4 * height, side, side)
        icon = BboxImage(TransformedBbox(bounds, trans))
        icon.set_data(self.face)
        return [*line, icon]


def distribution(frame, path, title, zh=True, portraits=None, portrait_style="real"):
    setup(zh)
    f = frame.sort_values("lo")
    bands = f.drop_duplicates("band")
    fig, axes = plt.subplots(
        2, 1, figsize=(max(9, len(bands) * 0.72), 7), sharex=True, layout="constrained"
    )
    fig.suptitle(title, color=INK, weight="bold")
    # Only individual series have a player identity. Keep aggregate legends plain.
    icons = {}
    if f.player.nunique() <= 6 and "player_id" in f:
        for player_id in f.player_id.unique():
            icons[player_id] = load_portrait(int(player_id), portrait_style, portraits)
    for ax, field, cn, en in zip(
        axes,
        ["points", "possessions"],
        ["得分占比", "回合占比"],
        ["Points share", "Exposure share"],
    ):
        handles = {}
        for name, group in (
            f.groupby("player")
            if f.player.nunique() <= 6
            else [("合计" if zh else "Combined", f)]
        ):
            series = group.groupby("band")[field].sum().reindex(bands.band)
            if not series.sum():
                continue
            (line,) = ax.plot(
                range(len(bands)),
                100 * series / series.sum(),
                marker="o",
                label=label(group.iloc[0], zh) if group.player.nunique() == 1 else name,
            )
            image = icons.get(group.iloc[0].get("player_id"))
            if image is not None:
                handles[line] = PortraitKey(image)
        if handles:
            ax.legend(
                frameon=False,
                ncol=3,
                labelspacing=1.2,
                handlelength=3,
                handler_map=handles,
            )
        elif ax.lines:
            ax.legend(frameon=False, ncol=3)
    axes[-1].set_xticks(
        range(len(bands)), [f"{r.lo}…{r.hi}" for r in bands.itertuples()], rotation=30
    )
    axes[-1].set_xlabel("回合开始时分差" if zh else "Starting margin")
    fig.savefig(path, dpi=155, bbox_inches="tight")
    plt.close(fig)
