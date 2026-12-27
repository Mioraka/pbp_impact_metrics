"""Audit successful current-season GPT pulls and record publication manifests.

Run only for collectors that completed successfully. No network or publication.
Compare current output with the committed archive before staging the data.
"""
import argparse
import csv
import gzip
import hashlib
import io
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pull_playtypes as synergy
import pull_tracking as tracking

MANIFEST = Path("data/dot_ingestion_manifest.json")
TRACKING_MANIFEST = tracking.ROOT / "current_manifest.csv"
REPORTS = {"Drives": "drives", "Passing": "passing",
           "PullUpShot": "pullup", "CatchShoot": "catch-shoot"}


def read_rows(content):
    return list(csv.DictReader(io.StringIO(gzip.decompress(content).decode("utf-8"))))


def committed(path):
    result = subprocess.run(["git", "show", f"HEAD:{path.as_posix()}"],
                            capture_output=True)
    return result.stdout if result.returncode == 0 else None


def digest(content):
    return hashlib.sha256(content).hexdigest()


def record(rows, metric, path, now, content):
    return {"collected_at": now, "path": path.as_posix(), "rows": len(rows),
            "metric": metric, "metric_total": int(sum(float(r[metric]) for r in rows)),
            "max_gp": int(max(float(r["gp"]) for r in rows)),
            "sha256": digest(content)}


def compare_previous(previous, current, label):
    # Guard against partial snapshots, allowing small official corrections.
    if not previous:
        return
    if current["rows"] < previous["rows"] * .9 or (
        current["metric_total"] < previous["metric_total"] * .95
    ) or current["max_gp"] < previous["max_gp"]:
        raise ValueError(f"Possible incomplete or regressed snapshot: {label}")


def playtype_records(current_season, now):
    path = synergy.OUTPUT
    groups = synergy.read_archive(path)
    old_blob = committed(path)
    if old_blob is None:
        raise ValueError("Prior archive required")
    old_rows = read_rows(old_blob)
    new_rows = read_rows(path.read_bytes())
    old_history = [r for r in old_rows if r["season"] != current_season]
    new_history = [r for r in new_rows if r["season"] != current_season]
    if old_history != new_history:
        raise ValueError("Historical play-type data changed")
    old_groups = {}
    for r in old_rows:
        old_groups.setdefault((r["season"], r["season_type"], r["play_type"].lower()), []).append(r)
    records = {}
    for key, rows in groups.items():
        if rows[0]["season"] != current_season:
            continue
        year, phase, play = key
        # The current regular season is pulled daily; postseason only Apr–Sep.
        if phase == synergy.PO and not 4 <= datetime.now(ZoneInfo("America/Toronto")).month <= 9:
            continue
        data = json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()
        new = record(rows, "poss", path, now, data)
        new["archive_sha256"] = digest(path.read_bytes())
        old = old_groups.get((current_season, phase, play.lower()))
        prior = record(old, "poss", path, now, b"") if old else None
        compare_previous(prior, new, key)
        records[f"playtypes/{current_season}/{phase}/{play}"] = new
    if not records:
        raise ValueError("No current play-type partitions")
    return records


def tracking_records(current_season, today, now):
    catalog = json.loads(Path("DATA_CATALOG.json").read_text())["datasets"]
    records, manifest_rows = {}, []
    for key, active in tracking.targets(today):
        season, phase, measure = key
        if not active:
            continue
        fname = season + ("_RS.csv.gz" if phase == tracking.RS else "_PO.csv.gz")
        path = tracking.ROOT / measure / fname
        if not path.exists() and tracking.active_preseason(key, today):
            continue
        content = path.read_bytes()
        rows = read_rows(content)
        tracking.validate(key, rows)
        schema = catalog[f"tracking_{measure}"]["file_columns"]
        # API contracts may be registered under a previous current-season filename.
        expected = schema.get(fname) or next(iter(schema.values()))
        if list(rows[0]) != expected:
            raise ValueError(f"Unregistered tracking schema: {path}")
        metric = tracking.MEASURES[measure]
        new = record(rows, metric, path, now, content)
        old_blob = committed(path)
        prior = record(read_rows(old_blob), metric, path, now, old_blob) if old_blob else None
        compare_previous(prior, new, key)
        src = f"https://www.nba.com/stats/players/{REPORTS[measure]}?Season={season}&PerMode=Totals"
        if phase == tracking.PO:
            src += "&SeasonType=Playoffs"
        new["source_url"] = src
        records[f"tracking/{current_season}/{phase}/{measure}"] = new
        manifest_rows.append({"path": path.as_posix(), "rows": new["rows"],
                              "metric_total": new["metric_total"], "sha256": new["sha256"],
                              "source_url": src})
    if not records:
        raise ValueError("No current tracking partitions")
    return records, manifest_rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--playtypes", action="store_true")
    parser.add_argument("--tracking", action="store_true")
    args = parser.parse_args()
    if not (args.playtypes or args.tracking):
        parser.error("select the completed collector(s)")
    today = datetime.now(ZoneInfo("America/Toronto")).date()
    year = today.year - (today.month < 10)
    current = f"{year}-{(year + 1) % 100:02}"
    now = datetime.now(timezone.utc).isoformat()
    manifest = json.loads(MANIFEST.read_text()) if MANIFEST.exists() else {"partitions": {}}
    new_records = {}
    if args.playtypes:
        new_records.update(playtype_records(current, now))
    if args.tracking:
        records, rows = tracking_records(current, today, now)
        new_records.update(records)
        with TRACKING_MANIFEST.open("w", newline="", encoding="utf8") as out:
            fields = ["path", "rows", "metric_total", "sha256", "source_url"]
            writer = csv.DictWriter(out, fieldnames=fields, lineterminator='\n')
            writer.writeheader()
            writer.writerows(rows)
    manifest["partitions"].update(new_records)
    manifest["last_run_at"] = now
    manifest["source"] = "NBA Stats totals, collected on ChatGPT cloud computer"
    MANIFEST.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    print(f"Validated {len(new_records)} freshly collected partitions")
    for k, v in new_records.items():
        print(k, v["rows"], v["metric_total"], v["max_gp"])


if __name__ == "__main__":
    main()
