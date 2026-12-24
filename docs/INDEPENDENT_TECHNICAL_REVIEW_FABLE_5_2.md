# Loki Watchtower 独立技術レビュー（Fable 5.2）

> **この文書の位置づけ**: 独立レビュアーによる**改善提案**であり、確定した実装指示ではない。
> 採否・優先順位はオーナーが決める。採用する項目は「実装手順」を 1 項目 = 1 タスクとして切り出せる粒度で書いてある。
> 今回のレビューではコード・設定・テストを一切変更していない（追加したのは本書のみ）。

## 1. レビュー概要

- レビュー日: 2026-11-10
- レビュアー: Claude Fable 5.2（独立技術レビュー。コード変更なし）
- 結論の要約:
  - 「読み取り専用のまとめ台帳」という目的に対して、設計は小さく適切。他ツールの状態を変更しない方針が守られている。テスト 66 件 pass。
  - 重大な問題は無い。改善点は、(1) **リクエストのたびに両ログを全文読み込む**ため、ログが育つと 3 秒ごとのポーリングが重くなること、(2) Loki Protection の `event_export` 取り込み（T4-1）が「相手側のフォーマット未確定」で止まっているが、**相手側は既に実装済み**であること、(3) 認証まわりの小さな堅牢化。
  - 2026-08-12 以降、機能コミットが無い。ecosystem の循環（観測 → 記録 → 知識化）の「横断して見る」部分を担う唯一のツールであり、(2) を進める価値がある。

## 2. 対象ブランチ・コミット・確認範囲

| 項目 | 値 |
|---|---|
| リモート | `https://github.com/loki-co-sudo/Loki-Watchtower.git`（PRIVATE） |
| デフォルトブランチ | `master` |
| レビュー対象コミット | `85b2372dd73ff6851be93eaa882d605be3b09423`（2026-08-12、`origin/master` の先頭） |
| ローカルとの差分 | ローカル `master` は 2 コミット先行（`CLAUDE.md` → `AGENTS.md` の名称変更と参照修正のみ、未 push）。実装コードに差は無い |

- 精読: `loki_watchtower/api.py`、`auth.py`、`cli.py`（該当箇所）、README 冒頭
- 構造確認: `loki_watchtower/sources.py`（関数一覧と読み込み方法）、`web/app.js`（トークンと描画箇所）、ファイル構成
- 実行した検証: `python3 -m pytest -q` → **66 passed**（警告 1 件。内容は未確認）
- 実行していない検証: サーバの起動、ブラウザ表示、Tauri デスクトップアプリ（`gui/`）のビルドと動作、`ai_edr_client.py` の実通信

## 3. プロジェクトの目的と現状

Loki Hearing（ai-edr）の監査ログと Loki Protection のログを読み、共通形式へ正規化し、時系列で 1 画面に表示する読み取り専用ツール。
FastAPI（ループバック + Bearer トークン）と静的 Web UI、Tauri のデスクトップ版を持つ。

| 区分 | 内容 |
|---|---|
| 実装済み | 2 ソースの読み込みと正規化、時系列マージ、フィルタ・検索、近接イベントの目印、Bearer 認証、ai-edr の承認待ち/隔離の参照、読めないソースの警告、デスクトップアプリ |
| 見送り（理由あり） | systemd 化（オンデマンド起動の方針） |
| ブロック中 | T4-1 Loki Protection の `event_export` 取り込み |
| 未実装 | Loki KillSwitch のイベント取り込み、Huginn への連携（ecosystem 文書で「未設計」と明記） |

## 4. 技術的な強み（変更不要と判断した部分）

1. **読み取り専用の徹底**。他ツールへの書き込み経路が無い。ai-edr の承認・却下は中継せず、参照のみ。
2. **ループバック bind + 起動ごとの使い捨てトークン**。トークンは URL から読んだ直後に `history.replaceState` でアドレスバーから消し、以後は `Authorization` ヘッダで送る。
3. **描画が `textContent` 中心**。ログ由来の文字列（イベント種別、詳細）を HTML として解釈しない。
4. **「イベントが無い」と「読めていない」の区別**（`/sources` と警告バナー）。実機で起きた問題（root 所有ログが読めない）への対応として適切。
5. **相関を断定しない**（「近くで何か起きていたかもしれない」という目印に留める）。`~/projects/AGENTS.md` の「似ているだけで原因を断定しない」と整合する。
6. **生の文字列ではなくパースした日時で並べる**（`_sort_key`）。

