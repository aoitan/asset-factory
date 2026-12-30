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
| 登録済みのPC名と上限を見る | `.venv\Scripts\python server.py tokens` |
| トークンの上限を変える（既定は同時8件・1時間30回） | `.venv\Scripts\python server.py token-limits 名前 --open 16 --jobs-per-hour 60`（戻すときは `--reset`。受付の再起動は要らない） |
| だれがいつ使ったか見る | `work\access.log` |
| 受付のエラーを見る | `work\server.log`（絵作りは `work\worker.log`） |

コードを直したら、止めてから始める。

## 工場を置くPCの準備（最初の1回）

Windows、NVIDIAのGPU（12GB程度）、Tailscaleが前提。

1. ComfyUIのportable版（0.39以降）を置き、[config.py](factory/config.py) の `MODELS` にある3つのモデルを入れる。音楽を作るなら `MUSIC_MODELS` の ACE-Step 1.5 turbo 一式（約10GB、[README.md](README.md) に取得元）も入れる。効果音（`kind: "sfx"`）を作るなら `SFX_MODELS` の Stable Audio 3 Small-SFX（[Comfy-Org/stable-audio-3](https://huggingface.co/Comfy-Org/stable-audio-3) の `checkpoints/stable_audio_3_small_sfx.safetensors` 2.27GB と `text_encoders/t5gemma_b_b_ul2.safetensors` 1.19GB）も入れる。Ollamaを入れ、`vlm` のモデルを取り込む。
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

## staging（別のPCで直したコードを、このPCで試す）

本番とは別のフォルダで、GitHubの `staging` ブランチを動かす。依頼・トークン・作業ファイルは本番と共有しない。

| | 本番 | staging |
|---|---|---|
| フォルダ | `asset-factory` | `asset-factory-staging`（GitHubから取り込んだもの） |
| 版 | 手で更新した `main` | `staging` ブランチ。5分ごとに自動で追う |
| 受付 | ポート8200、`/assets` | ポート8201、`/assets-staging` |
| ComfyUI | ポート8199 | ポート8198（同じComfyUIを使う） |
| タスク | `AssetFactory` | `AssetFactoryStaging`、`AssetFactoryStagingDeploy` |

**GPUの順番**：両方の `private\local.json` の `gpu_lock` が同じファイルを指している。画像サーバーを動かしている間はその鍵を持ち、もう一方は `waiting_gpu` で待つ。

**流れ**：作業ブランチにpush → `staging` 宛てにプルリクエスト → 人がマージ → 5分以内に載る（`/v1/health` の `commit` で確かめる） → `/assets-staging` で試す → よければ `staging` から `main` にプルリクエスト → 本番の更新は今までどおり手で。

**自動で取り込まない版**（[deploy.py](deploy.py) の説明のとおり。理由は `work\deploy.log`）：
- 今の版からまっすぐ先に進んでいない（歴史の書き換え）
- `staging` 宛てのマージ済みプルリクエストでできた版ではない
- `requirements*.txt`・`install.ps1`・`deploy.py`・`.gitignore` を変えている。中身を確かめてから、stagingのフォルダで `.venv\Scripts\python deploy.py --accept` を実行する（部品が変わったときは、その前に `.venv\Scripts\pip install -r requirements.lock.txt`）
- 自動テストが通らない（元の版に戻る）

作業中の依頼があるときは、取り込みを次の回に回す。

**試し場にする**（エージェントが一人で試す）：stagingの工場が、機械用アカウントのフォークのブランチを追うようにする。人が見るのはフォークから `main` へのプルリクエストだけになる。
1. stagingのフォルダで `git remote add try https://github.com/<機械用アカウント>/asset-factory.git`
2. stagingの `private\local.json` に `"deploy_remote": "try"` と `"deploy_branch": "<ブランチ名>"` を足す。フォークのブランチは、今stagingで動いている版から先に進んだものにする（`main` から作ればよい）
3. フォークのブランチにpushされた版は、プルリクエストの確認なしで5分以内に載る。歴史の書き換え・`requirements*.txt`・`install.ps1`・`deploy.py`・`.gitignore` の変更・テストの失敗は、今までどおり取り込まない。エージェントには、`main` の新しい版はrebaseでなくmergeで取り込ませる
4. 元に戻すときは、`local.json` から2つの行を消す。次の回から `origin` の `staging` を追う。`origin` の `staging` が今の版からまっすぐ先に進んでいなければ取り込まないので、そのときは手で合わせる

**GitHubの設定**：`main` と `staging` に ruleset をかけてある（プルリクエストなしの変更・強制push・削除を禁止。例外なし。承認は0）。そのため、このPCから `main` に直接pushすることもできない。
GitHubは、あなたの認証で動くエージェントとあなたを区別できない。pushできるトークン（Fine-grained PATの Contents: write）は、GitHubの説明ではプルリクエストのマージもできる。エージェントにマージさせないためには、エージェント用に別のGitHubアカウント（機械用アカウント）を作り、このリポジトリへの書き込み権限を与えない。エージェントは自分のフォークにpushしてプルリクエストを出し、マージは人がする。

## 元に戻す

1. 公開をやめる：`tailscale serve --https=443 --set-path=/assets off`（ほかの公開先は残る）。stagingは `--set-path=/assets-staging off`
2. 自動起動をやめる：`Unregister-ScheduledTask AssetFactory`。stagingは `AssetFactoryStaging` と `AssetFactoryStagingDeploy`

Git Bashから `tailscale serve` を打つときは、先に `export MSYS_NO_PATHCONV=1` とする。しないと `/assets-staging` が `C:/Program Files/Git/assets-staging` に書き換えられる。

`tailscale funnel` は使わないこと。インターネット全体に公開される。
`tailscale serve reset` も使わないこと。ほかの公開先まで消える。

## 片付け

`jobs\` に依頼1件で約3〜4MBたまる。自動では消さない。受付を止めてから、要らない受付番号のフォルダを消せばよい。`private\` にはトークンの照合用データがあるので、ほかの人に渡さない。
