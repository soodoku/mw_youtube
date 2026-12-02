import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from mw_youtube.muse import complete  # noqa: E402


class GatewayRetryTest(unittest.TestCase):
    def test_only_gateway_responses_receive_a_distinct_retry_key(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.dict(
                sys.modules, {"museclient": SimpleNamespace(ResponseError=ValueError)}
            ),
        ):
            folder = Path(directory)
            client = Mock()
            client.folder_for.return_value = folder
            (folder / "response.json").write_text('{"status":502}')
            client.complete.side_effect = [ValueError(), "answer"]
            self.assertEqual(
                complete(client, [], {}, key_extra={"frame": "a"}, with_call=True),
                "answer",
            )
            self.assertEqual(
                client.complete.call_args.kwargs["key_extra"],
                {"frame": "a", "gateway_retry_of": folder.name},
            )
            (folder / "response.json").write_text('{"status":403}')
            client.complete.reset_mock()
            client.complete.side_effect = ValueError()
            with self.assertRaises(ValueError):
                complete(client, [], {}, key_extra={"frame": "a"})
            self.assertEqual(client.complete.call_count, 1)
