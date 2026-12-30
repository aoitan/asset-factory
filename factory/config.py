"""このPCに固有の設定。値は private/local.json（gitに入れない）か環境変数から読む。見本は local.example.json。"""
import json, os, pathlib
ROOT = pathlib.Path(__file__).resolve().parent.parent
JOBS, DATA = ROOT / "jobs", ROOT / "data"
_f = ROOT / "private/local.json"
_local = json.loads(_f.read_text(encoding="utf8")) if _f.exists() else {}
def _get(key, env, default): return os.environ.get(env) or _local.get(key) or default
_dir = _get("comfy_dir", "AF_COMFY_DIR", "")
COMFY_DIR = pathlib.Path(_dir).expanduser() if _dir else None   # ComfyUIの portable 版のフォルダ（python_embeded と ComfyUI を含む）。絵を作るときだけ要る
COMFY_PORT, OLLAMA, VLM = int(_get("comfy_port", "AF_COMFY_PORT", 8188)), _get("ollama_url", "AF_OLLAMA_URL", "http://127.0.0.1:11434"), _get("vlm", "AF_VLM", "qwen3.5:9b")
PORT = int(_get("port", "AF_PORT", 8200))   # この工場の受付のポート
_lk = _get("gpu_lock", "AF_GPU_LOCK", "")
GPU_LOCK = pathlib.Path(_lk).expanduser() if _lk else ROOT / "work/gpu.lock"   # 同じGPUを使う工場どうしで同じファイルを指すと、GPUを順番に使う
NEED_FREE_MIB, GPU_WAIT_S, IDLE_S, JOB_LIMIT_S = 10800, int(os.environ.get("AF_GPU_WAIT", 1800)), 45, 900
MODELS = [dict(name="Z-Image Turbo INT8", license="Apache-2.0"), dict(name="Z-Image-Turbo-Fun-Controlnet-Union-2.1-lite", license="Apache-2.0"), dict(name="FLUX.2 klein 4B fp8", license="Apache-2.0")]
MUSIC_MODELS = [dict(name="ACE-Step 1.5 turbo (acestep_v1.5_turbo)", license="MIT"), dict(name="ACE-Step 1.5 text encoder and LM (qwen_0.6b_ace15, qwen_1.7b_ace15)", license="MIT"), dict(name="ACE-Step 1.5 VAE (ace_1.5_vae)", license="MIT")]
SFX_MODELS = [dict(name="Stable Audio 3 Small-SFX (stable_audio_3_small_sfx)", license="Stability AI Community License (free commercial use under $1M annual revenue; registration required)"), dict(name="T5Gemma text encoder (t5gemma_b_b_ul2)", license="Gemma Terms of Use")]
