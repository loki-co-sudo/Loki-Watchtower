"""Loki Watchtower CLI エントリポイント。

`serve`サブコマンドはdocs/ROADMAP.md Phase 1〜4(T1-2/T1-3/T3-1/T4-2)まで実装済み。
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

    p_serve = sub.add_parser("serve", help="APIサーバーをループバックで起動する")
    p_serve.add_argument("--host", default=Config.host)
    p_serve.add_argument("--port", type=int, default=Config.port)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "serve":
        import uvicorn

        from .ai_edr_client import load_ai_edr_token
        from .api import build_app
        from .auth import generate_and_write_token

        config = Config(host=args.host, port=args.port)
        token = generate_and_write_token()
        app = build_app(config, token)
        url = f"http://{config.host}:{config.port}/?token={token}"
        print(f"Loki Watchtower: 以下のURLをブラウザで開いてください(トークン付き)。", file=sys.stderr)
        print(f"  {url}", file=sys.stderr)
        if load_ai_edr_token() is None:
            print(
                "  (ai-edr control APIのトークンが見つからないため、ai-edr連携パネルは無効です)",
                file=sys.stderr,
            )
        uvicorn.run(app, host=config.host, port=config.port)
        return 0

    print(f"[未実装] '{args.command}' はまだ実装されていません。docs/ROADMAP.md を参照してください。", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
