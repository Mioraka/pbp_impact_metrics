"""Stint identity, season labels and API-to-CSV volume names."""
import re

STINT_KEY = ["Season", "SeasonType", "Player_id", "Team_id"]
VOLUME_COLUMNS = {
    "OffPoss": "OFF_POSS", "DefPoss": "DEF_POSS", "FGA": "FGA",
    "FTA": "FTA", "OpponentFGA": "OPP_FGA", "OpponentFTA": "OPP_FTA",
}
VOLUME_STATS = tuple(VOLUME_COLUMNS)


def season_code(value: str) -> str:
    """Normalize 2000-2001, 2000-01, and the PBP API's 2000-01 form."""
    text = str(value).strip()
    match = re.fullmatch(r"(\d{4})-(\d{2}|\d{4})", text)
    if not match:
        raise ValueError(f"Invalid season label: {value!r}")
    return f"{match.group(1)}-{match.group(2)[-2:]}"


def api_season(start_year: int) -> str:
    return f"{start_year}-{(start_year + 1) % 100:02d}"
