#!/usr/bin/env bash
# loki-watchtower serve 相当をPyInstallerで単体バイナリにビルドし、Tauriのサイドカー
# 命名規則(<name>-<target-triple>)で gui/src-tauri/binaries/ に配置する。
#
# デスクトップアプリ(gui/)が起動時にこのバイナリを子プロセスとして起動する
# (docs/HANDOFF.md参照)。エンドユーザーはPython/venvのセットアップ不要になる。
#
# 実行方法: ./scripts/build-sidecar.sh
# 前提: リポジトリ直下の .venv に pyinstaller が入っていること
#       (source .venv/bin/activate && pip install pyinstaller)。
#       gui/src-tauri をビルドするためのRust(rustc)が入っていること
#       (ターゲットトリプルの特定に使う。サイドカー自体はRustを使わない)。
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
VENV_PY="$REPO_DIR/.venv/bin/python"

if [ ! -x "$VENV_PY" ]; then
    echo "[エラー] $VENV_PY が見つかりません。先に以下を実行してください:" >&2
    echo "  python3 -m venv .venv && source .venv/bin/activate && pip install -e \".[test]\"" >&2
    exit 1
fi

if ! "$VENV_PY" -m PyInstaller --version >/dev/null 2>&1; then
    echo "[エラー] PyInstallerが見つかりません。以下を実行してください:" >&2
    echo "  $VENV_PY -m pip install pyinstaller" >&2
    exit 1
fi

if ! command -v rustc >/dev/null 2>&1; then
    echo "[エラー] rustcが見つかりません(ターゲットトリプルの特定に使います)。" >&2
    exit 1
fi
TARGET_TRIPLE="$(rustc -vV | sed -n 's/^host: //p')"

BIN_NAME="loki-watchtower-server"
OUT_DIR="$REPO_DIR/gui/src-tauri/binaries"
BUILD_DIR="$REPO_DIR/build/pyinstaller"
mkdir -p "$OUT_DIR"

cd "$REPO_DIR"
"$VENV_PY" -m PyInstaller \
    --name "$BIN_NAME" \
    --onefile \
    --add-data "$REPO_DIR/web:web" \
    --hidden-import uvicorn.loops.auto \
    --hidden-import uvicorn.protocols.http.auto \
    --hidden-import uvicorn.protocols.http.h11_impl \
    --hidden-import uvicorn.protocols.websockets.auto \
    --hidden-import uvicorn.lifespan.on \
    --distpath "$BUILD_DIR/dist" \
    --workpath "$BUILD_DIR/work" \
    --specpath "$BUILD_DIR" \
    --noconfirm \
    scripts/sidecar_entrypoint.py

cp "$BUILD_DIR/dist/$BIN_NAME" "$OUT_DIR/${BIN_NAME}-${TARGET_TRIPLE}"

echo
echo "サイドカーバイナリを生成しました: $OUT_DIR/${BIN_NAME}-${TARGET_TRIPLE}"
