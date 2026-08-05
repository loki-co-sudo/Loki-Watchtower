# Loki Watchtower

> **現在の状態: 実装可能なタスクはPhase 4 T4-2まで完了。** ログの読み込み・正規化(T1-1)、
> 一覧表示API(T1-2)、Web UI配信(T1-3)、フィルタ・検索(T2-1)、近接イベントの
> 相関表示(T2-2)、Bearerトークン認証(T3-1)、ai-edrの承認待ち/隔離状態の参照表示(T4-2)
> まで実装・確認済み。T3-3(systemd化)はオンデマンド起動の方針により見送り、
> T4-1(Loki Protectionの`event_export`取り込み)はLoki Protection側のフォーマット
> 未確定によりブロック中(詳細はROADMAP参照)。次に着手できるタスクはPhase 2以降の
> 追加改善、またはT4-1のブロックが解消された時点でのフォローアップ。

## これは何のためのツールか(パソコン操作に詳しくない方向けの説明)

**一言でいうと、複数の監視ツールのログを1つの画面にまとめて時系列で見せてくれる「まとめ台帳」です。**

このマシンには、[Loki Hearing (ai-edr)](../Loki-Hearing/ai-edr/)(AIによるプロセス監視)と
[Loki Protection](../Loki-Protection-for-Kali-Linux/)(ネットワーク境界防御)という
2つの自作セキュリティツールが動いています。それぞれ別々にログを記録しているため、
「あるインシデントの一部始終」を追おうとすると、2つの別々のログファイルを
手作業で見比べる必要があります。

Loki Watchtowerは、この2つのログを読み込んで**時系列順に1つの画面にまとめて表示**します。
何かを検知・遮断・実行する機能は一切持たず、**見るだけの読み取り専用ツール**です。

- **何をしてくれるの?**
  - ai-edrの監査ログ(`ai_edr_audit.log.jsonl`)とLoki Protectionのログ
    (`loki-protection.log`)を読み込み、共通の形式に変換します。
  - 2つを時系列でマージして一覧表示します(`loki-watchtower serve`を起動し、
    表示されたトークン付きURLをブラウザで開くだけの簡単な画面。3秒ごとに自動更新)。
  - ソース・重要度での絞り込みや、イベント種別・詳細のキーワード検索ができます。
  - 異なるツールのイベントが10秒以内など近接して発生している場合、目印(色付きの
    左ボーダー)で「近くで何か起きていたかもしれない」ことに気づけるようにします
    (厳密な因果関係の断定はしません)。
  - 「何が最初のきっかけだったか」をさかのぼって追いやすくなります。
  - どちらかのログファイルが存在しない、または読み取り権限が無い場合(例:
    Loki Protectionのログはroot書き込みのため一般ユーザーで読めないことがある)は、
    そのソースを空として扱い、アプリ全体は落ちません。
  - ai-edr本体のcontrol APIから「承認待ちのアクション」「隔離中のファイル」も参照できます
    (読み取りのみ。承認・却下・復元はai-edr本体のGUIで行ってください)。ai-edrが未起動、
    またはトークンが見つからない場合はその旨を表示するだけで、Watchtower自体は動き続けます。

- **なぜ必要なの?**
  - 実際に、ai-edrの誤検知やLoki Protectionの誤検知を調査する際、両方のログ・
    `systemctl`・`ps`を手作業で突き合わせる場面が何度もありました。この手間を減らすためです。

## 位置づけ: 他の2ツールとの関係

**Loki Watchtowerはどちらのツールの設定・状態も変更しません**(読み取り専用)。
Loki Protectionには元々この用途のために`event_export`という連携用の出力口が
用意されており(`docs/ROADMAP.md`のPhase 4で対応予定)、ai-edrの監査ログも
そのままJSON Linesとして読める形式になっています。

| ツール | 役割 |
|---|---|
| Loki Hearing (ai-edr) | ホスト内の検知・対応(のログを出す側) |
| Loki Protection | ネットワーク境界の検知・対応(のログを出す側) |
| **Loki Watchtower** | **両方のログを読み、横断して見せる(見るだけ)** |

