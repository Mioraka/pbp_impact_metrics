"""Chinese PP75 / team win-rate scatter and reproducible playoff preset."""

import argparse
from collections import deque
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as p
import numpy as np
import pandas as pd
from matplotlib import font_manager as fm
from matplotlib.offsetbox import AnnotationBbox, OffsetImage
from matplotlib.ticker import PercentFormatter

from .portraits import STYLES, load_portrait
from .pressure_charts import setup

ink = "#173653"
teal = "#096C70"


def compare(leaders, regular):
    """Use all regular-season possessions in retained seasons, matched by NBA ID."""
    rs = regular.dropna(subset=["player_id"]).set_index(
        "player_id", verify_integrity=True
    )
    d = leaders.copy()
    if d.empty or d.player_id.duplicated().any():
        raise ValueError("Expected a nonempty single-band leaderboard")
    d["rs_pp75"] = d.player_id.map(75 * rs.baseline_points / rs.baseline_possessions)
    if not (
        np.isfinite(d.rs_pp75) & d.rs_pp75.gt(0) & np.isfinite(d.team_win_pct)
    ).all():
        raise ValueError("Missing win rate or positive regular-season baseline")
    d["vs_rs_pct"] = 100 * (d.pp75 / d.rs_pp75 - 1)
    return d


def value_label(pp75, change):
    return f"{pp75:.1f}分 ({change:+.0f}%)"


def badge_pixels(image):
    """Tint edge-connected white space only, preserving internal highlights."""
    q = np.array(image)
    mask = q[:, :, 3] < 50
    white = q[:, :, :3].min(axis=2) > 237
    queue = deque(zip(*np.where(mask)))
    while queue:
        y, x = queue.popleft()
        for i, j in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
            if (
                0 <= i < len(q)
                and 0 <= j < q.shape[1]
                and not mask[i, j]
                and white[i, j]
            ):
                mask[i, j] = True
                queue.append((i, j))
    q[mask, :3] = [215, 232, 246]
    return q


# Point offsets keyed by NBA ID for the original ten-player composition.
OFFSETS = dict(
    zip(
        [893, 2544, 977, 1629029, 1628983, 203999, 201935, 201939, 1717, 203081],
        [
            (-26, 0),
            (23, -8),
            (-18, 38),
            (26, 0),
            (0, 37),
            (8, -38),
            (0, -37),
            (0, 37),
            (0, -38),
            (26, 0),
        ],
        strict=True,
    )
)


