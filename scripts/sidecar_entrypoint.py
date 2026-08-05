"""PyInstallerのエントリポイント。`loki-watchtower serve`相当を直接起動する。

デスクトップアプリ(`gui/`のTauri)がサイドカーとして子プロセス起動するための
単体バイナリを作る際に使う(`scripts/build-sidecar.sh`参照)。通常のCLI利用
(`pip install -e .`しての`loki-watchtower`コマンド)には影響しない、別経路。
"""
from __future__ import annotations

import sys

from loki_watchtower.cli import main

if __name__ == "__main__":
    # サイドカーは常にAPIサーバーの起動のみを行う。--host/--port等の追加引数は
    # そのままserveサブコマンドへ転送する(Tauri側から渡された場合に対応するため)。
    sys.exit(main(["serve", *sys.argv[1:]]))
