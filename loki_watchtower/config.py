"""設定(ログソースのパス等)。docs/ROADMAP.md Phase 1 T1-2以降で拡充する。"""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass
class Config:
    # ai-edrの監査ログの既定パス。実際の値は ai-edr/agent_controller/config.yaml の
    # audit.log_path を見て解決すること(HANDOFF.md参照)。ここでは開発機での
    # 相対パスをそのまま既定値にしている。
    ai_edr_log_path: str = os.path.expanduser(
        "~/projects/Loki-Hearing/ai-edr/agent_controller/ai_edr_audit.log.jsonl"
    )
    loki_protection_log_path: str = "/var/log/loki-protection.log"
    host: str = "127.0.0.1"
    # 8767はrei-supervisorが常用するため使わない。
    port: int = 8768
    # ai-edrのcontrol_api(agent_controller/config.yamlのcontrol_api.host/port)。
    # 実機では127.0.0.1:8766で稼働していることを確認済み(docs/HANDOFF.md参照)。
    ai_edr_control_api_url: str = "http://127.0.0.1:8766"
