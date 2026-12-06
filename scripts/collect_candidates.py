"""Plan the pilot searches or save a dated, resumable YouTube search snapshot."""

import argparse
import fcntl
import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from mw_youtube.design import CONFIG, searches
from mw_youtube.records import save, write_table


def snapshot(folder, name, resource, params):
    path = folder / f"{name}.json"
    if path.exists():
        record = json.loads(path.read_text())
        if record["params"] != params or record["resource"] != resource:
            raise ValueError(
                f"Search definition changed for {name}; use a new snapshot"
            )
        return record
    key = os.environ.get("YOUTUBE_API_KEY") or os.environ.get("YOUTUBE_DATA_API_KEY")
    if not key:
        raise SystemExit("Set YOUTUBE_API_KEY to collect a new snapshot.")
    req = Request(
        f"https://www.googleapis.com/youtube/v3/{resource}?{urlencode(params)}",
        headers={"X-Goog-Api-Key": key},
    )
    try:
        with urlopen(req, timeout=45) as resp:
            data = json.load(resp)
    except HTTPError as exc:
        try:
            error = json.loads(exc.read()).get("error", {})
            reasons = [item.get("reason", "") for item in error.get("errors", [])]
            detail = error.get("message", "")[:400]
            detail = " ".join([*reasons, detail]).replace(key, "[redacted]")
        except (ValueError, AttributeError):
            detail = ""
        raise SystemExit(
            f"{name}: YouTube HTTP {exc.code} {detail}; saved requests can be resumed."
        ) from None
    if not isinstance(data.get("items"), list):
        raise ValueError(f"Invalid response for {name}; no checkpoint written")
    record = {
        "resource": resource,
        "params": params,
        "retrieved_utc": datetime.now(timezone.utc).isoformat(),
        "items": data["items"],
    }
    save(path, json.dumps(record, ensure_ascii=False, indent=2))
    return record


