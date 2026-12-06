"""Collect the four city snapshots, resuming at the next Pacific quota reset."""

import argparse
import os
import subprocess
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

PACIFIC = ZoneInfo("America/Los_Angeles")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gcloud-key", required=True, help="Cloud key resource name")
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[1]
    while True:
        key = subprocess.check_output(
            [
                "gcloud",
                "services",
                "api-keys",
                "get-key-string",
                args.gcloud_key,
                "--format=value(keyString)",
            ],
            text=True,
        ).strip()
        if not key:
            raise SystemExit("Google Cloud returned no key")
        run = subprocess.run(
            ["make", "city-discovery"],
            cwd=repo,
            env={**os.environ, "YOUTUBE_API_KEY": key},
            capture_output=True,
            text=True,
        )
        print(run.stdout, end="", flush=True)
        print(run.stderr, end="", flush=True)
        if run.returncode == 0:
            return
        if "Search Queries per minute" in run.stderr:
            print("Minute quota reached; resuming in 65 seconds.", flush=True)
            time.sleep(65)
            continue
        if "Search Queries per day" not in run.stderr:
            raise SystemExit(run.returncode)
        now = datetime.now(PACIFIC)
        reset = (now + timedelta(days=1)).replace(
            hour=0, minute=2, second=0, microsecond=0
        )
        print("Next quota window:", reset.isoformat(), flush=True)
        time.sleep(max(0, reset.timestamp() - time.time()))


if __name__ == "__main__":
    main()
