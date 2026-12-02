import sys
import unittest
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from duration_draw import follow_reviews  # noqa: E402
from sample_frames import draw  # noqa: E402

from mw_youtube import frames_per_third  # noqa: E402


class DurationAllocation(unittest.TestCase):
    def test_boundaries_and_nested_frame_ranks(self):
        for seconds, expected in [
            (5, 3),
            (180, 3),
            (Fraction(180001, 1000), 6),
            (563, 12),
            (978, 18),
            (1800, 30),
            (34000, 30),
        ]:
            self.assertEqual(3 * frames_per_third(seconds), expected)
        t = Fraction(563261, 1000)
        bigger = draw("ZmBfCcLxi2c", "20261121", t, frames_per_third(t))
        old = draw("ZmBfCcLxi2c", "20261121", t, 2)
        self.assertEqual(old, [r for r in bigger if r["rank"] <= 2])

    def test_new_city_before_machine_screening_exists(self):
        with TemporaryDirectory() as folder:
            snapshot = Path(folder)
            for name in ("screening.csv", "footage_reviews.csv"):
                (snapshot / name).touch()
            status = {"errors": {}, "selection_final": True}
            with patch("duration_draw.run", return_value=status):
                self.assertEqual(follow_reviews(snapshot, 100), status)
