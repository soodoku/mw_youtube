"""Count apparent women and men dining in the same shot and the same party."""

import argparse
from collections import defaultdict
from itertools import product
from pathlib import Path

from summarize_dining import cluster_interval, eligible

from mw_youtube.records import read, table

PAIR_FIELDS = ("frame_id", "jpeg_sha256", "woman_id", "man_id")
REVIEW_FIELDS = (*PAIR_FIELDS, "relationship", "visible_evidence", "reviewer")
ROLES = ("everyone", "exclude_both")


def diners(people, roles):
    groups = defaultdict(list)
    for person in people:
        if (
            person["quality"] != "unreadable"
            and person["group"] in ("woman", "man")
            and eligible(person, "apparent_diner", roles, "all", False)
        ):
            groups[person["frame_id"]].append(person)
    return groups


def pairs(people):
    return [
        (w["frame_id"], w["jpeg_sha256"], w["person_id"], m["person_id"])
        for w, m in product(people, repeat=2)
        if w["group"] == "woman" and m["group"] == "man"
    ]


def review_queue(data, out, seed=None):
    previous = {}
    for file in (seed, out if out.exists() else None):
        if file is not None:
            for row in read(file):
                key = tuple(row[k] for k in PAIR_FIELDS)
                previous[key] = row
    records = []
    for group in diners(read(data / "sightings.csv"), "everyone").values():
        by_id = {r["person_id"]: r for r in group}
        for key in pairs(group):
            first, second = by_id[key[2]], by_id[key[3]]
            saved = previous.pop(key, {})
            records.append(
                {
                    **dict(zip(PAIR_FIELDS, key)),
                    **{k: saved.get(k, "") for k in REVIEW_FIELDS[len(PAIR_FIELDS) :]},
                    "watch_at": first["watch_at"],
                    "woman_cue": first["cue"],
                    "man_cue": second["cue"],
                }
            )
    if previous:
        raise ValueError("Previous pair reviews do not match this draw")
    table(out, records, (*REVIEW_FIELDS, "watch_at", "woman_cue", "man_cue"))


def summarize(data, reviews, out):
    frames, people = read(data / "frames.csv"), read(data / "sightings.csv")
    clusters = {k: {f[k] for f in frames} for k in ("video_id", "channel_id")}
    full = diners(people, "everyone")
    expected = {k for group in full.values() for k in pairs(group)}
    labels = {}
    for row in read(reviews):
        key = tuple(row[k] for k in PAIR_FIELDS)
        if key in labels or row["relationship"] not in ("same", "separate", "unclear"):
            raise ValueError(f"Invalid or duplicate pair review: {key}")
        if not row["visible_evidence"].strip() or not row["reviewer"].strip():
            raise ValueError(f"Missing pair evidence: {key}")
        labels[key] = row["relationship"]
    if expected != labels.keys():
        raise ValueError(
            "Reviews must cover exactly the observed woman–man diner pairs"
        )
    moments, results = [], []
    for scope in ROLES:
        groups = full if scope == "everyone" else diners(people, scope)
        rows = []
        for f in frames:
            if f["quality"] == "unreadable":
                continue
            group = groups[f["frame_id"]]
            judgments = {labels[k] for k in pairs(group)}
            rows.append(
                {
                    **{
                        k: f[k]
                        for k in (
                            "frame_id",
                            "video_id",
                            "channel_id",
                            "watch_at",
                            "within_video_weight",
                        )
                    },
                    "roles": scope,
                    "classified_diners": len(group),
                    "mixed_in_frame": int(bool(judgments)),
                    "same_party": int("same" in judgments),
                    "party_unclear": int(
                        "same" not in judgments and "unclear" in judgments
                    ),
                }
            )
        moments.extend(rows)
        for denominator, minimum in [
            ("readable", 0),
            ("one_or_more", 1),
            ("two_or_more", 2),
        ]:
            subset = [r for r in rows if r["classified_diners"] >= minimum]
            total = sum(float(r["within_video_weight"]) for r in subset)
            for event in ("mixed_in_frame", "same_party", "party_unclear"):
                yes = [r for r in subset if r[event]]
                weighted = sum(float(r["within_video_weight"]) for r in yes)
                intervals = {}
                for field, groups_in_draw in clusters.items():
                    _, low, high = cluster_interval(
                        subset, groups_in_draw, field, event, 1
                    )
                    stem = field.removesuffix("_id")
                    intervals.update({f"{stem}_low95": low, f"{stem}_high95": high})
                results.append(
                    {
                        "roles": scope,
                        "denominator": denominator,
                        "event": event,
                        "event_frames": len(yes),
                        "eligible_frames": len(subset),
                        "event_videos": len({r["video_id"] for r in yes}),
                        "eligible_videos": len({r["video_id"] for r in subset}),
                        "weighted_percent": 100 * weighted / total if total else None,
                        **intervals,
                    }
                )
    out.mkdir(exist_ok=True, parents=True)
    table(out / "party_frames.csv", moments, moments[0])
    table(out / "party_estimates.csv", results, results[0])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("data", "reviews"):
        parser.add_argument(name, type=Path)
    parser.add_argument("out", type=Path, nargs="?")
    parser.add_argument("--queue", action="store_true")
    parser.add_argument("--seed", type=Path)
    args = parser.parse_args()
    if args.queue:
        review_queue(args.data, args.reviews, args.seed)
    elif args.out is not None and not args.seed:
        summarize(args.data, args.reviews, args.out)
    else:
        parser.error(
            "Supply an output folder to summarize, or use --queue to prepare pair reviews"
        )
