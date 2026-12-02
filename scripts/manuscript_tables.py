"""Generate the manuscript's sample descriptions and pilot estimates from frozen rows."""

import argparse
import json
from collections import Counter
from pathlib import Path

from sample_profile import profile
from summarize_dining import APPARENT
from summarize_dining import estimates as estimate_shares

from mw_youtube.records import read, save


def generate(snapshot, target, out):
    run = snapshot / "runs" / f"delhi{target}_per_minute"
    manifest = run / "selected.csv"
    frozen = manifest.exists()
    if not frozen:
        manifest = run / "verified_so_far.csv"
    pilot = snapshot / "selected_30.csv"
    catalog = snapshot / "video_metadata.jsonl"
    selected = read(manifest)
    party_data = snapshot / "analysis" / "delhi30_apparent_diners" / "muse"
    all_diners = snapshot / "analysis" / f"delhi{target}_apparent_diners" / "muse"
    coded = (
        all_diners if frozen and (all_diners / "spend.json").exists() else party_data
    )
    analysis_manifest = manifest if coded == all_diners else pilot
    summary, original = (
        profile(path, catalog) for path in (manifest, analysis_manifest)
    )
    frames = read(coded / "frames.csv")
    people = read(coded / "sightings.csv")
    estimates = {
        (r["population"], r["roles"], r["frame_quality"]): r
        for r in estimate_shares(frames, people, ("all_visible", *APPARENT))
        if r["venue"] == "all"
    }
    pilot_ids = {r["video_id"] for r in read(analysis_manifest)}
    if {r["video_id"] for r in frames} != pilot_ids:
        raise ValueError("Annotation roster and pilot selection disagree")
    receipts = [
        snapshot / "frames" / "per_minute" / r["video_id"] / "complete.json"
        for r in selected
    ]
    counts = {
        p.parent.name: len(json.loads(p.read_text())["frames"])
        for p in receipts
        if p.is_file()
    }
    pilot_counts = [n for vid, n in counts.items() if vid in pilot_ids]
    if (
        len(pilot_counts) != len(pilot_ids)
        or sum(pilot_counts) != len(frames)
        or len({r["frame_id"] for r in frames}) != len(frames)
    ):
        raise ValueError("Pilot image receipts and coded frame coverage disagree")
    discovery = json.loads((snapshot / "result.json").read_text())
    primary = estimates["apparent_diner", "everyone", "readable"]
    visible = estimates["all_visible", "everyone", "readable"]
    body = []
    for label, r in [
        ("Everyone visible", visible),
        ("Apparent diners at a food venue", primary),
        (
            "Omit apparent hosts",
            estimates["apparent_diner", "exclude_hosts", "readable"],
        ),
        ("Omit vendors", estimates["apparent_diner", "exclude_vendors", "readable"]),
        ("Omit both", estimates["apparent_diner", "exclude_both", "readable"]),
    ]:
        body.append(
            " & ".join(
                [
                    label,
                    str(r["n_women"]),
                    str(r["n_men"]),
                    f"{float(r['percent_women']):.1f}",
                    f"{float(r['video_low95']):.1f}--{float(r['video_high95']):.1f}",
                ]
            )
            + r" \\"
        )
    sample = []
    for label, a, b in [
        ("Eligible uploads", original["uploads"], summary["uploads"]),
        ("Distinct channels", original["channels"], summary["channels"]),
        (
            "Channels contributing one upload",
            original["single_upload_channels"],
            summary["single_upload_channels"],
        ),
        (
            "Uploads with publisher coordinates",
            original["publisher_coordinates"],
            summary["publisher_coordinates"],
        ),
        (
            "Uploads with a reported filming date",
            original["recording_dates_supplied"],
            summary["recording_dates_supplied"],
        ),
        (
            "Distinct publication dates",
            len({r["published_utc"][:10] for r in read(analysis_manifest)}),
            len({r["published_utc"][:10] for r in selected}),
        ),
        ("Sampled images", f"{sum(pilot_counts):,}", f"{sum(counts.values()):,}"),
    ]:
        sample.append(f"{label} & {a} & {b}" + r" \\")
    published = sorted(r["published_utc"][:10] for r in selected)
    without_both = estimates["apparent_diner", "exclude_both", "readable"]
    confirmed_roles = estimates[
        "apparent_diner", "confirmed_nonhosts_nonvendors", "readable"
    ]
    with_drinks = estimates["including_personal_drinks", "everyone", "readable"]
    countable = estimates["apparent_diner", "everyone", "countable"]
    classified = int(primary["n_women"]) + int(primary["n_men"])
    raw_share = 100 * int(primary["n_women"]) / classified
    macros = dict(
        PilotUploads=original["uploads"],
        PilotChannels=original["channels"],
        PilotFrames=len(frames),
        PilotWomen=primary["n_women"],
        PilotMen=primary["n_men"],
        PilotWomenShare=f"{float(primary['percent_women']):.1f}",
        OverallShare=f"{float(visible['percent_women']):.1f}",
        ExcludedShare=f"{float(without_both['percent_women']):.1f}",
        KnownWomen=confirmed_roles["n_women"],
        KnownMen=confirmed_roles["n_men"],
        KnownVideos=confirmed_roles["contributing_videos"],
        WithDrinks=f"{float(with_drinks['percent_women']):.1f}",
        RawShare=f"{raw_share:.1f}",
        Contributing=primary["contributing_videos"],
        UnclearGender=primary["n_gender_unclear"],
        UnclearAge=primary["n_age_unclear"],
        CompleteFrames=sum(r["quality"] == "countable" for r in frames),
        CountableShare=f"{float(countable['percent_women']):.1f}",
        FirstDate=published[0],
        LastDate=published[-1],
        CurrentUploads=summary["uploads"],
        SampleChannels=summary["channels"],
        PartyReviewUploads=len(read(pilot)),
        Searches=discovery["searches"],
        Hits=f"{discovery['hits']:,}",
        Candidates=f"{discovery['candidates']:,}",
        CandidateChannels=discovery["channels"],
    )
    party = {
        (r["roles"], r["denominator"], r["event"]): r
        for r in read(party_data / "party_estimates.csv")
    }
    for scope, prefix_name in [("everyone", "All"), ("exclude_both", "Filtered")]:
        for event, label in [
            ("mixed_in_frame", "Mixed"),
            ("same_party", "Together"),
            ("party_unclear", "Unclear"),
        ]:
            row = party[scope, "two_or_more", event]
            macros[prefix_name + label] = row["event_frames"]
            macros[prefix_name + label + "Percent"] = (
                f"{float(row['weighted_percent']):.1f}"
            )
            macros[prefix_name + "Opportunity"] = row["eligible_frames"]
            macros[prefix_name + label + "Videos"] = row["event_videos"]
    opportunities = [
        r
        for r in read(party_data / "party_frames.csv")
        if r["roles"] == "everyone" and int(r["classified_diners"]) >= 2
    ]
    positive = [r for r in opportunities if r["same_party"] == "1"]
    contributions = Counter(r["video_id"] for r in positive)
    top_id, top_n = contributions.most_common(1)[0]
    remainder = [r for r in opportunities if r["video_id"] != top_id]
    remaining_yes = [r for r in remainder if r["same_party"] == "1"]
    mixed = [r for r in opportunities if r["mixed_in_frame"] == "1"]

    def weight(rows):
        return sum(float(r["within_video_weight"]) for r in rows)

    small_numbers = "zero one two three four five six seven eight nine".split()
    for name, n in (
        ("PartyFramesWords", len(positive)),
        ("PartyVideosWords", len(contributions)),
        ("MostPartyWords", top_n),
    ):
        macros[name] = small_numbers[n] if n < len(small_numbers) else str(n)
    macros.update(
        MostPartyFrames=top_n,
        OtherPartyFrames=len(remaining_yes),
        OtherPartyDen=len(remainder),
        OtherPartyShare=f"{100 * weight(remaining_yes) / weight(remainder):.1f}",
        AmongMixedShare=f"{100 * weight(positive) / weight(mixed):.1f}",
    )
    macros["TogetherAllMealsPercent"] = (
        f"{float(party['everyone', 'one_or_more', 'same_party']['weighted_percent']):.1f}"
    )
    macros["ProjectedInternationalImages"] = (
        f"{round(400 * sum(counts.values()) / len(counts)):,}"
    )
    macros["ProjectedQualifyingPerCity"] = round(
        100
        * sum(counts.values())
        / len(counts)
        * int(macros["AllOpportunity"])
        / len(read(party_data / "frames.csv"))
    )
    out.mkdir(parents=True, exist_ok=True)
    save(
        out / "numbers.tex",
        "".join(f"\\newcommand{{\\{k}}}{{{v}}}\n" for k, v in macros.items()),
    )
    save(out / "results.tex", "\n".join(body) + "\n")
    save(out / "sample.tex", "\n".join(sample) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("snapshot", type=Path)
    p.add_argument("--target", type=int, default=137)
    p.add_argument("--output", type=Path, default=Path("ms/generated"))
    args = p.parse_args()
    generate(args.snapshot, args.target, args.output)