def collect(folder, plan):
    raw = folder / "responses"
    definition = json.dumps(plan, ensure_ascii=False, indent=2)
    manifest = folder / "queries.json"
    if manifest.exists() and manifest.read_text() != definition:
        raise SystemExit("This snapshot uses a different search plan.")
    if (folder / "result.json").exists():
        result = json.loads((folder / "result.json").read_text())
        if not manifest.exists() or any(
            not (folder / path).is_file() for path in result["files"].values()
        ):
            raise ValueError(
                "Incomplete frozen snapshot; restore its files or use a new wave"
            )
        return result
    raw.mkdir(parents=True, exist_ok=True)
    save(manifest, definition)
    counts = []
    hits = []
    candidates = {}
    for search in plan:
        params = search["params"]
        record = snapshot(raw, search["search_id"], "search", params)
        criteria = {k: v for k, v in search.items() if k != "params"}
        counts.append(
            {
                **criteria,
                "phrase": params["q"],
                "hits": len(record["items"]),
                "retrieved_utc": record["retrieved_utc"],
            }
        )
        for rank, item in enumerate(record["items"], 1):
            video = item["id"]["videoId"]
            city = search["city"]
            hits.append(
                dict(
                    **criteria,
                    phrase=params["q"],
                    result_rank=rank,
                    video_id=video,
                    retrieved_utc=record["retrieved_utc"],
                )
            )
            published = datetime.fromisoformat(
                item["snippet"]["publishedAt"].replace("Z", "+00:00")
            )
            begin = datetime.fromisoformat(
                params["publishedAfter"].replace("Z", "+00:00")
            )
            end = datetime.fromisoformat(
                params["publishedBefore"].replace("Z", "+00:00")
            )
            hits[-1].update(
                hit_published_utc=item["snippet"]["publishedAt"],
                in_requested_window=int(begin <= published <= end),
            )
            if begin <= published <= end:
                candidates.setdefault((city, video), item["snippet"])
    search_fields = [k for k in plan[0] if k != "params"] + ["phrase"]
    write_table(
        folder / "search_counts.csv", [*search_fields, "hits", "retrieved_utc"], counts
    )
    write_table(
        folder / "search_hits.csv",
        [
            *search_fields,
            "result_rank",
            "video_id",
            "retrieved_utc",
            "hit_published_utc",
            "in_requested_window",
        ],
        hits,
    )
    ids = sorted({video for _, video in candidates})
    metadata = {}
    for start in range(0, len(ids), 50):
        stop = start + 50
        batch = ",".join(ids[start:stop])
        tag = hashlib.sha256(batch.encode()).hexdigest()
        record = snapshot(
            raw,
            f"metadata-{tag}",
            "videos",
            {
                "part": "snippet,contentDetails,status,recordingDetails,statistics",
                "id": batch,
            },
        )
        metadata.update({item["id"]: item for item in record["items"]})
    rows = []
    for (city, video), snippet in sorted(candidates.items()):
        item = metadata.get(video, {})
        rows.append(
            dict(
                city=city,
                video_id=video,
                watch_url="https://www.youtube.com/watch?v=" + video,
                title=item.get("snippet", snippet)["title"],
                audio_language=item.get("snippet", {}).get("defaultAudioLanguage", ""),
                recording_date=item.get("recordingDetails", {}).get(
                    "recordingDate", ""
                ),
                view_count=item.get("statistics", {}).get("viewCount", ""),
                channel_id=snippet["channelId"],
                published_utc=snippet["publishedAt"],
                duration=item.get("contentDetails", {}).get("duration", ""),
                metadata_status="returned" if item else "unavailable",
            )
        )
    write_table(
        folder / "candidates.csv",
        [
            "city",
            "video_id",
            "watch_url",
            "title",
            "channel_id",
            "published_utc",
            "duration",
            "metadata_status",
            "audio_language",
            "recording_date",
            "view_count",
        ],
        rows,
    )
    from video_metadata import export

    export(folder)
    result = {
        "schema_version": 2,
        "city": plan[0]["city"],
        "year": plan[0]["year"],
        "topic": plan[0]["topic"],
        "searches": len(plan),
        "hits": len(hits),
        "candidates": len(rows),
        "channels": len({row["channel_id"] for row in rows}),
        "files": {
            "queries": "queries.json",
            "search_counts": "search_counts.csv",
            "search_hits": "search_hits.csv",
            "candidates": "candidates.csv",
            "video_metadata": "video_metadata.jsonl",
        },
    }
    save(folder / "result.json", json.dumps(result, ensure_ascii=False, indent=2))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["plan", "collect"])
    destinations = parser.add_mutually_exclusive_group()
    destinations.add_argument("--snapshot", type=Path)
    destinations.add_argument(
        "--wave", help="Store a repeat search in its own named wave directory"
    )
    parser.add_argument("--city", required=True)
    parser.add_argument("--year", type=int, required=True)
    parser.add_argument("--topic", required=True)
    parser.add_argument(
        "--monthly",
        action="store_true",
        help="Search each month separately in a new wave",
    )
    parser.add_argument(
        "--max-results", type=int, default=25, help="Results per search (1 to 50)"
    )
    parser.add_argument("--config", type=Path, default=CONFIG)
    parser.add_argument("--vocabulary", type=Path, help="Frozen reviewed keyword JSON")
    args = parser.parse_args()
    vocabulary = json.loads(args.vocabulary.read_text()) if args.vocabulary else None
    plan = list(
        searches(
            args.city,
            args.year,
            args.topic,
            args.config,
            vocabulary,
            monthly=args.monthly,
            max_results=args.max_results,
        )
    )
    if args.action == "plan":
        print(json.dumps(plan, ensure_ascii=False, indent=2))
    else:
        if not args.snapshot:
            args.snapshot = Path("data") / f"{args.city}_{args.year}_{args.topic}"
            if args.wave:
                if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", args.wave):
                    parser.error(
                        "Use letters, digits, underscores and hyphens for a wave"
                    )
                args.snapshot = args.snapshot / "waves" / args.wave
        args.snapshot.mkdir(parents=True, exist_ok=True)
        with (args.snapshot / ".collection.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if vocabulary is not None:
                archived = args.snapshot / "vocabulary.json"
                if archived.exists() and json.loads(archived.read_text()) != vocabulary:
                    raise ValueError("Changed vocabulary; start a new wave")
                if (args.snapshot / "queries.json").exists() and not archived.exists():
                    raise ValueError("Existing snapshot used the configured vocabulary")
                save(
                    archived,
                    json.dumps(vocabulary, indent=2, ensure_ascii=False) + "\n",
                )
            print(json.dumps(collect(args.snapshot, plan), indent=2))