## 5. 重大な懸念事項

High 以上は無い。

| ID | 重要度 | 要約 | 根拠の種類 |
|---|---|---|---|
| W1 | Medium | `/events` がリクエストごとに両ログを全文読み込み・全件ソートする | コード読解 |
| W2 | Medium | T4-1 のブロック理由が現状と合っていない（Protection 側は実装済み） | リポジトリ横断の確認 |
| W3 | Low | 認証・入力まわりの小さな堅牢化（4 点） | コード読解 |

## 6. 改善推奨事項

共通の完了条件: `python3 -m pytest -q` が全件 pass。挙動を変えたら同じコミットで `README.md` を更新する。

### W1（Medium）ログの読み込みを差分化する

- **指摘内容**: `get_events`（`loki_watchtower/api.py`）は呼ばれるたびに `read_events()` を 2 回実行する。`read_events`（`sources.py` 126 行付近）は `Path(path).read_text().splitlines()` で全文を読み、全行をパースしてソートする。その後 `merge_events`、`group_by_time_window`（内部で再ソート）、`filter_events` を通し、最後に `limit` 件へ切る。Web UI は 3 秒ごとにこれを呼ぶ。
- **想定される影響**: ログは追記され続ける。例えば各 50MB になると、3 秒ごとに 100MB の読み込みと数十万行のパース・ソートが走る。表示は直近 200 件だけなのに、処理量はログ全体に比例する。監視ツール自身がマシンを重くする。ログのローテーション有無は未確認。
- **推奨する改善方針**: ソースごとに「前回読んだ位置」と「パース済みイベント」をプロセス内に保持し、増えた分だけ読む。外部の DB やインデックスは導入しない。
- **変更対象**: `loki_watchtower/sources.py`、`loki_watchtower/api.py`、`tests/test_sources.py`、`tests/test_api.py`
- **実装手順**:
  1. `sources.py` に `class IncrementalSource` を追加する。
     ```python
     class IncrementalSource:
         def __init__(self, path, source, max_events=50_000): ...
         def refresh(self) -> None: ...      # 増分を読む
         def events(self) -> list[Event]: ...  # ts 昇順のコピーを返す
     ```
     内部状態: `_offset`（バイト位置）、`_inode`、`_events`、`_partial`（改行で終わっていない末尾の断片）。
  2. `refresh()` の規則:
     - ファイルが無い／読めない → `_events` を空にし、`_offset = 0`（現行の「空リスト」と同じ結果）。
     - `os.stat` の inode が変わった、またはサイズが `_offset` より小さい（ローテーション・切り詰め）→ 状態を捨てて先頭から読み直す。
     - それ以外 → バイナリで開いて `_offset` へ seek し、末尾まで読む。`_partial` と連結し、最後の改行までを行に分けてパース、残りを `_partial` に保持する（書き込み途中の行を不完全なままパースしない）。
     - 追加分を `_events` に足した後、ts でソートし直す（追記ログはほぼ昇順のため、追加分が既存の最後より新しければソートを省略してよい）。
     - `_events` が `max_events` を超えたら古い方から捨てる。捨てた件数を `dropped` として保持する。
  3. `build_app` で 2 つの `IncrementalSource` を作り、`get_events` の冒頭で `refresh()` を呼んで `events()` を使う。`threading.Lock` で `refresh` を直列化する（FastAPI の同期エンドポイントはスレッドプールで並行実行されるため）。
  4. `/sources` の応答に `event_count` と `dropped` を追加し、`dropped > 0` のとき UI のバナーに「古いイベント N 件は表示対象外」と出す。
  5. 既存の `read_events()` は残す（テストと CLI から使われている可能性があるため。未確認）。
- **追加するテスト**（一時ファイルを使う）:
  - 3 行書く → `refresh` → 3 件。2 行追記 → `refresh` → 5 件（**2 回目に読んだバイト数が追記分だけであること**を、`_offset` の増分で assert）。
  - 改行なしの断片を書く → `refresh` → 件数が増えない。残りと改行を書く → 1 件増える。
  - ファイルを短い内容で置き換える（切り詰め）→ 先頭から読み直し、古い内容が残らない。
  - 別ファイルへ rename して同名で新規作成（inode 変更）→ 読み直す。
  - `max_events=3` で 5 行 → 3 件、`dropped == 2`。
  - ファイル削除後の `refresh` → 0 件で例外なし。
