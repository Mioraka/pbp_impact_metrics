"""Build player-season shot-zone summaries from ESPN play-by-play."""

import gzip
import json

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

columns = [
    "game_id", "id", "season", "season_type", "type_text", "text", "shooting_play",
    "scoring_play", "score_value", "points_attempted", "athlete_id_1", "athlete_name_1",
    "coordinate_x_raw", "coordinate_y_raw",
]
zones = ["0_3", "3_10", "10_16", "16_to_3p", "arc_3", "corner_3", "unclassified"]
phases = {1: "preseason", 2: "regular_season", 3: "playoffs", 5: "play_in"}


def read_season(path):
    parquet = pq.ParquetFile(path)
    frame = parquet.read(columns=[c for c in columns if c in parquet.schema_arrow.names]).to_pandas()
    if "points_attempted" not in frame:
        frame["points_attempted"] = np.nan
    return frame


def read_supplement(path, year, existing_games):
    rows = []
    with gzip.open(path, "rt") as stream:
        for game in json.load(stream):
            if game["game_id"] in existing_games:
                continue
            for play in game["plays"]:
                participants = play.get("participants") or []
                coords = play.get("coordinate") or {}
                if not play.get("shootingPlay"):
                    continue
                play_text = play.get("text", "")
                rows.append({
                    "game_id": game["game_id"],
                    "id": int(play["id"]),
                    "season": year,
                    "season_type": game.get("season_type", 2),
                    "type_text": (play.get("type") or {}).get("text"),
                    "text": play_text,
                    "shooting_play": True,
                    "scoring_play": play.get("scoringPlay"),
                    "score_value": play.get("scoreValue"),
                    "points_attempted": play.get("pointsAttempted"),
                    "athlete_id_1": int(participants[0]["athlete"]["id"]) if participants else None,
                    "athlete_name_1": None,
                    "coordinate_x_raw": coords.get("x"),
                    "coordinate_y_raw": coords.get("y"),
                })
    return pd.DataFrame(rows, columns=columns)


def classify(frame):
    kind = frame.type_text.fillna("")
    is_free_throw = kind.str.contains(r"free\s*throw", case=False)
    is_free_throw |= frame.text.str.contains(r"\bfree\s*throw\b", case=False, na=False)
    describe_rebound = frame.text.str.endswith((" offensive rebound", " defensive rebound"), na=False)
    described_as_shot = frame.text.str.contains(r"\b(?:made|makes?|missed|misses|blocks?|blocked)\b", case=False, na=False)
    shots = frame[frame.shooting_play.eq(True) & ~is_free_throw & ~(describe_rebound & ~described_as_shot)].copy()
    shots = shots.drop_duplicates(subset=["game_id", "id"])
    shots = shots.dropna(subset=["athlete_id_1"])
    shots["athlete_id_1"] = shots.athlete_id_1.astype("int64")
    shots["athlete_name_1"] = shots.athlete_name_1.fillna(
        shots.text.str.extract(r"^(.+?)\s+(?:made|makes|misses|missed)\b", flags=2)[0]
    )
    shots["made"] = shots.scoring_play.eq(True) & shots.score_value.isin([2, 3])
    explicit_three = shots.text.str.contains(
        r"\b(?:three[ -]point|3[ -]point|3pt|three pointer|3[ -]pointer)\b",
        case=False, na=False,
    ) | shots.type_text.str.contains(r"\b(?:three[ -]point|3[ -]point|3pt)\b", case=False, na=False)
    # Older Parquets lack points_attempted. Their event descriptions mark missed threes.
    is_three = shots.points_attempted.eq(3) | (
        ~shots.points_attempted.isin([2, 3]) & (shots.score_value.eq(3) | explicit_three)
    )
    across = (shots.coordinate_x_raw - 25).abs()
    depth = shots.coordinate_y_raw
    distance = np.hypot(across, depth)
    in_bounds = across.le(25) & depth.between(-5.25, 88.75)
    text_distance = pd.to_numeric(
        shots.text.str.extract(r"\b(\d+)\s*[- ]\s*(?:feet|foot|ft)\b", flags=2)[0],
        errors="coerce",
    )
    # The rim coordinate is also used on shots with no distinct location.
    rim_type = shots.type_text.str.contains(r"layup|dunk|\btip\b|finger roll", case=False, na=False)
    bad_origin = distance.eq(0) & (is_three | text_distance.ge(3) | ~rim_type)
    implausible_three = is_three & distance.lt(20)
    location_ok = in_bounds & ~bad_origin & ~implausible_three
    is_corner = across.ge(22) & depth.le(np.sqrt(23.75**2 - 22**2))
    shots["zone"] = np.select(
        [
            location_ok & is_three & is_corner,
            location_ok & is_three,
            location_ok & ~is_three & distance.lt(3),
            location_ok & ~is_three & distance.lt(10),
            location_ok & ~is_three & distance.lt(16),
            location_ok & ~is_three,
        ],
        ["corner_3", "arc_3", "0_3", "3_10", "10_16", "16_to_3p"],
        default="unclassified",
    )
    shots["season_phase"] = shots.season_type.map(phases)
    if shots.season_phase.isna().any():
        raise ValueError(f"Unknown ESPN season types: {shots[shots.season_phase.isna()].season_type.unique()}")
    return shots



