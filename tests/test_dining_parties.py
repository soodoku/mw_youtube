import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from dining_parties import REVIEW_FIELDS, review_queue, summarize  # noqa: E402

from mw_youtube.records import read, table  # noqa: E402


class DiningPartyTest(unittest.TestCase):
    def test_host_exclusion_rechecks_the_remaining_pair(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            frame = dict(
                frame_id="f",
                video_id="v",
                channel_id="channel",
                watch_at="source",
                quality="countable",
                within_video_weight=1,
            )
            table(root / "frames.csv", [frame], frame)
            rows = []
            for i, gender, role in [
                (1, "woman", "not_host"),
                (2, "man", "apparent_host"),
                (3, "man", "not_host"),
            ]:
                rows.append(
                    dict(
                        **frame,
                        person_id=str(i),
                        group=gender,
                        role="patron",
                        host_status=role,
                        meal_evidence="own_food_in_hand",
                        dining_venue="food_venue",
                        jpeg_sha256="digest",
                        cue=str(i),
                    )
                )
            table(root / "sightings.csv", rows, rows[0])
            reviews = root / "reviews.csv"
            review_queue(root, reviews)
            with self.assertRaises(ValueError):
                summarize(root, reviews, root)
            records = read(reviews)
            for r in records:
                r.update(
                    relationship="same" if r["man_id"] == "2" else "separate",
                    visible_evidence="observed",
                    reviewer="test",
                )
            table(
                reviews, records, [*REVIEW_FIELDS, "watch_at", "woman_cue", "man_cue"]
            )
            summarize(root, reviews, root)
            everyone, filtered = read(root / "party_frames.csv")
            self.assertEqual(
                (
                    everyone["same_party"],
                    filtered["same_party"],
                    filtered["mixed_in_frame"],
                ),
                ("1", "0", "1"),
            )