@matplotlib.rc_context()
def render(d, output, *, heading, subtitle, style="anime", offsets=None, limits=None):
    """Render compare() output. Limits and offsets can be tuned for other samples."""
    setup(True)
    font = fm.FontProperties()
    bold = fm.FontProperties(weight="bold")
    p.rcParams["font.family"] = "DejaVu Sans"
    offsets = offsets or {}
    if limits is None:

        def padded(series, floor):
            margin = max(floor, (series.max() - series.min()) * 0.13)
            return series.min() - margin, series.max() + margin

        limits = (padded(d.pp75, 2), padded(d.team_win_pct, 4))
    xlim, ylim = limits
    fig = p.figure(figsize=(13, 10), dpi=180)
    a = fig.add_axes([0.095, 0.175, 0.88, 0.66])
    a.set(xlim=xlim, ylim=ylim)
    if limits == ((31, 50.5), (25, 57)):
        a.set(xticks=range(32, 51, 2), yticks=range(25, 56, 5))
    a.yaxis.set_major_formatter(PercentFormatter(100, 0))
    a.grid(color="#DFE7ED", linewidth=0.8)
    a.set_axisbelow(True)
    a.spines[:].set_visible(False)
    a.tick_params(length=0, pad=7, colors=ink, labelsize=12)
    a.axhline(sum(ylim) / 2, color="#549B99", ls="--")
    a.axvline(sum(xlim) / 2, color="#549B99", ls="--")

    def t(x, y, s, z, c=ink, b=False):
        fig.text(x, y, s, fontproperties=bold if b else font, fontsize=z, color=c)

    t(0.043, 0.952, heading, 14, teal, True)
    t(0.043, 0.895, "关键时刻个人得分与球队胜率", 27, b=True)
    t(0.043, 0.855, subtitle, 14)
    a.set_xlabel(
        "个人每 75 个球队进攻回合得分",
        fontproperties=bold,
        fontsize=15,
        labelpad=10,
        color=ink,
    )
    a.set_ylabel("球队胜率", fontproperties=bold, fontsize=15, labelpad=9, color=ink)
    for r in d.itertuples():
        u, v = offsets.get(int(r.player_id), (0, 37))
        x, y = r.pp75, r.team_win_pct
        a.scatter(x, y, s=34**2, c="white", edgecolors=ink, linewidths=1.8, zorder=4)
        im = load_portrait(int(r.player_id), style, size=160)
        if im:
            q = badge_pixels(im)
            a.add_artist(
                AnnotationBbox(
                    OffsetImage(q, zoom=30 / 160),
                    (x, y),
                    frameon=False,
                    pad=0,
                    zorder=5,
                )
            )
        else:
            a.scatter(x, y, s=31**2, color="#D7E8F6", linewidths=0, zorder=5)
            a.text(
                x,
                y,
                ""
                if style == "none"
                else "".join(word[0] for word in r.player.split()[:2]).upper(),
                color=ink,
                ha="center",
                va="center",
                weight="bold",
                zorder=6,
                fontsize=13,
            )
        ha = "center" if abs(v) > 25 else "right" if u < 0 else "left"
        for dy, s, sz, c, f in [
            (7, r.zh if pd.notna(r.zh) else r.player, 14, ink, bold),
            (-8, value_label(x, r.vs_rs_pct), 12, teal, font),
        ]:
            a.annotate(
                s,
                (x, y),
                xytext=(u, v + dy),
                textcoords="offset points",
                ha=ha,
                va="center",
                fontsize=sz,
                color=c,
                fontproperties=f,
                zorder=7,
                bbox={
                    "facecolor": "white",
                    "alpha": 0.87,
                    "edgecolor": "none",
                    "pad": 0.4,
                },
            )
    t(
        0.043,
        0.060,
        "括号内为季后赛关键时刻每 75 回合得分相较于个人同期常规赛每 75 回合得分的变化幅度。",
        11,
    )
    t(0.043, 0.026, "数据来源：NBA 逐回合数据  ·  PBP Impact Metrics", 10, teal)

    fig.savefig(output)
    p.close(fig)


def main(argv=None):
    from .pressure import main as pressure

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--folder", type=Path, default=Path("data/hub/possessions"))
    parser.add_argument("--portrait-style", choices=STYLES, default="anime")
    args = parser.parse_args(argv)
    out = args.out
    if out.exists() and any(out.iterdir()):
        parser.error("Use an empty output directory")
    common = [
        "--years",
        "1996",
        "2025",
        "--periods",
        "late",
        "--seconds",
        "120",
        "--band",
        "-5",
        "0",
        "15",
        "--cohort",
        "ever_all_nba_first",
        "--drop",
        "2",
        "--gp",
        "40",
        "--top",
        "10",
        "--charts",
        "none",
    ]
    for phase in ("po", "rs"):
        pressure(
            common
            + [
                "--phase",
                phase,
                "--folder",
                str(args.folder),
                "--out",
                str(out / phase),
            ]
        )
    if (out / "po/eligibility.csv").read_bytes() != (
        out / "rs/eligibility.csv"
    ).read_bytes():
        raise ValueError("Playoff and regular-season eligibility differ")
    data = compare(
        pd.read_csv(out / "po/leaders.csv"), pd.read_csv(out / "rs/scores.csv")
    )
    data.to_csv(out / "comparison.csv", index=False, encoding="utf-8-sig")
    render(
        data,
        out / "scatter.png",
        heading="NBA 季后赛    /    1997—2026",
        subtitle="第四节及每个加时赛最后 2 分钟  ·  回合开始时战平或落后 1–5 分  ·  每 75 回合得分前十",
        style=args.portrait_style,
        offsets=OFFSETS,
        limits=((31, 50.5), (25, 57)),
    )


if __name__ == "__main__":
    main()
