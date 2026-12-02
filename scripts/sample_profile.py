"""Describe the uploads in one selection manifest, counting each video once."""

import argparse
import json
from collections import Counter
from datetime import date
from pathlib import Path
from statistics import median

from mw_youtube.records import read, save


def span(values):
    days = [date.fromisoformat(value[:10]) for value in values if value]
    if not days:
        return "missing for all uploads"
    if min(days) == max(days):
        return str(days[0])
    return f"{min(days)} to {max(days)} ({len(set(days))} distinct dates)"


def profile(manifest, catalog):
    rows = read(manifest)
    ids = {row["video_id"] for row in rows}
    if len(rows) != len(ids):
        raise ValueError("Duplicate video in selection manifest")
    with catalog.open(encoding="utf8") as stream:
        metadata = [r for line in stream if (r := json.loads(line))["video_id"] in ids]
    if len(metadata) != len(ids) or {r["video_id"] for r in metadata} != ids:
        raise ValueError("Expected exactly one metadata record for each selected video")

    channels = Counter(r["channel_id"] for r in metadata)
    names = {r["channel_id"]: r["channel_title"] for r in metadata}
    cities = Counter(r["city"] for r in rows)
    quarters = Counter()
    for row in metadata:
        day = date.fromisoformat(row["published_utc"][:10])
        quarters[f"{day.year} Q{(day.month - 1) // 3 + 1}"] += 1
    recording = [r["recording_date"] for r in metadata if r["recording_date"]]
    views = [r["view_count"] for r in metadata if r["view_count"] is not None]
    return {
        "manifest": manifest.name,
        "status": "provisional" if manifest.name == "verified_so_far.csv" else "frozen",
        "uploads": len(rows),
        "channels": len(channels),
        "single_upload_channels": sum(n == 1 for n in channels.values()),
        "study_cities": dict(sorted(cities.items())),
        "reviewed_locations": sum(bool(r["place"]) for r in rows),
        "publisher_coordinates": sum(r["location"] is not None for r in metadata),
        "publication_dates": span(r["published_utc"] for r in metadata),
        "publication_quarters": dict(sorted(quarters.items())),
        "recording_dates_supplied": len(recording),
        "recording_dates": span(recording),
        "metadata_retrieved": span(r["retrieved_utc"] for r in metadata),
        "median_views": median(views) if views else None,
        "channel_counts": [
            {"channel_id": cid, "channel_title": names[cid], "uploads": n}
            for cid, n in sorted(channels.items(), key=lambda item: (-item[1], item[0]))
        ],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    save(
        args.output,
        json.dumps(
            profile(args.manifest, args.snapshot / "video_metadata.jsonl"),
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
    )
