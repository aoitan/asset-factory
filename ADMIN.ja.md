# 受付（HTTP API・MCP）の管理

受付は `127.0.0.1:8200` だけで待ち、Tailscaleの `/assets` を通して自分の端末にだけ見える。Windowsにログインすると自動で始まる（タスク名 `AssetFactory`）。

コマンドは、このフォルダで実行する。

| したいこと | コマンド |
|---|---|
| 動いているか見る | `curl.exe http://127.0.0.1:8200/v1/health` |
| （始めてから応答するまで、10〜20秒かかる） | |
| 始める | `Start-ScheduledTask AssetFactory` |
| 止める | `Stop-ScheduledTask AssetFactory` |
| 新しいPCのトークンを作る（1回だけ表示） | `.venv\Scripts\python server.py token-add macbook` |
| なくしたPCのトークンを無効にする | `.venv\Scripts\python server.py token-remove macbook` |
| 登録済みのPC名を見る | `.venv\Scripts\python server.py tokens` |
| だれがいつ使ったか見る | `work\access.log` |
| 受付のエラーを見る | `work\server.log`（絵作りは `work\worker.log`） |

コードを直したら、止めてから始める。

## 工場を置くPCの準備（最初の1回）

Windows、NVIDIAのGPU（12GB程度）、Tailscaleが前提。

1. ComfyUIのportable版を置き、[config.py](factory/config.py) の `MODELS` にある3つのモデルを入れる。Ollamaを入れ、`vlm` のモデルを取り込む。
2. Python 3.11で `.venv` を作り、`.venv\Scripts\pip install -r requirements.lock.txt`。
3. [local.example.json](local.example.json) を `private\local.json` に写し、ComfyUIのフォルダ・ポート・OllamaのURLをこのPCに合わせる。環境変数 `AF_COMFY_DIR`・`AF_COMFY_PORT`・`AF_OLLAMA_URL`・`AF_VLM` でも上書きできる。
4. `.venv\Scripts\python server.py public-url https://<このPCのTailscale名>/assets` で外から見た住所を登録し、`tailscale serve --bg --https=443 --set-path=/assets http://127.0.0.1:8200` で公開する。
5. `install.ps1` で自動起動を登録する。

`private\` には鍵・トークンのハッシュ・このPCの設定が入る。gitに入れない。

## 新しいPCを加える

1. このPCで `token-add` を実行し、出てきたトークンを控える。
2. 新しいPCをTailscaleにつなぐ。
3. 新しいPCの環境変数に2つ設定する。
   - `ASSET_FACTORY_URL`：`.venv\Scripts\python.exe server.py public-url` で表示される値（`https://<このPCのTailscale名>/assets`）
   - `ASSET_FACTORY_TOKEN`：控えたトークン
4. ゲームのリポジトリに [client/.mcp.json](client/.mcp.json) と [skill/asset-request](skill/asset-request) を置く。Skillの置き場所は `.claude/skills/asset-request/`。
5. そのPCのClaude Codeを起動し直し、`assets` の使用を許可する。道具を呼ぶたびに確認が出る。確認を省く設定は、使うエージェントによっては全セッションに効く許可になる（Antigravityには全体の設定しかない）。その場合に起きうることは、下の「全体に許可したときの範囲」のとおり。エージェントが隔離された環境（サンドボックス）でコマンドを動かす場合、ダウンロードには このPCのTailscale名への通信の許可が要る。

`.mcp.json` にトークンは書かれていないので、リポジトリに入れてよい。

## 全体に許可したときの範囲

使う側でMCPの道具を全セッションに許可すると、関係ない仕事のセッションや、悪い指示を含む文書を読まされたセッションからも呼べるようになる。そうなっても起きることを、次の範囲に抑えている。

| 起きうること | 範囲 |
|---|---|
| 使う側のPCへの影響 | ない。道具は使う側のPCのファイルを読まず、書かず、何も実行しない。ファイルの保存は、エージェントが自分のコマンドで行うので、そのセッションの確認を通る |
| ほかの依頼が見える | 見えない。トークンごとに、自分で作った依頼だけを見られる。ほかの依頼は「ない」と答え、あるかどうかも分からない |
| このPCのGPUを使う | 1つのトークンで、未完了は8件まで、依頼は1時間30件まで |
| このPCの負荷 | 下見は1時間120回、受け取りは240回、呼び出し全体は1200回まで |
| このPCに残る物 | 依頼の文章と絵。記録には、時刻・PC名・操作・受付番号が残る |
| このPCのファイルが漏れる | ない。渡すのは納品ファイルだけで、場所はエラー文にも出さない |

「読むだけ」の印（一覧・下見・待機・受け取り）と「依頼」の印（依頼・やり直し）を道具に付けている。印を使って確認を分けるエージェントなら、依頼のときだけ確認すればよい。

上限に当たると `rate_limited` か `too_many_jobs` で断り、待つ時間を返す。上限は `factory/service.py` の `RATE` と `MAX_OPEN` で変えられる。

## 元に戻す

1. 公開をやめる：`tailscale serve --https=443 --set-path=/assets off`（ほかの公開先は残る）
2. 自動起動をやめる：`Unregister-ScheduledTask AssetFactory`

`tailscale funnel` は使わないこと。インターネット全体に公開される。
`tailscale serve reset` も使わないこと。ほかの公開先まで消える。

## 片付け

`jobs\` に依頼1件で約3〜4MBたまる。自動では消さない。受付を止めてから、要らない受付番号のフォルダを消せばよい。`private\` にはトークンの照合用データがあるので、ほかの人に渡さない。
