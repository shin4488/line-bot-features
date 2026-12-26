# Python環境とエディタの設定

依存パッケージはリポジトリ直下の `.venv` で管理する。作り方は [READMEのセットアップと起動](../README.md#セットアップと起動) を参照する。

`pyrefly.toml`（[Pyreflyの設定](https://pyrefly.org/en/docs/configuration/)）はリポジトリ全体のPythonファイルに適用され、`.venv/bin/python` から依存パッケージを探す。この指定がない場合、Pyreflyがプロジェクト外のPython環境を参照し、`linebot.v3.messaging` などのimportを `missing-import` として報告することがある。診断は未設定時と同じ `basic` を使用する。

VS Code / Cursor（[Pyreflyのエディタ設定](https://pyrefly.org/en/docs/IDE/)）でこのリポジトリをフォルダとして開くと、`.vscode/settings.json` が既定のPython環境を指定する。既に別のPythonを選択している場合は、コマンドパレットの `Python: Select Interpreter` でこのリポジトリの `.venv/bin/python` を選ぶ。診断が更新されなければ `Developer: Reload Window` を実行する。親フォルダから複数のリポジトリを開いている場合は、このリポジトリをワークスペースのフォルダとして追加するとフォルダ単位の設定が適用される。

Pyrefly CLIを利用できる環境では、リポジトリ直下で `pyrefly check` を実行して全体を確認できる。
