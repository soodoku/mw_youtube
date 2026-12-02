"""Freeze a union of completed search waves for one city, year and topic."""

import argparse
import csv
import errno
import fcntl
import json
import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from sample_videos import QUEUE, REVIEW, SEED, rank

from mw_youtube.records import read, save, write_table


def carry_forward(stage, source, candidates):
    """Re-rank explicitly reviewed originals; reuse only complete, checked frame plans."""
    from acquire_frames import DEFAULT_RESERVE, room, verify

    with (source / ".eligibility.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_SH)
        original = {r["video_id"]: r for r in read(source / "screening.csv")}
        evidence = {r["video_id"]: r for r in read(source / "footage_reviews.csv")}
    queue = rank(list(candidates.values()), SEED)
    reviews = []
    for row in queue:
        vid = row["video_id"]
        old = original.get(vid)
        if not old or any(
            old[k] != row[k]
            for k in ("city", "channel_id", "duration", "published_utc", "title")
        ):
            continue
        if old["decision"] == "excluded":
            row.update({k: old[k] for k in REVIEW})
            continue
        if old["decision"] != "eligible" or vid not in evidence:
            continue
        row.update({k: old[k] for k in REVIEW})
        reviews.append(evidence[vid])
        folder = source / "frames" / "per_minute" / vid
        if not (folder / "complete.json").exists():
            continue
        plan = verify(folder)
        if plan["video_id"] != vid or plan["seed"] != SEED:
            raise ValueError(f"Wrong saved frame plan for {vid}")
        dest = stage / "frames" / "per_minute" / vid
        dest.mkdir(parents=True)
        receipt = json.loads((folder / "complete.json").read_text())
        for name in [
            "plan.json",
            "complete.json",
            *(f["file"] for f in receipt["frames"]),
        ]:
            try:
                os.link(folder / name, dest / name)
            except OSError as exc:
                if exc.errno not in {errno.EXDEV, errno.EPERM, errno.ENOTSUP}:
                    raise
                room(dest, DEFAULT_RESERVE, (folder / name).stat().st_size)
                shutil.copyfile(folder / name, dest / name)
        verify(dest)
    write_table(stage / "screening.csv", [*QUEUE, *REVIEW], queue)
    write_table(
        stage / "footage_reviews.csv",
        ["city", "video_id", "timestamp", "evidence", "reviewer"],
        reviews,
    )


def combine(destination, waves, reuse_first=False):
    destination = destination.resolve()
    waves = [path.resolve() for path in waves]
    if destination.exists() or len(waves) < 2 or len(waves) != len(set(waves)):
        raise ValueError("Supply a new destination and at least two distinct waves")
    queries, counts, hits, sources = [], [], [], []
    candidates, metadata = {}, {}
    cohort = None
    fields = {}
    for i, folder in enumerate(waves, 1):
        spec = json.loads((folder / "result.json").read_text())
        design = {key: spec[key] for key in ("city", "year", "topic")}
        if cohort is not None and cohort != design:
            raise ValueError(f"City, year or topic differs in {folder}")
        cohort = design
        for name in ("search_counts", "search_hits", "candidates"):
            with (folder / f"{name}.csv").open(newline="") as f:
                columns = next(csv.reader(f))
            if fields.setdefault(name, columns) != columns:
                raise ValueError(f"Inconsistent {name} columns in {folder}")
        plan = json.loads((folder / "queries.json").read_text())
        routes = read(folder / "search_hits.csv")
        totals = read(folder / "search_counts.csv")
        rows = read(folder / "candidates.csv")
        items = list(
            map(json.loads, (folder / "video_metadata.jsonl").read_text().splitlines())
        )
        catalog = {r["video_id"]: r for r in items}
        ids = {r["video_id"] for r in rows}
        if (
            len(ids) != len(rows)
            or len(rows) != spec["candidates"]
            or len(plan) != spec["searches"]
            or len(routes) != spec["hits"]
            or len(items) != len(catalog)
            or sum(int(r["hits"]) for r in totals) != len(routes)
            or ids != catalog.keys()
            or ids != {r["video_id"] for r in routes if r["in_requested_window"] == "1"}
        ):
            raise ValueError(
                f"Search, candidate and metadata totals disagree in {folder}"
            )
        prefix = f"wave{i}"
        sources.append(
            dict(
                wave=prefix,
                folder=os.path.relpath(folder, destination),
                unique_ids=len(ids),
                previously_seen=len(ids & candidates.keys()),
            )
        )
        query_ids = {r["search_id"] for r in plan}
        if len(query_ids) != len(plan) or {r["search_id"] for r in totals} != query_ids:
            raise ValueError(f"Inconsistent search IDs in {folder}")
        for group, records in ((queries, plan), (counts, totals), (hits, routes)):
            for r in records:
                if r["search_id"] not in query_ids:
                    raise ValueError(f"Unknown search ID in {folder}")
                group.append({**r, "search_id": f"{prefix}_{r['search_id']}"})
        for row in rows:
            vid = row["video_id"]
            # Keep the first wave's measurements unless a later wave restores missing metadata.
            if vid in candidates and (
                candidates[vid]["metadata_status"] == "returned"
                or row["metadata_status"] != "returned"
            ):
                continue
            candidates[vid] = row
            item = catalog[vid]
            metadata[vid] = {
                **item,
                "response_file": os.path.relpath(
                    folder / item["response_file"], destination
                ),
            }
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as temporary:
        stage = Path(temporary) / "snapshot"
        stage.mkdir()
        save(stage / "queries.json", json.dumps(queries, ensure_ascii=False, indent=2))
        for name, records in (
            ("search_counts", counts),
            ("search_hits", hits),
            ("candidates", [candidates[k] for k in sorted(candidates)]),
        ):
            write_table(stage / f"{name}.csv", fields[name], records)
        save(
            stage / "video_metadata.jsonl",
            "".join(
                json.dumps(metadata[k], ensure_ascii=False) + "\n"
                for k in sorted(metadata)
            ),
        )
        result = dict(
            schema_version=2,
            **cohort,
            source_waves=sources,
            searches=len(queries),
            hits=len(hits),
            candidates=len(candidates),
            channels=len({r["channel_id"] for r in candidates.values()}),
            files={
                "queries": "queries.json",
                "search_counts": "search_counts.csv",
                "search_hits": "search_hits.csv",
                "candidates": "candidates.csv",
                "video_metadata": "video_metadata.jsonl",
            },
        )
        if reuse_first:
            carry_forward(stage, waves[0], candidates)
        save(stage / "result.json", json.dumps(result, ensure_ascii=False, indent=2))
        stage.rename(destination)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument(
        "--reuse-first",
        action="store_true",
        help="Seed the new screening queue with the first wave's explicit reviews and verified images",
    )
    parser.add_argument(
        "waves", type=Path, nargs="+", help="Frozen waves in metadata preference order"
    )
    args = parser.parse_args()
    print(json.dumps(combine(args.destination, args.waves, args.reuse_first), indent=2))