- **受入条件**: 上記テスト pass、既存 66 件 pass。`/events` の応答内容（並び順、`correlated`）が変更前と同じ（既存の `test_api.py` が維持されること）。
- **追加検証の必要性**: 実機のログサイズと、変更前後の `/events` 応答時間（`curl -w '%{time_total}'` で計測）。現状が十分速ければ（例: 50ms 未満）、本項目の優先度を下げてよい。

### W2（Medium）Loki Protection の `event_export` を取り込む（T4-1 の再開）

- **事実**: README 冒頭は「T4-1（Loki Protection の `event_export` 取り込み）は Loki Protection 側のフォーマット未確定によりブロック中」としている。一方、Loki Protection の `origin/master`（`0f74e59`）には `loki_protection/event_export.py`（55 行）と `tests/test_event_export.py` があり、設定 `event_export.enabled` / `output_path`（既定 `/var/log/loki-protection-events.jsonl`）/ `min_severity` で JSON Lines を出力する。Loki KillSwitch にも同形式を出力する `event_export.py` がある（コメントに「Loki Protection と同じ JSON Lines 形式」）。
- **想定される影響**: ブロック理由が解消済みなのに、取り込みが進んでいない。現在は Protection の通常ログ（root 書き込みで読めないことがある）をパースしており、連携用に用意された出力口を使っていない。KillSwitch のイベント（武装・解除）は一覧に出ない。
- **実装手順**:
  1. まず形式を確定する: Loki Protection の `loki_protection/event_export.py` と `tests/test_event_export.py`、Loki KillSwitch の `loki_killswitch/event_export.py` を読み、出力される 1 行の JSON のキー（タイムスタンプのキー名と形式、`event_type`、`severity`、`details`）を本リポジトリの `docs/ROADMAP.md` の T4-1 に書き写す。**推測で書かない。テストの期待値から写す。**
  2. `sources.py` に `parse_event_export_line(line, source)` を追加し、共通の `Event` 形式へ変換する。不正な行は `None`（既存の `parse_*_line` と同じ規則）。
  3. `Config` に `loki_protection_events_path` と `loki_killswitch_events_path` を追加する（既定値は各ツールの既定出力パス）。
  4. `get_events` のマージ対象に加える。`source` フィルタの `Literal` に `"loki-killswitch"` を追加する。Protection は通常ログと `event_export` の両方を読むと重複するため、**`event_export` のファイルが存在して読める場合はそちらを優先し、通常ログは読まない**（どちらを読んだかを `/sources` に出す）。
  5. `web/app.js` の `SOURCE_LABELS` とフィルタの選択肢に KillSwitch を追加する。
  6. README 冒頭の「ブロック中」を更新する。
- **追加するテスト**: 各ツールのテストから写した実例 1 行ずつを fixture にし、`Event` へ変換できること。`event_export` があるときは通常ログを読まないこと。`source=loki-killswitch` で絞り込めること。
- **受入条件**: テスト pass。README と ROADMAP が更新されている。
- **追加検証の必要性**: 実機で両ツールの `event_export` を有効にする必要がある（既定 OFF）。**これは他ツールの設定変更であり、Watchtower からは行わない**。オーナーが各ツールの設定で有効化する。出力ファイルの権限（Protection は `log_group_readable_group` で対応済みとのこと。イベントファイルにも適用されるかは未確認）。

### W3（Low）小さな堅牢化

独立した小変更。まとめて 1 PR でもよい。

