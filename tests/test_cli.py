import unittest

from loki_watchtower.cli import build_parser
from loki_watchtower.config import Config


class BuildParserTest(unittest.TestCase):
    def test_serve_defaults_match_config(self):
        args = build_parser().parse_args(["serve"])

        self.assertEqual(args.command, "serve")
        self.assertEqual(args.host, Config.host)
        self.assertEqual(args.port, Config.port)

    def test_serve_accepts_custom_host_and_port(self):
        args = build_parser().parse_args(["serve", "--host", "0.0.0.0", "--port", "9999"])

        self.assertEqual(args.host, "0.0.0.0")
        self.assertEqual(args.port, 9999)

    def test_version_flag_exits_zero(self):
        with self.assertRaises(SystemExit) as cm:
            build_parser().parse_args(["--version"])

        self.assertEqual(cm.exception.code, 0)

    def test_missing_subcommand_is_rejected(self):
        with self.assertRaises(SystemExit) as cm:
            build_parser().parse_args([])

        self.assertNotEqual(cm.exception.code, 0)

    def test_unknown_subcommand_is_rejected(self):
        with self.assertRaises(SystemExit) as cm:
            build_parser().parse_args(["not-a-real-command"])

        self.assertNotEqual(cm.exception.code, 0)


if __name__ == "__main__":
    unittest.main()
