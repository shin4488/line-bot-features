# 開発ガイド

`line-bot-features` はFlaskでLINE webhookを受けるPythonボット。入口は `main.py` の `/callback`、振り分けは `line/service.py`、機能は `store/`・`ocr/`、保存は `database/`。設定の参照箇所は `const/env.py`（Sentryの設定は `monitoring.py`）、本番（Render）の起動コマンドはRenderのサービス設定にある `gunicorn main:app`（`Procfile` は同じ内容の控え）、依存は `requirements.txt`。

## 実行・検証の条件

- 依存は分離したPython環境に用意する。`python main.py` は実際のwebhookアプリを起動するため、設定と接続先を確認してから使う。
- `main.py` の署名検証を維持する。LINEへの返信・外部API呼び出し・DB書込は実動作を伴う。リポジトリ名に `test` があるかどうかで、安全な送信先やテスト用DBだと判断しない。
- ローカルの確認は外部サービスをフェイクに置き換え、認証情報や個人のメッセージ・画像をログやテストデータに残さない。実送信・実データ更新は依頼範囲と対象を確認して行う。
- Python変更時は分離環境で `python -m py_compile <対象.py>` と `python -m unittest discover -s tests -v` を実行する。実行環境は `.python-version`・[CI](.github/workflows/test.yml)を確認する。構文確認だけを動作確認と扱わず、外部接続が起き得るimportで代用しない。
- 本番と検証用（line-bot-features-test）はRenderの無料プランで動き、[15分アクセスがないと休止する](https://render.com/docs/free#spinning-down-on-idle)。休止明けは起動が終わるまで返信できず、LINEの応答トークンは[受信から1分以内に使う必要がある](https://developers.line.biz/ja/reference/messaging-api/#send-reply-message)。依存の更新など起動が重くなり得る変更は、検証用で休止明けの起動時間を測ってから本番へ入れる。アプリの起動にかかる時間は、Renderのログの「Running 'gunicorn main:app'」から「Starting gunicorn」までの間に出る。
- 設定値を指示ファイルへ転記せず、必要なキーと読込方法を実装の該当箇所で確認する。このリポジトリ内の定義を正とし、似た名前の別リポジトリの変更・設定を自動で流用しない。

## 作業の進め方

- 関連箇所・資料・skillsに絞って読み、根拠が足りなければ調査範囲を広げる。
- 判断に必要な不明点は既存資料で確認し、解消できなければ依存する作業の前に質問する。合意済み事項は再確認しない。
- 文書の言語を保ち、日本語は日本人に、英語は英語圏の読者に自然に伝わる表現にする。
- 該当する必須検証を行い、問題を修正する。差分・依存・設定・実行条件が同じなら結果を再利用し、結果と未確認事項を簡潔に報告する。
- 継続する規約と参照先だけを残し、進捗・設定値・他の資料やskillsの手順は複製しない。
- コメントには、コードから読み取れない意図・前提だけを書く。経緯・変わりやすい値・他の資料の場所など、変更のたびに古くなる内容は書かない。
