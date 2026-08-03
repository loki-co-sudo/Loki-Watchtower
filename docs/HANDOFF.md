# 引き継ぎメモ

このファイルは、次のセッション/エージェントが作業を続けるための一時的な引き継ぎメモです。
恒久的な仕様は README.md、将来の機能開発計画は ROADMAP.md を参照してください。

## 状況(2026-08-04時点)

- `loki_watchtower/sources.py`(ログの読み込み・正規化)のみ実装・テスト済み。
  API(`api.py`)とWeb UI(`web/`)は未実装。
- 次にやること: `docs/ROADMAP.md` の **Phase 1 T1-2(一覧表示API)** から着手する。
- ai-edrの監査ログの実際のパスは `~/projects/Loki-Hearing/ai-edr/agent_controller/config.yaml`
  の `audit.log_path`(既定 `./ai_edr_audit.log.jsonl`、agent_controllerディレクトリからの相対パス)
  を見て解決すること。Loki Protectionのログは固定パス `/var/log/loki-protection.log`
  (root書き込み。一般ユーザーで読めるかは実機で要確認)。

## 未決定事項(実装前に判断が必要)

- Loki Protectionのログファイルをroot以外が読めない場合の対処
  (T1-2着手時に実機で権限を確認し、読めなければ`loki-protection`グループへの参加を
  案内する等、ai-edrのトークンファイルと同じ解決パターンを検討する)。
- T2-2の「相関表示」の時間窓(既定案10秒)は仮値。実装時に実データで調整してよい。
