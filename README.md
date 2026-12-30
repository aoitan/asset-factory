# asset-factory

A small service that makes still game pictures (terrain tiles, buildings, units, icons), instrumental game music (loops and jingles), and short sound effects (`sfx`) with local generative AI, built to be called by **AI coding agents** rather than by people. An agent sends a JSON request over MCP or HTTP, waits, looks at the result, and revises if needed. Everything runs on one Windows PC with a consumer GPU; nothing is sent to a cloud service.

Status: experimental. It has one fixed art style (medieval illuminated manuscript, hexagonal floating-island tiles), made for one test game. Making the style replaceable is future work.

The documents written for the calling agent are in English; the operator documents are in Japanese.

## How it works

```
request (JSON)
  -> check, queue (one job at a time, waits while another program uses the GPU)
  -> optional "shape": 3-14 simple 3D parts -> depth image   (free preview, no GPU)
  -> Z-Image Turbo + ControlNet (follows the depth image)
  -> FLUX.2 klein (redraws in the style of data/ref.png)
  -> cutout to transparent PNG, mask of the faction color
  -> machine checks + a local vision model (Ollama) checks "is it what was asked, how many"
  -> best of the candidates, scaled for the requested display size

music request (JSON)
  -> ACE-Step 1.5 turbo: a language model writes the structure (LM seed), a diffusion model makes the sound (DiT seed)
  -> measure the real tempo and beat, cut the silent end, choose a loop of whole bars whose seam matches
  -> level to a target loudness (LUFS), peaks under -1 dBFS
  -> Ogg Opus with LOOPSTART/LOOPLENGTH tags, and WAV; a waveform sheet instead of listening

sfx request (JSON)
  -> Stable Audio 3 Small-SFX (ComfyUI built-in nodes)
  -> trim leading silence, fade out, level loudness (LUFS) with peaks under -1 dBFS
  -> check not_silent / onset (<=20 ms) / length / peak
  -> Ogg Opus and WAV; a waveform sheet instead of listening
```

The server (`server.py`) offers the same operations as an MCP server and as an HTTP API on `127.0.0.1`, behind bearer tokens. Each token sees only its own jobs and has hourly limits, and the tools never touch the caller's computer, so the server stays low-risk even when an agent allows it for every session. Downloads are signed URLs that expire after 30 minutes. In our setup it is reached from other machines only through `tailscale serve`.

## Documents

| file | for |
|---|---|
| [GUIDE.md](GUIDE.md) | the calling agent: request format, tools, files (also served at `/v1/guide`) |
| [skill/asset-request/SKILL.md](skill/asset-request/SKILL.md) | a Skill to copy into the game repository: the trial-and-error procedure |
| [client/.mcp.json](client/.mcp.json) | MCP client settings for the game repository (no secrets in it) |
| [USAGE.ja.md](USAGE.ja.md) | operator: how to use it (Japanese) |
| [ADMIN.ja.md](ADMIN.ja.md) | operator: setup, tokens, what a global allow can do, undo (Japanese) |

## Requirements

- Windows, an NVIDIA GPU with about 12 GB, Python 3.11
- ComfyUI (portable build) with Z-Image Turbo INT8, Z-Image-Turbo-Fun-Controlnet-Union-2.1-lite and FLUX.2 klein 4B fp8 (all Apache-2.0); for music also ACE-Step 1.5 turbo (MIT) from [Comfy-Org/ace_step_1.5_ComfyUI_files](https://huggingface.co/Comfy-Org/ace_step_1.5_ComfyUI_files): `acestep_v1.5_turbo`, `qwen_0.6b_ace15`, `qwen_1.7b_ace15`, `ace_1.5_vae` (about 10 GB). ComfyUI 0.39 or later has the nodes built in; for sound effects (`kind: "sfx"`) also Stable Audio 3 Small-SFX from [Comfy-Org/stable-audio-3](https://huggingface.co/Comfy-Org/stable-audio-3): `models/checkpoints/stable_audio_3_small_sfx.safetensors` (2.27 GB, Stability AI Community License) and `models/text_encoders/t5gemma_b_b_ul2.safetensors` (1.19 GB, Gemma Terms of Use)
- Ollama with a vision model (default `qwen3.5:9b`)
- Tailscale, if other machines should reach it

## Setup in short

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.lock.txt
mkdir private; copy local.example.json private\local.json     # then edit: ComfyUI folder, ports, Ollama URL
.venv\Scripts\python server.py public-url https://<your-host>/assets
.venv\Scripts\python server.py token-add my-laptop   # shown once
.\install.ps1                                   # start at logon
```

`private/` holds the URL-signing key, token hashes and machine settings and is never committed. Details are in [ADMIN.ja.md](ADMIN.ja.md).

## Development and staging

`main` and `staging` are protected: changes go through pull requests only. A second copy of the factory on the same PC follows the `staging` branch: `deploy.py` runs every 5 minutes and takes a new `staging` commit only if it is a fast-forward, the result of a merged pull request, passes the unit tests, and does not change dependencies or the deploy itself (those need a person). Both copies share one GPU through a lock file. `/v1/health` reports the running commit. Generation can only be tested on that PC; shape previews and unit tests run anywhere with Python.

## Layout

| path | what |
|---|---|
| `factory/core.py` | requests, queue, worker, delivery |
| `factory/shape.py` | shape parts to depth image and preview |
| `factory/gen.py` | ComfyUI workflows and prompts |
| `factory/image.py` | cutout, faction color mask and recolor |
| `factory/audio.py` | music and sfx: tempo, loop on bar boundaries, sfx trim/onset/checks, loudness, OGG/WAV |
| `factory/inspect_vlm.py` | checks by the vision model |
| `factory/service.py`, `server.py` | tokens, limits, HTTP API and MCP |
| `assetfactory.py` | local command line, same operations |
| `data/` | style reference and tile images |
| `tests/` | unit tests (`test_*.py`) and the trial scripts used during development |

Unit tests: `.venv\Scripts\python -m unittest tests.test_core tests.test_service` (the first one also compares old jobs in `jobs/` when present).

## License

MIT, see [LICENSE](LICENSE). The models and ComfyUI are not included and have their own licenses.
