import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from mw_youtube.muse_budget import exposure  # noqa: E402


class ExposureTest(unittest.TestCase):
    def test_only_confirmed_usage_releases_a_reservation(self):
        settled = {
            "status": "valid",
            "rates_usd_per_million": {"input": 0.1, "cached": 0.002, "output": 0.2},
            "usage": {
                "prompt_tokens": 3000,
                "completion_tokens": 1000,
                "prompt_tokens_details": {"cached_tokens": 2000},
            },
            "estimated_cost_usd": 0.000304,
            "charged_bound_usd": 0.0005,
        }
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "success.json").write_text(json.dumps(settled))
            for status in ("reserved", "abandoned", "unknown_outcome", "failed"):
                (folder / f"{status}.json").write_text(
                    json.dumps({"status": status, "charged_bound_usd": 0.08})
                )
            self.assertAlmostEqual(exposure(folder), 0.320304)
            settled["usage"]["prompt_tokens_details"]["cached_tokens"] = 3001
            (folder / "success.json").write_text(json.dumps(settled))
            with self.assertRaises(ValueError):
                exposure(folder)
