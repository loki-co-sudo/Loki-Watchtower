"""Loki Watchtower CLI エントリポイント。

現時点ではコマンドライン引数の骨格のみ。`serve`(Web UIの起動)は
docs/ROADMAP.md の T1-2/T1-3 で実装する。
"""
from __future__ import annotations

import argparse
import sys

from . import __version__
from .config import Config


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="loki-watchtower", description="Loki Watchtower")
    parser.add_argument("--version", action="version", version=f"loki-watchtower {__version__}")

    sub = parser.add_subparsers(dest="command", required=True)

    p_serve = sub.add_parser("serve", help="Web UIをローカルで起動する(未実装、T1-2/T1-3)")
    p_serve.add_argument("--host", default=Config.host)
    p_serve.add_argument("--port", type=int, default=Config.port)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    print(f"[未実装] '{args.command}' はまだ実装されていません。docs/ROADMAP.md を参照してください。", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
