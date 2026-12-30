"""ComfyUIの起動・停止と、2段階(元絵 -> 写本風)の生成。自分で起動したものだけを止める。"""
import json, pathlib, subprocess, time, urllib.request as ur, urllib.error as ue
from .config import *

n = lambda c, **i: {"class_type": c, "inputs": i}
STYLE = "medieval illuminated manuscript miniature: flat opaque gouache, bold dark ink outlines, gold leaf accents"
ISLE = "muted olive green ground with sparse small black ink grass tufts, a dark blue and gold ornamental border along the island rim, and an underside covered with gold scrollwork on dark blue"


class Busy(RuntimeError): pass
class Crash(RuntimeError): pass


def vram_used():
    try: return int(subprocess.run(["nvidia-smi", "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=20).stdout.split(",")[0])
    except Exception: return 0


def vram_free():
    o = subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=20).stdout
    return int(o.split()[0])


class GpuLock:
    """同じGPUを使うほかの工場と、画像サーバーを動かす間だけ取り合う鍵。持っているプロセスが終われば、OSが外す"""
    def __init__(self): self.f = None

    def take(self):
        import msvcrt
        if self.f: return True
        GPU_LOCK.parent.mkdir(parents=True, exist_ok=True); f = open(GPU_LOCK, "a+b")
        try: f.seek(0); msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1); self.f = f; return True
        except OSError: f.close(); return False

    def drop(self):
        import msvcrt
        if not self.f: return
        try: self.f.seek(0); msvcrt.locking(self.f.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError: pass
        self.f.close(); self.f = None


class Comfy:
    def __init__(self): self.p = None; self.lock = GpuLock()

    def call(self, path, data=None, timeout=30):
        q = ur.Request(f"http://127.0.0.1:{COMFY_PORT}{path}", data=None if data is None else json.dumps(data).encode(), headers={"Content-Type": "application/json"})
        with ur.urlopen(q, timeout=timeout) as r: b = r.read(); return json.loads(b) if b else {}

    def start(self, note=lambda s: None, wait=GPU_WAIT_S):
        if self.p and self.p.poll() is None: return
        try: self._start(note, wait)
        except BaseException:
            if not (self.p and self.p.poll() is None): self.p = None; self.lock.drop()   # 起動できなかったら、鍵をすぐ返す
            raise

    def _start(self, note, wait):
        t = time.time()
        while not self.lock.take():
            if time.time() - t > wait: raise Busy(f"GPU is in use by another factory on this computer and did not become free within {wait}s")
            note("waiting_gpu"); time.sleep(5)
        while vram_free() < NEED_FREE_MIB:
            if time.time() - t > wait: raise Busy(f"GPU is in use by another program ({vram_free()} MiB free, {NEED_FREE_MIB} needed) and did not become free within {wait}s")
            note("waiting_gpu"); time.sleep(5)
        try: self.call("/system_stats", timeout=2); raise Busy(f"port {COMFY_PORT} is already used by another program")
        except (ue.URLError, OSError): pass
        if not COMFY_DIR: raise RuntimeError("ComfyUI folder is not set: put comfy_dir in private/local.json or set AF_COMFY_DIR")
        for d in ("input", "output"): (ROOT / "work" / d).mkdir(parents=True, exist_ok=True)
        log = open(ROOT / "work/comfy.log", "w")
        self.p = subprocess.Popen([str(COMFY_DIR / "python_embeded/python.exe"), "-s", "ComfyUI/main.py", "--windows-standalone-build", "--lowvram", "--listen", "127.0.0.1", "--port", str(COMFY_PORT), "--disable-auto-launch",
                                   "--input-directory", str(ROOT / "work/input"), "--output-directory", str(ROOT / "work/output")], cwd=COMFY_DIR, stdout=log, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
        (ROOT / "work/comfy.pid").write_text(str(self.p.pid))
        for _ in range(180):
            if self.p.poll() is not None: raise Crash("image server exited while starting")
            try: self.call("/system_stats", timeout=2); return
            except (ue.URLError, OSError): time.sleep(1)
        self.stop(); raise Crash("image server did not start in time")

    def stop(self):
        if self.p and self.p.poll() is None:
            self.p.terminate()
            try: self.p.wait(20)
            except subprocess.TimeoutExpired: self.p.kill()
        self.p = None; (ROOT / "work/comfy.pid").unlink(missing_ok=True); self.lock.drop()

    def free(self):
        if self.p and self.p.poll() is None:
            self.call("/free", dict(unload_models=True, free_memory=True))
            for _ in range(30):
                if vram_free() > 8500: return
                time.sleep(.5)

    def run(self, g, limit=300):
        t = time.time()
        try: pid = self.call("/prompt", {"prompt": g})["prompt_id"]
        except ue.HTTPError as e: raise RuntimeError("workflow rejected: " + e.read().decode("utf8", "replace")[:400])
        except (ue.URLError, OSError) as e: raise Crash(f"image server is not answering: {e}")
        while True:
            if self.p.poll() is not None: raise Crash("image server stopped during generation")
            try: h = self.call("/history/" + pid)
            except (ue.URLError, OSError) as e:
                if time.time() - t > limit: raise Crash(f"image server is not answering: {e}")
                time.sleep(.5); continue
            if pid in h: break
            if time.time() - t > limit: self.stop(); raise Crash("generation timed out")
            time.sleep(.25)
        f = [pathlib.PurePosixPath(i.get("subfolder") or "", i["filename"]) for o in h[pid]["outputs"].values() for i in o.get("images", []) + o.get("audio", [])]
        if not f: raise RuntimeError("generation failed: " + json.dumps(h[pid]["status"])[:400])
        return ROOT / "work/output" / f[0]


def bg(color): return f" The background is one solid flat uniform pure {color} color, with no texture, no shadow, no gradient, no text, no signature, no stamp, no smoke."


def zimg(text, seed, depth=None):
    g = {"1": n("UNETLoader", unet_name="z_image_turbo_int8_convrot.safetensors", weight_dtype="default"), "2": n("CLIPLoader", clip_name="qwen_3_4b.safetensors", type="lumina2", device="default"), "3": n("VAELoader", vae_name="ae.safetensors"),
         "4": n("CLIPTextEncode", clip=["2", 0], text=text), "5": n("ConditioningZeroOut", conditioning=["4", 0]), "6": n("EmptySD3LatentImage", width=1024, height=1024, batch_size=1),
         "7": n("ModelSamplingAuraFlow", model=["1", 0], shift=3), "8": n("KSampler", model=["7", 0], positive=["4", 0], negative=["5", 0], latent_image=["6", 0], seed=seed, steps=8, cfg=1, sampler_name="res_multistep", scheduler="simple", denoise=1),
         "9": n("VAEDecode", samples=["8", 0], vae=["3", 0]), "10": n("SaveImage", images=["9", 0], filename_prefix="base")}
    if depth:
        g["11"] = n("ModelPatchLoader", name="Z-Image-Turbo-Fun-Controlnet-Union-2.1-lite-2602-8steps.safetensors"); g["12"] = n("LoadImage", image=depth)
        g["13"] = n("QwenImageDiffsynthControlnet", model=["1", 0], model_patch=["11", 0], vae=["3", 0], image=["12", 0], strength=1.0); g["7"]["inputs"]["model"] = ["13", 0]
    return g


def klein(text, seed, images):
    g = {"1": n("UNETLoader", unet_name="flux-2-klein-4b-fp8.safetensors", weight_dtype="default"), "2": n("CLIPLoader", clip_name="qwen_3_4b.safetensors", type="flux2", device="default"), "3": n("VAELoader", vae_name="flux2-vae.safetensors"),
         "4": n("CLIPTextEncode", clip=["2", 0], text=text), "5": n("ConditioningZeroOut", conditioning=["4", 0]), "10": n("EmptyFlux2LatentImage", width=1024, height=1024, batch_size=1), "11": n("Flux2Scheduler", steps=4, width=1024, height=1024),
         "12": n("KSamplerSelect", sampler_name="euler"), "13": n("RandomNoise", noise_seed=seed)}
    pos, neg = ["4", 0], ["5", 0]
    for i, im in enumerate(images):
        a = 20 + i * 10; g[str(a)] = n("LoadImage", image=im); g[str(a + 1)] = n("VAEEncode", pixels=[str(a), 0], vae=["3", 0])
        g[str(a + 2)] = n("ReferenceLatent", conditioning=pos, latent=[str(a + 1), 0]); g[str(a + 3)] = n("ReferenceLatent", conditioning=neg, latent=[str(a + 1), 0]); pos, neg = [str(a + 2), 0], [str(a + 3), 0]
    g["14"] = n("CFGGuider", model=["1", 0], positive=pos, negative=neg, cfg=1)
    g["15"] = n("SamplerCustomAdvanced", noise=["13", 0], guider=["14", 0], sampler=["12", 0], sigmas=["11", 0], latent_image=["10", 0]); g["16"] = n("VAEDecode", samples=["15", 0], vae=["3", 0]); g["17"] = n("SaveImage", images=["16", 0], filename_prefix="styled")
    return g


def subject(r):
    m = [f"{'exactly ' if c['count'] else ''}{c['count']} {c['what']}" for c in r["must_have"]]
    return r["description"].strip().rstrip(".") + (" (" + ", ".join(m) + ")" if m else "")


def base_prompt(r, color):
    s = subject(r); k = r["kind"]; tail = "simple bold shapes, few small details, soft daylight, clean readable silhouette." + bg(color)
    if k == "terrain": return f"isometric strategy game asset, a single floating island with a hexagonal grassy top, rocky underside tapering downward, on top of it: {s}, nothing else on it, {tail}"
    if k == "facility": return f"isometric strategy game asset, {s}, one isolated object only, no ground, no island, no grass, {tail}"
    if k == "unit": return f"strategy game unit, full body, {s}, seen slightly from above, centered, one single figure group only, no ground, {tail}"
    return f"one large centered flat game icon of {s}, fills most of the frame, {tail}"


def style_prompt(r, color, mode):
    s = subject(r); k = r["kind"]; civ = " All roofs, flags and cloth are vermilion red with small gold stars." if r["civ_color"] else ""
    if mode == "icon": return f"Draw one large centered game icon of {s}, in exactly the same art style, colors and line work as this image: {STYLE}. Remove the island completely. Very simple bold silhouette, fills most of the frame." + bg(color)
    if mode == "terrain_ref": return f"Add {s} on top of this island, standing on its grass, in exactly the same art style, colors and line work: {STYLE}.{civ} Seen from the same camera angle. Keep the island outline, the border, the underside and the grass exactly the same." + bg(color)
    if k == "terrain": return f"Redraw image 1 in exactly the same art style, colors, line work and ornament as image 2. Image 1 shows a floating island with {s}. The style is a {STYLE}, {ISLE}.{civ} Keep exactly the same island outline, hexagonal top, object shapes, positions and sizes, camera angle and composition." + bg(color)
    what = {"facility": "object", "unit": "character", "icon": "icon"}[k]
    return f"Redraw the {what} of image 1 in exactly the same art style, colors and line work as image 2. Image 1 shows {s}. Draw only this. Do not draw any island, ground, grass or border. The style is a {STYLE}.{civ} Keep exactly the same shape, pose, position, size and camera angle." + bg(color)


def music(r, lm_seed, dit_seed):
    """ACE-Step 1.5 turbo。LM が曲の構造（音声コード）を lm_seed で、DiT が音を dit_seed で作る。歌は入れない"""
    tags = r["description"].strip().rstrip(".")
    if "instrumental" not in tags.lower(): tags = "instrumental, " + tags
    return {"1": n("UNETLoader", unet_name="acestep_v1.5_turbo.safetensors", weight_dtype="default"),
            "2": n("DualCLIPLoader", clip_name1="qwen_0.6b_ace15.safetensors", clip_name2="qwen_1.7b_ace15.safetensors", type="ace", device="default"),
            "3": n("VAELoader", vae_name="ace_1.5_vae.safetensors"), "4": n("ModelSamplingAuraFlow", model=["1", 0], shift=3.0),
            "5": n("TextEncodeAceStepAudio1.5", clip=["2", 0], tags=tags + ", no vocals", lyrics="[Instrumental]", seed=lm_seed, bpm=r["bpm"], duration=float(r["seconds"]), timesignature=str(r["time_signature"]),
                   language="en", keyscale=r["key"], generate_audio_codes=True, cfg_scale=2.0, temperature=0.85, top_p=0.9, top_k=0, min_p=0.0),
            "6": n("ConditioningZeroOut", conditioning=["5", 0]), "7": n("EmptyAceStep1.5LatentAudio", seconds=float(r["seconds"]), batch_size=1),
            "8": n("KSampler", model=["4", 0], positive=["5", 0], negative=["6", 0], latent_image=["7", 0], seed=dit_seed, steps=8, cfg=1.0, sampler_name="euler", scheduler="simple", denoise=1.0),
            "9": n("VAEDecodeAudio", samples=["8", 0], vae=["3", 0]), "10": n("SaveAudio", audio=["9", 0], filename_prefix="music")}


def sfx(r, seed):
    """Stable Audio 3 Small-SFX（ComfyUI 標準ノード）。短い効果音を 1 つ作る"""
    desc = r["description"].strip().rstrip(".")
    if "tracktype:" not in desc.lower(): desc = "TrackType: SFX, " + desc
    ask = float(r["seconds"]); sec_total = max(1.0, ask); gen_s = max(3.0, min(10.0, ask + 1.0))
    return {"1": n("CheckpointLoaderSimple", ckpt_name="stable_audio_3_small_sfx.safetensors"),
            "2": n("CLIPLoader", clip_name="t5gemma_b_b_ul2.safetensors", type="stable_audio", device="default"),
            "3": n("CLIPTextEncode", clip=["2", 0], text=desc),
            "4": n("CLIPTextEncode", clip=["2", 0], text=""),
            "5": n("ConditioningStableAudio", positive=["3", 0], negative=["4", 0], seconds_start=0.0, seconds_total=sec_total),
            "6": n("EmptyLatentAudio", seconds=gen_s, batch_size=1),
            "7": n("KSampler", model=["1", 0], positive=["5", 0], negative=["5", 1], latent_image=["6", 0], seed=seed, steps=8, cfg=1.0, sampler_name="lcm", scheduler="simple", denoise=1.0),
            "8": n("VAEDecodeAudio", samples=["7", 0], vae=["1", 2]),
            "9": n("SaveAudio", audio=["8", 0], filename_prefix="sfx")}