SHOT_MIX_FILENAME = "espn-nba-player-season-shot-zones.csv"


def summarize_season(year, parquet_path=None, supplement_path=None):
    base = read_season(parquet_path) if parquet_path else pd.DataFrame(columns=columns)
    if supplement_path:
        extra = read_supplement(supplement_path, year, set(base.game_id))
        if not extra.empty:
            base = extra if base.empty else pd.concat([base, extra], ignore_index=True)
    if base.empty:
        return pd.DataFrame()
    shots = classify(base)
    shots = shots[shots.season_phase.ne("preseason")]
    keys = ["season", "season_phase", "athlete_id_1"]
    names = shots.groupby(keys).athlete_name_1.agg(lambda names: names.value_counts().index[0] if names.notna().any() else None)
    totals = shots.groupby(keys + ["zone"]).made.agg(fga="size", fgm="sum")
    table = pd.DataFrame(index=totals.index.droplevel("zone").unique())
    table["player"] = names
    table["total_fga"] = totals.fga.groupby(level=keys).sum()
    table["total_fgm"] = totals.fgm.groupby(level=keys).sum()
    table["total_fg_pct"] = (100 * table.total_fgm / table.total_fga).round(2)
    for zone in zones:
        zone_totals = totals[totals.index.get_level_values("zone") == zone].droplevel("zone")
        for metric in ["fga", "fgm"]:
            table[f"{zone}_{metric}"] = zone_totals[metric].reindex(table.index, fill_value=0)
        if zone != "unclassified":
            attempts = table[f"{zone}_fga"]
            table[f"{zone}_fg_pct"] = (100 * table[f"{zone}_fgm"] / attempts.where(attempts > 0)).round(2)
    for metric in ["fga", "fgm"]:
        assert table[[f"{zone}_{metric}" for zone in zones]].sum(axis=1).eq(table[f"total_{metric}"]).all()
    assert sum(table.total_fga) == len(shots)
    assert (table.total_fgm <= table.total_fga).all()
    table = table.reset_index().rename(
        columns={"season": "season_end_year", "athlete_id_1": "espn_player_id"}
    )
    table.insert(1, "season", f"{year - 1}-{year % 100:02d}")
    return table


def write_shot_mix(path, historical, current, required_historical_years):
    historical_years = {
        year for table in historical for year in table.season_end_year.unique()
    }
    if historical_years != set(required_historical_years):
        raise ValueError("Shot mix is missing historical season coverage")
    table = pd.concat([*historical, current], ignore_index=True)
    keys = ["season_end_year", "season_phase", "espn_player_id"]
    if table.duplicated(keys).any():
        raise ValueError("Duplicate player-season-phase rows in the shot mix table")
    table = table.sort_values(["season_end_year", "season_phase", "player", "espn_player_id"])
    table.to_csv(path, index=False)
    print(f"Shot mix: {len(table)} player-season-phase rows", flush=True)
