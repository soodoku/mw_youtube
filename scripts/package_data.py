"""Assemble the public analysis tables and their dictionaries with project-relative paths."""

import argparse
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile

from mw_youtube.records import read


def package(snapshot, target, output):
    selected = snapshot / "runs" / f"delhi{target}_per_minute" / "selected.csv"
    if len(read(selected)) != target:
        raise ValueError("A complete selection is required")
    draw = snapshot / "analysis" / f"delhi{target}_per_minute" / "uncoded"
    pilot = snapshot / "analysis" / "delhi30_apparent_diners" / "muse"
    files = [
        selected,
        selected.with_name("sample_profile.json"),
        snapshot / "selected_30.csv",
        *draw.glob("*.csv"),
        *pilot.glob("*.csv"),
        *Path("config").glob("*.json"),
    ]
    baseline = selected.with_name("baseline_37.csv")
    if baseline.exists():
        files.append(baseline)
    analyzed = snapshot / "analysis" / f"delhi{target}_apparent_diners" / "muse"
    if analyzed != pilot:
        files.extend(
            analyzed / name
            for name in (
                "frames.csv",
                "sightings.csv",
                "estimates.csv",
                "party_pair_reviews.csv",
                "party_frames.csv",
                "party_estimates.csv",
                "spend.json",
            )
        )
        files.append(
            snapshot / "analysis" / f"delhi{target}_dining" / "muse" / "spend.json"
        )
    with NamedTemporaryFile(dir=output.parent, delete=False) as temporary:
        tmp = Path(temporary.name)
    try:
        with ZipFile(tmp, "w", compression=ZIP_DEFLATED) as z:
            for path in sorted(set(files)):
                z.write(path, path.resolve().relative_to(Path.cwd()))
        with ZipFile(tmp) as z:
            if z.testzip():
                raise ValueError("The archive failed its checksum check")
        tmp.replace(output)
    finally:
        tmp.unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("target", type=int)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    package(args.snapshot, args.target, args.output)
