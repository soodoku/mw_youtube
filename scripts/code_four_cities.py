"""Run the two Muse passes under four cumulative city limits totaling $8."""

import argparse
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path

from mw_youtube.design import CONFIG
from mw_youtube.records import save


def code_city(city, cap, workers):
    snapshot = Path("data", f"{city}_2025_street_food")
    draw = f"{city}100_per_minute"
    run = snapshot / "runs" / draw
    analysis = snapshot / "analysis"
    index = next((analysis / draw / "uncoded").glob("*_frames.csv"))
    roster = analysis / f"{city}100_dining/muse"
    meals = analysis / f"{city}100_apparent_diners/muse"
    options = ["--cap-usd", str(cap), "--workers", str(workers)]
    commands = [
        ("code_dining_draw.py", snapshot, run / "selected.csv", *options),
        ("summarize_dining.py", index, snapshot / "coding_v5", roster),
        ("code_apparent_diners.py", snapshot, roster, *options),
        ("summarize_apparent_diners.py", snapshot, roster, meals),
        ("dining_parties.py", meals, meals / "party_pair_reviews.csv", "--queue"),
    ]
    for script, *args in commands:
        subprocess.run(
            [sys.executable, Path(__file__).with_name(script), *args], check=True
        )


def spend_report(budget):
    rows = {}
    for city, cap in budget["city_caps_usd"].items():
        snapshot = Path("data", f"{city}_2025_street_food")
        folder = snapshot / "analysis" / f"{city}100_apparent_diners" / "muse"
        summary = json.loads((folder / "spend.json").read_text(), parse_float=Decimal)
        ledger = [
            json.loads(path.read_text(), parse_float=Decimal)
            for path in (snapshot / "coding_v5/muse_ledger").glob("*.json")
        ]
        if any(r["status"] not in ("valid", "abandoned") for r in ledger):
            raise ValueError(f"Open or unrecognized call status in {city}")
        answered = [r for r in ledger if r["status"] == "valid"]
        abandoned = [r for r in ledger if r["status"] == "abandoned"]
        usage = sum(r["estimated_cost_usd"] for r in answered)
        reserve = sum(r["charged_bound_usd"] for r in abandoned)
        if (
            abs(usage - summary["cumulative_usage_usd"]) > Decimal("0.000000001")
            or abs(usage + reserve - summary["cumulative_bound_usd"])
            > Decimal("0.000000001")
            or usage + reserve > cap
        ):
            raise ValueError(f"City ledger disagrees with completed analysis in {city}")
        rows[city] = dict(
            images=summary["frames_total"],
            nonempty_images=summary["nonempty_frames_coded"],
            unanswered_calls=len(abandoned),
            estimated_usage_usd=usage,
            unanswered_reserve_usd=reserve,
            upper_bound_usd=usage + reserve,
            cap_usd=cap,
        )
    totals = {k: sum(r[k] for r in rows.values()) for k in next(iter(rows.values()))}
    report = {"model": budget["model"], "total": totals, "by_city": rows}
    save(
        Path("data/muse_four_city_spend.json"),
        json.dumps(report, indent=2, default=float) + "\n",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers-per-city", type=int, default=5)
    parser.add_argument("--city", help="Resume only this city's ledger")
    parser.add_argument(
        "--report-only",
        action="store_true",
        help="Summarize all four completed ledgers without sending requests",
    )
    args = parser.parse_args()
    budget = json.loads(
        (CONFIG / "muse_four_city_budget.json").read_text(), parse_float=Decimal
    )
    caps = budget["city_caps_usd"]
    if sum(caps.values()) != budget["total_usd"] or min(caps.values()) <= 0:
        parser.error("City caps must partition the authorized budget")
    for book in ["stall_frame_codebook_v5.json", "apparent_diner.json"]:
        if json.loads((CONFIG / book).read_text())["model"] != budget["model"]:
            parser.error("Codebook model differs from authorized model")
    cities = [args.city] if args.city else list(caps)
    if any(c not in caps for c in cities) or args.workers_per_city < 1:
        parser.error("Unknown city or invalid worker count")
    if args.report_only and args.city:
        parser.error("The spending report covers all four cities")
    if not args.report_only:
        with ThreadPoolExecutor(max_workers=len(cities)) as pool:
            futures = [
                pool.submit(code_city, c, caps[c], args.workers_per_city)
                for c in cities
            ]
            for future in futures:
                future.result()
    if not args.city:
        spend_report(budget)