## 技術スタック(方針)

- **バックエンド**: Python + FastAPI(ai-edrの`agent_controller/control_api.py`と同じ構成。
  ループバックbind + Bearerトークン認証)
- **認証**: `serve`起動のたびにランダムなトークンを生成し、`~/.local/state/loki-watchtower/
  control_token`(所有者のみ読み書き可)に書き出す。`GET /events`はこのトークンを要求する。
  ai-edrのGUI(Tauri)と違いWatchtowerのフロントエンドは素のブラウザJSでローカルファイルを
  直接読めないため、`serve`起動時にコンソールへ表示される`?token=...`付きURLをブラウザで
  開いてもらう方式(Jupyter Notebookの起動時トークンURLと同じ考え方)。開いた直後にJS側で
  URLからトークンを取り除き`sessionStorage`に保持する。`web/`配下の静的ファイル自体
  (index.html/app.js/style.css)は非公開データを含まないため認証不要。
- **フロントエンド**: ビルド無しの素のHTML/JS/CSS(`web/`。ai-edrの`gui/dist`と同じ方針だが、
  Tauriではなくバックエンド自身が`StaticFiles`で配信する。Tauriのようなデスクトップアプリ化は
  現時点では不要という判断 — 常時使うツールではなく、必要なときにブラウザで開く想定のため)
- **常駐方式**: オンデマンド起動(`loki-watchtower serve`で都度起動)。常時起動する必要性は
  薄いと判断し、systemdユーザーサービス化(ROADMAP T3-3)は見送っている。

## セットアップ(現状でできること)

```bash
cd Loki-Watchtower
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[test]"        # APIテスト(TestClient)に必要なhttpx/pytestも入れる場合
python3 -m pytest tests/ -v     # sources.py / api.py の動作を確認できる

loki-watchtower serve
# => Loki Watchtower: 以下のURLをブラウザで開いてください(トークン付き)。
#      http://127.0.0.1:8767/?token=...
# 表示されたURLをそのままブラウザで開くと一覧が見られる。

# APIだけを叩く場合はトークンをAuthorizationヘッダーに付ける
TOKEN=$(cat ~/.local/state/loki-watchtower/control_token)
curl -H "Authorization: Bearer $TOKEN" \
  "http://127.0.0.1:8767/events?limit=50&source=ai-edr&q=snapshot"

# ai-edrの承認待ち/隔離状態(ai-edr未起動時は503)
curl -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8767/ai-edr/pending
curl -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8767/ai-edr/quarantine
```

`GET /events`は`limit`(既定200)、`source`(`ai-edr`/`loki-protection`)、`severity`、
`since`(ISO8601)、`q`(キーワード)のクエリパラメータで絞り込める。ループバックbind +
Bearerトークン認証(上記参照)。`GET /ai-edr/pending` / `GET /ai-edr/quarantine`は
ai-edr本体のcontrol_apiを読み取り専用で中継する(ai-edrのトークンは
`~/.local/state/ai-edr/control_token`から自動で読み込む。見つからない場合は503)。

## 開発を始める人へ

1. `docs/ROADMAP.md` を確認する。Phase 1〜4のうち実装可能なタスクは完了済み
   (T3-3は見送り、T4-1はLoki Protection側の仕様待ちでブロック中)。追加改善や
   T4-1のフォローアップから着手する。
2. 開発ルールは `CLAUDE.md` に従う(ループ開発・README更新必須・完了後は自動commit/push)。
3. 実装中の判断や引き継ぎ事項は `docs/HANDOFF.md` に随時追記する。
4. ai-edr(`~/projects/Loki-Hearing/ai-edr/agent_controller/control_api.py`と
   `gui/dist/`)のFastAPI+素のJSの実装パターンをそのまま参考にできる
   (ループバックbind、Bearerトークン認証、`overflow-x`のCSS事故に注意、等)。