1. **トークン比較を定数時間にする**。`api.py` の `require_auth` は `authorization != f"Bearer {token}"`。`hmac.compare_digest(authorization or "", f"Bearer {token}")` に変える。ループバック限定のため実害は小さいが、変更は 1 行。テスト: 既存の認証テストが pass すること。
2. **トークンファイルを最初から `0600` で作る**。`auth.py` の `generate_and_write_token` は `write_text` の後に `chmod` するため、作成から `chmod` までの間は umask 依存の権限になる。`os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)` で開いて書く形に変える。既存ファイルがある場合に備え、書き込み後の `os.chmod(path, 0o600)` は残す。テスト: 作成直後の `stat().st_mode & 0o777 == 0o600`（既存の `test_auth.py` に同等の確認があれば追加不要）。
3. **`--host` にループバック以外を指定した場合の警告**。`cli.py` は `--host` を自由に受け付ける。`127.0.0.1` / `::1` / `localhost` 以外が指定されたら、起動前に「平文 HTTP でトークンとログ内容がネットワークに流れます」と標準エラーへ出し、`--allow-remote` フラグが無ければ終了コード 2 で終了する。テスト: `--host 0.0.0.0` 単独で非 0 終了、`--allow-remote` 付きで起動処理へ進む（`uvicorn.run` をモック）。
4. **`limit` に上限を付ける**。`Query(default=200, gt=0)` を `Query(default=200, gt=0, le=5000)` に変える。テスト: `limit=5001` で 422。
5. **警告バナーの `innerHTML`**（`web/app.js` 197 行付近）。サーバが返すパス文字列を HTML に連結している。値は設定由来で信頼できるが、他の箇所と同じく DOM 生成（`strong` 要素を `createElement`、残りを `textContent`）に揃える。テスト: `tests/test_web_assets.py` に「`app.js` に `innerHTML =` で文字列連結をしている箇所が無い」ことの静的確認を足す（空にする用途の `innerHTML = ""` は除外）。

## 7. 優先順位付きの改善ロードマップ

| 順 | 項目 | 規模 | 備考 |
|---|---|---|---|
| 1 | W3 堅牢化 5 点 | 小 | 下位モデルに渡しやすい独立タスク |
| 2 | W2 `event_export` 取り込み | 中 | ecosystem の配線を 1 本つなぐ。手順 1（形式の書き写し）を必ず先に行う |
| 3 | W1 差分読み込み | 中 | 先に実機で応答時間を測り、遅い場合に行う |

CI は無い（`.github/` なし）。テストは外部依存なしで動くため、他リポジトリと同じ形（`pytest` を回すだけ）の CI を追加できる。Actions の利用枠はオーナー判断。

## 8. 推奨するテスト・検証方法

- W1 は「読み込み量が増分だけになったこと」を直接確認する（結果が同じであることの確認だけでは、差分化が効いていなくても通る）。
- W2 は相手リポジトリのテスト期待値を fixture として写す。相手側の形式が変わったら Watchtower 側のテストが古い形式のまま通り続けるため、fixture の冒頭に「写した元のコミット ID」をコメントで残す。
- 手動: `loki-watchtower serve` を起動し、トークン付き URL で一覧が出ること、URL からトークンが消えること、トークンなしの `/events` が 401 になること。

## 9. 未確認・未検証の事項

- 実機のログサイズと `/events` の応答時間（W1 の前提）。
- `ai_edr_client.py`、`gui/`（Tauri。`main.rs` 165 行、サイドカー起動）、`scripts/build-sidecar.sh` の精読と動作。
- pytest の警告 1 件の内容。
- ブラウザの `sessionStorage` / `localStorage` へのトークン保存方法（`TOKEN_STORAGE_KEY` がある。どちらに保存しているかは未確認。`localStorage` の場合、サーバ再起動で無効になるトークンが残るだけで実害は小さい）。
- Protection / KillSwitch の `event_export` の正確な JSON 形式（W2 の手順 1 で確定させる）。

## 10. 総合評価

| 観点 | 評価 | 根拠 |
|---|---|---|
| アーキテクチャ | 良 | 目的に対して最小。読み取り専用が守られている |
| 信頼性 | 良 | ソース欠如・権限エラーで落ちない。性能はログ量に比例（W1） |
| セキュリティ | 良 | ループバック + 使い捨てトークン。細部は W3 |
| テスト | 良 | 66 件。CI なし |
| ecosystem での役割 | 伸びしろあり | 連携口（`event_export`）が両側に実装済みなのに未接続（W2） |

このツールは作り直す必要がない。**W2 を行うと、KillSwitch と Protection のイベントが 1 画面に並び、
INC-20260919-001 のようなツール間の相互作用を追う作業が実際に楽になる**。Project Loki 全体の中で、少ない作業で効果が出る項目である。
