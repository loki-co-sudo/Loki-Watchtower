#!/usr/bin/env bash
# Loki Protectionのログを、Watchtowerを使うユーザーから読めるようにする(読み取りのみ)。
#
# 実行方法: sudo ./scripts/setup-log-access.sh [グループ名]   (既定: adm)
#
# 行うこと:
#   1. /etc/loki-protection/config.json に log_group_readable_group を設定する(バックアップを残す)
#   2. サービスに補助グループを追加する(CAP_CHOWNを与えずに、ローテーション後のログのグループを変えるため)
#   3. 今のログファイルのグループとモードを変える(追記専用の属性は、サービスの起動時に付け直される)
#   4. loki-protection を再起動し、動作とログの権限を確認する
# 元に戻す: バックアップを config.json へ戻し、下の DROPIN を削除して
#           systemctl daemon-reload && systemctl restart loki-protection
set -euo pipefail

GROUP="${1:-adm}"
CONFIG=/etc/loki-protection/config.json
DROPIN=/etc/systemd/system/loki-protection.service.d/log-group.conf

if [ "$(id -u)" -ne 0 ]; then
    echo "[エラー] root権限が必要です。'sudo $0' として実行してください。" >&2
    exit 1
fi
getent group "$GROUP" >/dev/null || { echo "[エラー] グループ '$GROUP' がありません。" >&2; exit 1; }
if [ -n "${SUDO_USER:-}" ] && ! id -nG "$SUDO_USER" | tr ' ' '\n' | grep -qxF "$GROUP"; then
    echo "[エラー] $SUDO_USER は '$GROUP' に入っていません。先に usermod -aG で追加し、ログインし直してください。" >&2
    exit 1
fi

LOG="$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["log_path"])' "$CONFIG")"

BACKUP="$CONFIG.bak-$(date +%Y%m%d%H%M%S)"
cp -p "$CONFIG" "$BACKUP"
python3 -I - "$CONFIG" "$GROUP" <<'PY'
import json
import sys

path, group = sys.argv[1:]
with open(path, encoding="utf-8") as f:
    config = json.load(f)
config["log_group_readable_group"] = group
with open(path, "w", encoding="utf-8") as f:
    json.dump(config, f, ensure_ascii=False, indent=2)
    f.write("\n")
PY

mkdir -p "$(dirname "$DROPIN")"
printf '[Service]\nSupplementaryGroups=%s\n' "$GROUP" > "$DROPIN"

systemctl daemon-reload
systemctl stop loki-protection
if [ -e "$LOG" ]; then
    chattr -a "$LOG" || true
    chgrp "$GROUP" "$LOG"
    chmod 0640 "$LOG"
fi
systemctl start loki-protection
sleep 3

systemctl is-active --quiet loki-protection || {
    echo "[エラー] loki-protection が起動していません。journalctl -u loki-protection を確認してください。" >&2
    echo "設定のバックアップ: $BACKUP" >&2
    exit 1
}
echo "loki-protection: 稼働中"
stat -c 'ログの権限: %A %U:%G %n' "$LOG"
echo "設定のバックアップ: $BACKUP"
