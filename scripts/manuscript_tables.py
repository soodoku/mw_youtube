"""Generate the manuscript's sample descriptions and estimates from frozen rows."""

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
    pilot = snapshot / "selected_30.csv"
    catalog = snapshot / "video_metadata.jsonl"
    selected = read(manifest)
    party_data = snapshot / "analysis" / f"delhi{target}_apparent_diners" / "muse"
    summary = profile(manifest, catalog)
    frames = read(party_data / "frames.csv")
    people = read(party_data / "sightings.csv")
    estimates = {
        (r["population"], r["roles"], r["frame_quality"]): r
        for r in estimate_shares(frames, people, ("all_visible", *APPARENT))
        if r["venue"] == "all"
    }
    selected_ids = {r["video_id"] for r in selected}
    if {r["video_id"] for r in frames} != selected_ids:
        raise ValueError("Annotation roster and frozen selection disagree")
    receipts = [
        snapshot / "frames" / "per_minute" / r["video_id"] / "complete.json"
        for r in selected
    ]
    counts = {
        p.parent.name: len(json.loads(p.read_text())["frames"])
        for p in receipts
        if p.is_file()
    }
    if (
        counts.keys() != selected_ids
        or sum(counts.values()) != len(frames)
        or len({r["frame_id"] for r in frames}) != len(frames)
    ):
        raise ValueError("Image receipts and coded frame coverage disagree")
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
    city_diners = []
    city_parties = []
    diner_shares = {}
    shared_frames = 0
    shared_videos = 0
    opportunities_total = 0
    channels = set()
    videos = set()
    publication_days = set()
    image_total = 0
    filming_dates = 0
    local_search_only = {}
    for city in ("delhi", "dhaka", "ho_chi_minh_city", "karachi", "london"):
        folder = snapshot.with_name(city + snapshot.name.removeprefix("delhi"))
        size = target if city == "delhi" else 100
        selection = folder / "runs" / f"{city}{size}_per_minute" / "selected.csv"
        city_rows = read(selection)
        stats = profile(selection, folder / "video_metadata.jsonl")
        ids = {r["video_id"] for r in city_rows}
        if len(ids) != size or videos & ids or stats["study_cities"] != {city: size}:
            raise ValueError(f"Unexpected size, city or overlap in {selection}")
        videos.update(ids)
        channels.update(r["channel_id"] for r in stats["channel_counts"])
        filming_dates += stats["recording_dates_supplied"]
        routes = {vid: set() for vid in ids}
        for hit in read(folder / "search_hits.csv"):
            if hit["video_id"] in ids and hit["in_requested_window"] == "1":
                routes[hit["video_id"]].add(hit["query_language"])
        if not all(routes.values()):
            raise ValueError(f"Selected video without an in-window hit in {folder}")
        local_search_only[city] = sum("en" not in langs for langs in routes.values())
        if city == "delhi":
            languages = routes
        receipt_dir = folder / "frames" / "per_minute"
        city_images = sum(
            len(json.loads((receipt_dir / vid / "complete.json").read_text())["frames"])
            for vid in ids
        )
        image_total += city_images
        city_days = {r["published_utc"][:10] for r in city_rows}
        publication_days.update(city_days)
        values = [
            city.replace("_", " ").title(),
            size,
            f"{city_images:,}",
            stats["channels"],
            stats["single_upload_channels"],
            len(city_days),
            stats["recording_dates_supplied"],
            stats["publisher_coordinates"],
        ]
        city_data = folder / "analysis" / f"{city}{size}_apparent_diners" / "muse"
        scene_rows = read(city_data / "frames.csv")
        if (
            {r["video_id"] for r in scene_rows} != ids
            or len({r["frame_id"] for r in scene_rows}) != city_images
            or len(scene_rows) != city_images
        ):
            raise ValueError(f"Incomplete coded selection in {city_data}")
        estimates_by_scope = {
            (r["population"], r["roles"]): r
            for r in read(city_data / "estimates.csv")
            if r["venue"] == "all" and r["frame_quality"] == "readable"
        }
        diners = estimates_by_scope["apparent_diner", "everyone"]
        diner_shares[city] = float(diners["percent_women"])
        all_share = estimates_by_scope["all_visible", "everyone"]["percent_women"]
        filtered = estimates_by_scope["apparent_diner", "exclude_both"]["percent_women"]
        cells = [
            values[0],
            f"{float(all_share):.1f}",
            str(diners["n_women"]),
            str(diners["n_men"]),
            f"{diner_shares[city]:.1f}",
            f"{float(diners['video_low95']):.1f}--{float(diners['video_high95']):.1f}",
            f"{float(filtered):.1f}",
        ]
        city_diners.append(" & ".join(cells) + r" \\")
        party_rows = {
            (r["roles"], r["event"]): r
            for r in read(city_data / "party_estimates.csv")
            if r["denominator"] == "two_or_more"
        }
        same = party_rows["everyone", "same_party"]
        shared_frames += int(same["event_frames"])
        shared_videos += int(same["event_videos"])
        opportunities_total += int(same["eligible_frames"])
        mixed = party_rows["everyone", "mixed_in_frame"]
        remaining = party_rows["exclude_both", "same_party"]
        cells = [
            values[0],
            same["eligible_frames"],
            mixed["event_frames"],
            same["event_frames"],
            same["event_videos"],
            f"{float(same['weighted_percent']):.1f}",
            f"{float(same['video_low95']):.1f}--{float(same['video_high95']):.1f}",
            f"{float(remaining['weighted_percent']):.1f}",
        ]
        city_parties.append(" & ".join(cells) + r" \\")
        sample.append(" & ".join(map(str, values)) + r" \\")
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
        PilotUploads=summary["uploads"],
        PilotFrames=f"{len(frames):,}",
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
        VisibleUnclear=f"{int(visible['n_gender_unclear']):,}",
        UnclearGender=primary["n_gender_unclear"],
        UnclearAge=primary["n_age_unclear"],
        CompleteFrames=sum(r["quality"] == "countable" for r in frames),
        CountableShare=f"{float(countable['percent_women']):.1f}",
        FirstDate=published[0],
        LastDate=published[-1],
        CurrentUploads=summary["uploads"],
        AllCityUploads=len(videos),
        SharedAcrossCities=shared_frames,
        SharedVideoTotal=shared_videos,
        OpportunitiesAcrossCities=opportunities_total,
        AllPublicationDays=len(publication_days),
        AllCityChannels=len(channels),
        AllCityImages=f"{image_total:,}",
        FilmingDatesSupplied=filming_dates,
        BanglaOnly=local_search_only["dhaka"],
        VietnameseOnly=local_search_only["ho_chi_minh_city"],
        UrduOnly=local_search_only["karachi"],
        SampleChannels=summary["channels"],
        LargestChannelUploads=summary["channel_counts"][0]["uploads"],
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
    shared = party["everyone", "two_or_more", "same_party"]
    macros["PartyLow"] = f"{float(shared['video_low95']):.1f}"
    macros["PartyHigh"] = f"{float(shared['video_high95']):.1f}"
    opportunities = [
        r
        for r in read(party_data / "party_frames.csv")
        if r["roles"] == "everyone" and int(r["classified_diners"]) >= 2
    ]
    positive = [r for r in opportunities if r["same_party"] == "1"]
    contributions = Counter(r["video_id"] for r in positive)
    top_channel, top_n = Counter(r["channel_id"] for r in positive).most_common(1)[0]
    remainder = [r for r in opportunities if r["channel_id"] != top_channel]
    remaining_yes = [r for r in remainder if r["same_party"] == "1"]
    top_title = next(
        r["channel_title"]
        for r in summary["channel_counts"]
        if r["channel_id"] == top_channel
    )
    macros["PartyChannel"] = (
        top_title.replace("&", r"\&").replace("_", r"\_").replace("%", r"\%")
    )
    pilot_ids = {r["video_id"] for r in read(pilot)}
    nested = [r for r in positive if r["video_id"] in pilot_ids]
    macros["NestedFrames"] = len(nested)
    macros["NestedVideos"] = len({r["video_id"] for r in nested})
    mixed = [r for r in opportunities if r["mixed_in_frame"] == "1"]

    def weight(rows):
        return sum(float(r["within_video_weight"]) for r in rows)

    english_ids = {vid for vid, langs in languages.items() if "en" in langs}
    english_opportunities = [r for r in opportunities if r["video_id"] in english_ids]
    english_positive = [r for r in english_opportunities if r["same_party"] == "1"]
    english_diners = next(
        row
        for row in estimate_shares(
            [r for r in frames if r["video_id"] in english_ids],
            [r for r in people if r["video_id"] in english_ids],
            ("apparent_diner",),
        )
        if (row["roles"], row["venue"], row["frame_quality"])
        == ("everyone", "all", "readable")
    )
    english_share = 100 * weight(english_positive) / weight(english_opportunities)
    macros.update(
        EnglishUploads=len(english_ids),
        EnglishAndHindi=sum(langs == {"en", "hi"} for langs in languages.values()),
        HindiAlone=sum(langs == {"hi"} for langs in languages.values()),
        EnglishDinerShare=f"{english_diners['percent_women']:.1f}",
        EnglishShared=len(english_positive),
        EnglishOpportunities=len(english_opportunities),
        EnglishPartyShare=f"{english_share:.1f}",
    )

    for direction, choose in [("Lowest", min), ("Highest", max)]:
        city = choose(diner_shares, key=diner_shares.get)
        macros[direction + "City"] = city.replace("_", " ").title()
        macros[direction + "DinerShare"] = f"{diner_shares[city]:.1f}"

    small_numbers = "zero one two three four five six seven eight nine".split()
    for name in ("NestedFrames", "NestedVideos"):
        n = macros[name]
        macros[name] = small_numbers[n] if n < len(small_numbers) else str(n)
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
    all_meals_share = party["everyone", "one_or_more", "same_party"]["weighted_percent"]
    macros["TogetherAllMealsPercent"] = f"{float(all_meals_share):.1f}"
    out.mkdir(parents=True, exist_ok=True)
    save(
        out / "numbers.tex",
        "".join(f"\\newcommand{{\\{k}}}{{{v}}}\n" for k, v in macros.items()),
    )
    save(out / "results.tex", "\n".join(body) + "\n")
    save(out / "city_parties.tex", "\n".join(city_parties) + "\n")
    save(out / "city_diners.tex", "\n".join(city_diners) + "\n")
    save(out / "sample.tex", "\n".join(sample) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("snapshot", type=Path)
    p.add_argument("--target", type=int, default=137)
    p.add_argument("--output", type=Path, default=Path("ms/generated"))
    args = p.parse_args()
    generate(args.snapshot, args.target, args.output)
