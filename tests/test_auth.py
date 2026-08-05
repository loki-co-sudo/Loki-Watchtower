import stat
import tempfile
import unittest
from pathlib import Path

from loki_watchtower.auth import generate_and_write_token


class GenerateAndWriteTokenTest(unittest.TestCase):
    def test_writes_token_readable_only_by_owner(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state" / "control_token"

            token = generate_and_write_token(path)

            self.assertTrue(path.exists())
            self.assertEqual(path.read_text(encoding="utf-8"), token)
            mode = stat.S_IMODE(path.stat().st_mode)
            self.assertEqual(mode, 0o600)

    def test_generates_a_new_token_each_call(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "control_token"

            first = generate_and_write_token(path)
            second = generate_and_write_token(path)

            self.assertNotEqual(first, second)


if __name__ == "__main__":
    unittest.main()
