"""依頼の検査・保存・実行。CLIでもHTTPでもMCPでも、ここの関数だけを呼ぶ。"""
import copy, datetime, hashlib, json, os, shutil, subprocess, sys, threading, time, uuid
import psutil
from PIL import Image, ImageDraw, ImageFilter
import numpy as np
from .config import *
from . import shape as sh

KINDS = {"terrain": dict(size_px=96, what="a hexagonal island tile with something on it. size_px = hexagon width"), "facility": dict(size_px=40, what="a building or object without ground, to place on a tile. size_px = longer side"),
         "unit": dict(size_px=40, what="one figure or group without ground. size_px = height"), "icon": dict(size_px=32, what="a flat symbol. size_px = longer side"),
         "music": dict(what="instrumental background music or a short jingle, from English tags; a loop by default. Not pictures: see the music section of the guide"),
         "sfx": dict(what="a short sound effect (0.1-5 s), from an English description. Not pictures: see the sound effects section of the guide")}
AUDIO_KINDS = ("music", "sfx")
PICTURES = [k for k in KINDS if k not in AUDIO_KINDS]
UNSUPPORTED = {"animation": ("animat", "sprite sheet", "spritesheet", "walk cycle", "frames", "アニメ", "コマ"), "3d model": ("3d model", "glb", "fbx", "3dモデル"), "song with vocals": ("lyrics", "歌詞"), "video": ("video", "movie", "動画")}
FIELDS = {"kind", "name", "description", "must_have", "shape", "size_px", "civ_color", "background", "candidates", "max_rounds", "seed", "edit"}
MUSIC_FIELDS = {"kind", "name", "description", "seconds", "bpm", "key", "time_signature", "loop", "vary", "loudness_lufs", "candidates", "max_rounds", "seed"}
SFX_FIELDS = {"kind", "name", "description", "seconds", "loudness_lufs", "candidates", "max_rounds", "seed"}
KEYS = [f"{a} {q}" for q in ("major", "minor") for a in ("C", "C#", "Db", "D", "D#", "Eb", "E", "F", "F#", "Gb", "G", "G#", "Ab", "A", "A#", "Bb", "B")]   # ACE-Step が受け取る調
DONE = ("accepted", "rejected", "error")
RECIPE = "1"   # 作り方(モデル・文言・検品)を変えたら増やす。古い結果を使い回さないため
_lock = threading.RLock(); _done = set()


class Refused(Exception):
    def __init__(self, code, problems): self.code, self.problems = code, problems; super().__init__(code)


def normalize(r):
    if not isinstance(r, dict): raise Refused("invalid_request", ["the request must be a JSON object"])
    bad = []; r = copy.deepcopy(r); k = r.get("kind"); k = k if k is None else str(k); text = json.dumps(r, ensure_ascii=False).lower()
    for what, ws in UNSUPPORTED.items():
        if k in AUDIO_KINDS and what != "song with vocals": continue    # 音声の説明に "animated" などがあっても絵の話ではない
        if k == what or any(w in text for w in ws): raise Refused("unsupported", [f"this factory cannot make: {what}. It makes still pictures ({', '.join(PICTURES)}), instrumental music (music), and short sound effects (sfx)."])
    if k == "music": return normalize_music(r)
    if k == "sfx": return normalize_sfx(r)
    if not k: bad.append(f"'kind' is missing. Use one of: {', '.join(KINDS)}.")
    elif k not in KINDS: bad.append(f"kind '{k}' is unknown. Use one of: {', '.join(KINDS)}.")
    if set(r) - FIELDS: bad.append(f"unknown fields: {sorted(set(r) - FIELDS)}. Allowed: {sorted(FIELDS)}.")
    if not isinstance(r.get("description"), str) or not 8 <= len(r["description"].strip()) <= 2000: bad.append("'description' must have 8 to 2000 letters. Describe in English what must be visible.")
    if not isinstance(r.get("name"), str) or not r["name"].replace("_", "").replace("-", "").isalnum() or len(r["name"]) > 64: bad.append("'name' is missing or wrong. Use letters, digits, - and _ only, 64 at most.")
    mh = r.setdefault("must_have", [])
    if not isinstance(mh, list) or len(mh) > 12: bad.append("'must_have' must be a list of {what, count}, 12 at most.")
    else:
        for i, c in enumerate(mh):
            if isinstance(c, str): mh[i] = c = {"what": c}
            if not isinstance(c, dict) or not isinstance(c.get("what"), str) or not 1 <= len(c["what"]) <= 100 or set(c) - {"what", "count"}: bad.append(f"must_have[{i}] must look like {{\"what\": \"boat\", \"count\": 1}}."); continue
            c.setdefault("count", None)
            if c["count"] is not None and not (type(c["count"]) is int and 1 <= c["count"] <= 12): bad.append(f"must_have[{i}].count must be 1 to 12.")
    for f, d, lo, hi in (("size_px", KINDS.get(k, {}).get("size_px", 96), 16, 512), ("candidates", 2, 1, 6), ("max_rounds", 2, 1, 3), ("seed", 1, 0, 10 ** 6)):
        r.setdefault(f, d)
        if type(r[f]) is not int or not lo <= r[f] <= hi: bad.append(f"'{f}' must be a whole number from {lo} to {hi}.")
    r.setdefault("civ_color", False); r.setdefault("background", "magenta"); r.setdefault("shape", None); r.setdefault("edit", None)
    if r["background"] not in ("magenta", "green"): bad.append("'background' must be magenta or green (choose the one the subject does not contain).")
    if not isinstance(r["civ_color"], bool): bad.append("'civ_color' must be true or false.")
    if r["edit"] is not None and not (isinstance(r["edit"], str) and 1 <= len(r["edit"]) <= 500): bad.append("'edit' must be one sentence, 500 letters at most.")
    if r["shape"]:
        try: sh.check((r["shape"] or {}).get("parts") if isinstance(r["shape"], dict) else None)
        except sh.ShapeError as e: bad.append(str(e))
    if bad: raise Refused("invalid_request", bad)
    return r


def normalize_music(r):
    bad = []
    text = json.dumps(r, ensure_ascii=False).lower()
    if any(w in text for w in ("sound effect", "sfx", "効果音")): raise Refused("invalid_request", ["for sound effects, use kind 'sfx' instead of 'music'."])
    if set(r) - MUSIC_FIELDS: bad.append(f"unknown fields for music: {sorted(set(r) - MUSIC_FIELDS)}. Allowed: {sorted(MUSIC_FIELDS)}.")
    if not isinstance(r.get("description"), str) or not 8 <= len(r["description"].strip()) <= 600: bad.append("'description' must have 8 to 600 letters: English tags for genre, instruments, mood, e.g. 'ancient mediterranean, lyre, frame drum, calm'.")
    if not isinstance(r.get("name"), str) or not r["name"].replace("_", "").replace("-", "").isalnum() or len(r["name"]) > 64: bad.append("'name' is missing or wrong. Use letters, digits, - and _ only, 64 at most.")
    for f, d, lo, hi in (("seconds", 60, 5, 120), ("bpm", 100, 40, 200), ("candidates", 2, 1, 6), ("max_rounds", 2, 1, 3), ("seed", 1, 0, 10 ** 6)):
        r.setdefault(f, d)
        if type(r[f]) is not int or not lo <= r[f] <= hi: bad.append(f"'{f}' must be a whole number from {lo} to {hi}.")
    r.setdefault("loudness_lufs", -18)
    if type(r["loudness_lufs"]) not in (int, float) or not -30 <= r["loudness_lufs"] <= -10: bad.append("'loudness_lufs' must be a number from -30 to -10.")
    r.setdefault("key", "C major"); r.setdefault("time_signature", 4); r.setdefault("loop", True); r.setdefault("vary", "sound")
    if r["key"] not in KEYS: bad.append(f"'key' must be one of: {', '.join(KEYS)}.")
    if r["time_signature"] not in (2, 3, 4, 6): bad.append("'time_signature' must be 2, 3, 4 or 6 (beats per bar).")
    if not isinstance(r["loop"], bool): bad.append("'loop' must be true (background music that repeats) or false (a jingle that plays once).")
    if r["vary"] not in ("sound", "structure"): bad.append("'vary' must be 'sound' (candidates share one structure) or 'structure' (each candidate is a different piece).")
    if bad: raise Refused("invalid_request", bad)
    return r


def normalize_sfx(r):
    bad = []
    if set(r) - SFX_FIELDS: bad.append(f"unknown fields for sfx: {sorted(set(r) - SFX_FIELDS)}. Allowed: {sorted(SFX_FIELDS)}.")
    if not isinstance(r.get("description"), str) or not 8 <= len(r["description"].strip()) <= 600: bad.append("'description' must have 8 to 600 letters: English description/tags of the sound effect, e.g. 'sharp metallic sword impact hit, short punchy decay'.")
    if not isinstance(r.get("name"), str) or not r["name"].replace("_", "").replace("-", "").isalnum() or len(r["name"]) > 64: bad.append("'name' is missing or wrong. Use letters, digits, - and _ only, 64 at most.")
    r.setdefault("seconds", 1.0)
    if type(r["seconds"]) not in (int, float) or not 0.1 <= r["seconds"] <= 5.0: bad.append("'seconds' must be a number from 0.1 to 5.0.")
    r.setdefault("loudness_lufs", -18)
    if type(r["loudness_lufs"]) not in (int, float) or not -30 <= r["loudness_lufs"] <= -10: bad.append("'loudness_lufs' must be a number from -30 to -10.")
    for f, d, lo, hi in (("candidates", 2, 1, 6), ("max_rounds", 2, 1, 3), ("seed", 1, 0, 10 ** 6)):
        r.setdefault(f, d)
        if type(r[f]) is not int or not lo <= r[f] <= hi: bad.append(f"'{f}' must be a whole number from {lo} to {hi}.")
    if bad: raise Refused("invalid_request", bad)
    return r


def clean(f):
    """依頼の形が予想外でも、内部のエラーではなく「断り」として返す"""
    def g(*a, **k):
        try: return f(*a, **k)
        except (TypeError, ValueError, KeyError, AttributeError, IndexError, RecursionError, OverflowError) as e: raise Refused("invalid_request", [f"the request could not be understood ({type(e).__name__}). Compare it with the example in the guide."])
    return g


def merge(a, p):
    """JSON Merge Patch。shape.parts_update だけ特別: {"部品名": {変更} または null(削除)}"""
    if not isinstance(p, dict): return p
    a = dict(a) if isinstance(a, dict) else {}
    for k, v in p.items():
        if k == "parts_update":
            names = [q.get("name") for q in a.get("parts", [])]; miss = [n for n in v if n not in names]
            if miss: raise Refused("invalid_request", [f"parts_update: no part named {miss}. Existing: {names}"])
            a["parts"] = [merge(q, v[q["name"]]) if q.get("name") in v else q for q in a["parts"] if not (q.get("name") in v and v[q["name"]] is None)]
        elif v is None: a.pop(k, None)
        else: a[k] = merge(a.get(k), v)
    return a


def jp(i):
    if not (i.replace("-", "").isalnum() and (JOBS / i).is_dir()): raise Refused("not_found", [f"no job '{i}'"])
    return JOBS / i


def write(p, d):
    """書きかけを見せないよう置き換える。Windowsでは誰かが読んでいる瞬間に置き換えが拒否されるので待って繰り返す。"""
    t = p.with_suffix(f".{uuid.uuid4().hex[:6]}.tmp"); t.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf8")
    for n in range(100):
        try: os.replace(t, p); return
        except PermissionError:
            if n == 99: raise
            time.sleep(.05)


def read(p):
    for _ in range(20):
        try: return json.loads(p.read_text(encoding="utf8"))
        except (PermissionError, json.JSONDecodeError): time.sleep(.05)
    return json.loads(p.read_text(encoding="utf8"))


@clean
def preview(r):
    r = normalize(r)
    if r["kind"] in AUDIO_KINDS: raise Refused("no_shape", [f"{r['kind']} has no shape to preview. Submit it."])
    if not r["shape"]: raise Refused("no_shape", ["there is no 'shape' to preview. Without a shape the picture is drawn from words only."])
    return sh.preview(sh.check(r["shape"]["parts"]), r["kind"] == "terrain", r["size_px"], r["kind"] == "icon")


@clean
def submit(r, parent=None, client=None, dedupe=False, limit=None):
    r = normalize(r)
    key = hashlib.sha256(json.dumps([RECIPE, r, parent if r.get("edit") else None, client], sort_keys=True).encode()).hexdigest()[:32]; kf = ROOT / "work/keys" / key
    with _lock:
        if dedupe and kf.exists() and (JOBS / (old := kf.read_text())).is_dir() and (s := status(old))["state"] != "error": return dict(s, same_request=True)
        if limit and sum(read(d / "status.json").get("client") == client for d in pending()) >= limit: raise Refused("too_many_jobs", [f"you already have {limit} unfinished jobs. Wait for some of them first."])
        i = datetime.datetime.now().strftime("%m%d-%H%M%S-") + uuid.uuid4().hex[:4]; d = JOBS / i; d.mkdir(parents=True)
        out = dict(id=i, state="queued", parent=parent, created=time.time(), client=client)
        if r.get("shape"):
            img, diag = sh.preview(sh.check(r["shape"]["parts"]), r["kind"] == "terrain", r["size_px"], r["kind"] == "icon"); img.save(d / "preview.png"); out["shape_notes"] = diag["notes"]
        write(d / "request.json", r); write(d / "status.json", out); kf.parent.mkdir(parents=True, exist_ok=True); kf.write_text(i)
    wake(); return status(i)


@clean
def revise(i, patch, **k):
    old = read(jp(i) / "request.json")
    if not isinstance(patch, dict): raise Refused("invalid_request", ["the patch must be a JSON object with only what changes"])
    if "edit" not in patch and old.get("kind") not in AUDIO_KINDS: old["edit"] = None
    new = merge(old, patch)
    if new.get("edit") and not status(i).get("best"): raise Refused("invalid_request", [f"job {i} has no picture to edit yet"])
    return submit(new, i, **k)


def status(i):
    s = read(jp(i) / "status.json")
    if s["state"] == "queued": s["ahead"] = sum(1 for d in pending() if d.name != i and read(d / "status.json")["created"] < s["created"])
    return s


def geometry(r):
    """部品表から、文明色の場所とカメラを出し直す"""
    if not r["shape"] or r["edit"]: return None, None
    _, _, civ, cam = sh.depth(sh.check(r["shape"]["parts"]), r["kind"] == "terrain"); return civ, cam


def rgb(v, name):
    if v is None: return None
    if isinstance(v, str) and len(v.lstrip("#")) == 6:
        try: return tuple(bytes.fromhex(v.lstrip("#")))
        except ValueError: pass
    if isinstance(v, (list, tuple)) and len(v) == 3 and all(type(x) is int and 0 <= x <= 255 for x in v): return tuple(v)
    raise Refused("invalid_request", [f"'{name}' must be [r,g,b] from 0 to 255, or a text like '#1e46be'."])


def ship_opts(v):
    """fetch の ship: {"long_side": 16〜1024, "max_kb": 8〜1024（既定80）}"""
    if v is None: return None
    if not isinstance(v, dict) or set(v) - {"long_side", "max_kb"} or "long_side" not in v: raise Refused("invalid_request", ["'ship' must be {\"long_side\": 16-1024, \"max_kb\": 8-1024 (default 80)}."])
    o = dict(long_side=v["long_side"], max_kb=v.get("max_kb", 80))
    if not all(type(x) is int for x in o.values()) or not 16 <= o["long_side"] <= 1024 or not 8 <= o["max_kb"] <= 1024: raise Refused("invalid_request", ["'ship': long_side must be a whole number from 16 to 1024, max_kb from 8 to 1024."])
    return o


def fetch(i, candidate=None, allow_rejected=False, civ_rgb=None, tile_rgb=None, ship=None):
    """受け取り。files は {渡す名前: このPCでの場所}"""
    from . import image
    kind = read(jp(i) / "request.json")["kind"]
    if kind in AUDIO_KINDS:
        if (civ_rgb, tile_rgb, ship) != (None, None, None): raise Refused("invalid_request", [f"civ_rgb, tile_rgb and ship are for pictures; this job is {kind}."])
        return (fetch_music if kind == "music" else fetch_sfx)(i, candidate, allow_rejected)
    civ_rgb, tile_rgb, ship = rgb(civ_rgb, "civ_rgb"), rgb(tile_rgb, "tile_rgb"), ship_opts(ship); d = jp(i); s = status(i)
    if s["state"] == "error": raise Refused("job_failed", [f"the job ended with an error: {s.get('error')}. {s.get('hint', '')}"])
    if s["state"] not in DONE: raise Refused("not_ready", [f"job is {s['state']}. Wait for it first."])
    r, man = read(d / "request.json"), read(d / "manifest.json"); ns = {c["n"]: c for c in man["candidates"]}; n = s["best"] if candidate is None else candidate
    if type(n) is not int or n not in ns: raise Refused("invalid_request", [f"there is no candidate {str(n)[:20]}. Choose from {sorted(ns)}."])
    ok = ns[n]["ok"]; files = {"sheet.png": d / "sheet.png"}; out = dict(id=i, state=s["state"], candidate=n, candidate_ok=ok, best=s["best"], files=files)
    if (d / "preview.png").exists(): files["preview.png"] = d / "preview.png"
    if not ok and not allow_rejected:
        files["manifest.json"] = d / "manifest.json"; out.update(manifest=man, note="This candidate was rejected, so only the sheet is given for looking. Use revise, choose another candidate, or set allow_rejected if you looked at it and judge it usable."); return out
    if not (d / f"cut_{n}.png").exists(): raise Refused("no_cutout", [f"the background of candidate {n} could not be removed, so there is no file to give."])
    with _lock:
        v = d if n == s["best"] else d / f"v{n}"
        if v != d and not (v / "manifest.json").exists():
            v.mkdir(exist_ok=True); civ, cam = geometry(r); c = ns[n]
            m2 = {**man, **deliver(d, r, n, civ, cam, v), "verdict": "accepted" if ok else "REJECTED - do not ship", "best": n, "seed": c.get("seed"), "checks": c.get("checks", c["failed"]), "note": f"candidate {n}, chosen by the caller"}
            write(v / "manifest.json", m2)
        man = read(v / "manifest.json")
        for f in ("manifest.json", "image.png", "image_small.png", "civ_mask.png"):
            if (v / f).exists(): files[f] = v / f
        full, small = v / "image.png", v / "image_small.png"
        if civ_rgb:
            if "civ_mask.png" not in files: raise Refused("invalid_request", ["this job has no civ mask. Ask for it with civ_color: true."])
            h = bytes(civ_rgb).hex(); cf, cs = v / f"civ_{h}.png", v / f"civs_{h}.png"
            if not cs.exists(): t = image.tint(Image.open(full), Image.open(v / "civ_mask.png"), civ_rgb); t.save(cf); t.resize(Image.open(small).size, Image.LANCZOS).save(cs)
            full, small = cf, cs; files["image_civ.png"], files["image_small_civ.png"] = cf, cs
        if tile_rgb:
            p = v / f"tile_{bytes(tile_rgb).hex()}_{bytes(civ_rgb).hex() if civ_rgb else 'x'}.png"
            if not p.exists(): flat_tile(Image.open(full).convert("RGBA"), man, r["kind"], tile_rgb).save(p)
            files["on_tile.png"] = p
        if ship:
            p = v / f"ship_{ship['long_side']}_{ship['max_kb']}_{bytes(civ_rgb).hex() if civ_rgb else 'x'}.png"; pj = p.with_suffix(".json")
            if not pj.exists(): b, info = image.ship(Image.open(full), man["anchor"], ship["long_side"], ship["max_kb"] * 1024); p.write_bytes(b); write(pj, info)
            files["image_ship.png"] = p; out["ship"] = read(pj)
    out["manifest"] = man; return out


def flat_tile(im, man, kind, col):
    """指定した色の六角形(幅96px)に、実寸と3倍で置いた見本"""
    from . import image
    w = Image.new("RGB", (460, 330), (70, 90, 110)); d = ImageDraw.Draw(w)
    for z, cx, cy in ((1, 65, 180), (3, 290, 180)):
        hw, hh = 48 * z, 55.4 * z; d.polygon([(cx, cy - hh), (cx + hw, cy - hh / 2), (cx + hw, cy + hh / 2), (cx, cy + hh), (cx - hw, cy + hh / 2), (cx - hw, cy - hh / 2)], fill=tuple(col))
        sc = z * man["size_px"] / (im.height if kind == "unit" else image.HEX["width"] if kind == "terrain" else max(im.size))
        t = im.resize((max(1, round(im.width * sc)), max(1, round(im.height * sc))), Image.LANCZOS); b = t.getchannel("A").getbbox() or (0, 0, *t.size); w.paste(t, (round(cx - (b[0] + b[2]) / 2), round(cy - (b[1] + b[3]) / 2)), t)
    return w


# ---- 実行側 ----
def _alive(p, word):
    try: q = psutil.Process(int(p.read_text())); return word in " ".join(q.cmdline()) and q
    except (OSError, ValueError, psutil.Error): return None


_woke = [0.]


def wake():
    _woke[0] = time.time()
    (ROOT / "work").mkdir(exist_ok=True); log = open(ROOT / "work/worker.log", "a"); fl = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    a = dict(cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=log)
    try: subprocess.Popen([sys.executable, str(ROOT / "assetfactory.py"), "_worker"], creationflags=fl | subprocess.CREATE_BREAKAWAY_FROM_JOB, **a)
    except OSError: subprocess.Popen([sys.executable, str(ROOT / "assetfactory.py"), "_worker"], creationflags=fl, **a)


def pending():
    """終わっていない依頼を古い順に。終わったものは覚えておき、二度と読まない"""
    o = []
    for d in JOBS.iterdir() if JOBS.is_dir() else ():
        if d.name in _done or not (d / "status.json").exists(): continue
        t = read(d / "status.json")
        if t["state"] in DONE: _done.add(d.name)
        else: o.append((t["created"], d.name, d))
    return [x[2] for x in sorted(o)]


def watch():
    """実行係が落ちていて、残りがあれば起こす"""
    if time.time() - _woke[0] > 20 and pending() and not _alive(ROOT / "work/worker.lock", "_worker"): wake(); return True   # 起こしたばかりの実行係は、まだ鍵を持っていない
    return False


def worker():
    from .gen import Comfy
    lock = ROOT / "work/worker.lock"
    for _ in range(3):
        try: fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY); os.write(fd, str(os.getpid()).encode()); os.close(fd); break
        except FileExistsError:
            time.sleep(.3)
            if _alive(lock, "_worker"): return
            lock.unlink(missing_ok=True)
    else: return
    pf = ROOT / "work/comfy.pid"; o = _alive(pf, str(ROOT / "work"))
    if o: o.kill(); o.wait(20)       # 前の実行係が残した、自分の画像サーバーだけ
    c = Comfy()
    try:
        last = time.time()
        while time.time() - last < IDLE_S:
            q = pending()
            if not q: time.sleep(.5); continue
            run_job(q[0], c); last = time.time()
    finally: c.stop(); lock.unlink(missing_ok=True)
    if pending(): wake()


def run_job(d, c):
    from .gen import Busy, Crash
    from .inspect_vlm import unload
    s = read(d / "status.json"); s["tries"] = s.get("tries", 0) + 1; s["started"] = time.time(); up = lambda st, **k: (s.update(state=st, **k), st in DONE and s.update(seconds=round(time.time() - s["started"], 1)), write(d / "status.json", s))
    if s["tries"] > 2: return up("error", error="interrupted", detail="the job was interrupted twice", hint="Submit it again.")
    for attempt in (1, 2):
        try: r = read(d / "request.json"); (_make_music if r["kind"] == "music" else _make_sfx if r["kind"] == "sfx" else _make)(d, r, c, up, s); break
        except Busy as e: up("error", error="gpu_busy", detail=str(e), hint="Nothing is wrong with the request. Submit it again later."); break
        except Crash as e:
            c.stop(); s.setdefault("incidents", []).append(str(e))
            if attempt == 2: up("error", error="image_server_failed", detail=str(e), hint="The image server failed twice. Submit again; if it repeats, tell the factory owner.")
        except Exception as e: up("error", error="internal", detail=f"{type(e).__name__}: {e}"[:400], hint="This is a factory problem, not a request problem."); break
    unload()


def _make(d, r, c, up, s):
    from . import gen, image, inspect_vlm as vlm
    inp = ROOT / "work/input"; inp.mkdir(parents=True, exist_ok=True); shutil.copy(DATA / "ref.png", inp / "ref.png"); col = r["background"]; k = r["kind"]; sil = civ = cam = None; t0 = time.time()
    if r["shape"] and not r["edit"]:
        parts = sh.check(r["shape"]["parts"]); dep, sil, civ, cam = sh.depth(parts, k == "terrain"); dep.save(inp / f"{d.name}_depth.png")
    if r["edit"]:
        par = JOBS / s["parent"]; ps = read(par / "status.json"); shutil.copy(par / f"raw_{ps['best']}.png", inp / f"{d.name}_prev.png")
    allc = []
    for rnd in range(r["max_rounds"]):
        c.start(lambda st: up(st)); t0 = t0 if rnd else time.time(); up("generating", round=rnd + 1); vlm.unload(); new = []; base = None
        if r["edit"]: mode, imgs, text = "edit", [f"{d.name}_prev.png"], f"{r['edit'].strip().rstrip('.')}. Keep everything else exactly the same: the art style, line work, colors, shape, position, size and camera angle." + gen.bg(col)
        elif k == "icon" and not r["shape"]: mode, imgs, text = "icon", ["ref.png"], gen.style_prompt(r, col, "icon")
        elif k == "terrain" and not r["shape"]: mode, imgs, text = "terrain_ref", ["ref.png"], gen.style_prompt(r, col, "terrain_ref")
        else:
            mode = "shape" if r["shape"] else "words"; base = f"{d.name}_base{rnd}.png"; shutil.copy(c.run(gen.zimg(gen.base_prompt(r, col), 2000 + r["seed"] * 10 + rnd, f"{d.name}_depth.png" if r["shape"] else None)), inp / base); imgs, text = [base, "ref.png"], gen.style_prompt(r, col, mode)
        for j in range(r["candidates"]):
            n = len(allc) + 1; seed = 5000 + r["seed"] * 100 + n; f = c.run(gen.klein(text, seed, imgs)); shutil.copy(f, d / f"raw_{n}.png"); x = dict(n=n, seed=seed, round=rnd + 1); new.append(x); allc.append(x)
        c.free(); up("inspecting", round=rnd + 1)
        for x in new:
            raw = Image.open(d / f"raw_{x['n']}.png").convert("RGB"); rgba, m, info = image.cut(raw); x["checks"] = image.machine_checks(r, raw, m, info, sil)
            if rgba is not None: rgba.save(d / f"cut_{x['n']}.png")
            x["checks"] += vlm.inspect(r, raw); x["ok"] = all(y["ok"] for y in x["checks"])
        vlm.unload()
        if any(x["ok"] for x in allc): break
        if time.time() - t0 > JOB_LIMIT_S: break
    best = min(allc, key=lambda x: (sum(not y["ok"] for y in x["checks"]), x["n"])); ok = best["ok"]
    fs = deliver(d, r, best["n"], civ, cam, d) if (d / f"cut_{best['n']}.png").exists() else {}
    hints = list(dict.fromkeys(y["hint"] for y in best["checks"] if not y["ok"]))
    man = dict(id=d.name, name=r["name"], kind=k, verdict="accepted" if ok else "REJECTED - do not ship", mode=mode, best=best["n"], seed=best["seed"], request_seed=r["seed"], size_px=r["size_px"], models=MODELS, license_note="Generated locally; all models are Apache-2.0.", checks=best["checks"], candidates=[dict(n=x["n"], ok=x["ok"], failed=[y["check"] for y in x["checks"] if not y["ok"]], seed=x["seed"], checks=x["checks"]) for x in allc], **fs)
    write(d / "manifest.json", man); sheet(d, r, allc)
    up("accepted" if ok else "rejected", best=best["n"], rounds=best["round"] if ok else rnd + 1, candidates=[{k: c[k] for k in ("n", "ok", "failed")} for c in man["candidates"]], problems=[f"{y['check']}: {y['detail']}" for y in best["checks"] if not y["ok"]], hints=hints)


def deliver(d, r, n, civ, cam, to):
    from . import image
    im = Image.open(d / f"cut_{n}.png"); k = r["kind"]; box = im.getchannel("A").point(lambda v: 255 * (v > 20)).getbbox()
    if k == "terrain": full, anc, sc = im, (image.HEX["cx"], image.HEX["cy"]), r["size_px"] / image.HEX["width"]
    else:
        full = im.crop(box)
        if cam and k == "facility": gx, gy = (1 - 0) * 512 + (0 - cam["cu"]) / cam["half"] * 512, 512 - (0 - cam["cv"]) / cam["half"] * 512; anc = (gx - box[0], min(gy - box[1], full.height))
        else: anc = (full.width / 2, full.height / 2 if k == "icon" else full.height)
        sc = r["size_px"] / (full.height if k == "unit" else max(full.size))
    full.save(to / "image.png"); sm = full.resize((max(1, round(full.width * sc)), max(1, round(full.height * sc))), Image.LANCZOS); sm.save(to / "image_small.png"); o = dict(anchor=[round(v, 1) for v in anc], anchor_small=[round(v * sc, 1) for v in anc], width=full.width, height=full.height)
    if r["civ_color"]:
        m = Image.fromarray((image.civ_mask(im, civ) * 255).astype(np.uint8)); m = m if k == "terrain" else m.crop(box); m = m.filter(ImageFilter.GaussianBlur(1)); m.save(to / "civ_mask.png"); o["civ_mask_share"] = round(float((np.array(m) > 128).mean()), 3)
    return o


def on_tile(im, r, anc_small):
    """実際の大きさで、標準のマスに置いた絵"""
    from . import image
    if r["kind"] in ("terrain", "icon"): return im
    t = Image.open(DATA / "tile.png").convert("RGBA"); s = 96 / image.HEX["width"]; t = t.resize((round(1024 * s),) * 2, Image.LANCZOS); x, y = image.HEX["cx"] * s, image.HEX["cy"] * s + (10 if r["kind"] == "unit" else 4); a = Image.new("RGBA", t.size); a.alpha_composite(im, (max(0, round(x - anc_small[0])), max(0, round(y - anc_small[1])))); t.alpha_composite(a); return t.crop((24, 0, 130, 130))


def sheet(d, r, allc):
    man = read(d / "manifest.json"); w = Image.new("RGB", (max(len(allc) * 320, 640), 320 + 300), (70, 90, 110)); dr = ImageDraw.Draw(w)
    for i, x in enumerate(allc):
        p = d / f"cut_{x['n']}.png"
        if p.exists(): t = Image.open(p); t = t.crop(t.getbbox()); t.thumbnail((310, 290)); w.paste(t, (i * 320 + 5, 25), t)
        dr.text((i * 320 + 6, 5), f"#{x['n']} " + ("OK" if x["ok"] else "NG: " + ", ".join(y["check"] for y in x["checks"] if not y["ok"]))[:50], fill=(120, 255, 120) if x["ok"] else (255, 150, 150))
    if (d / "image_small.png").exists():
        t = on_tile(Image.open(d / "image_small.png"), r, man["anchor_small"]).convert("RGBA"); w.paste(t, (20, 340), t); b = t.resize((t.width * 2, t.height * 2), Image.LANCZOS); w.paste(b, (180, 340), b); dr.text((20, 322), f"best #{man['best']}: real size, and x2", fill="white")
    w.save(d / "sheet.png")


# ---- 音楽 ----
AUDIO_KEYS = ("loop", "loop_start", "loop_length", "loop_start_s", "loop_length_s", "bars", "seam_similarity", "seam_level_db", "bpm_asked", "bpm_measured", "tempo_confidence", "beats_per_bar", "seconds", "samples", "sample_rate", "channels", "lufs", "lufs_asked", "peak_dbfs")


def seeds(r, n):
    """(LMの種, DiTの種)。LMの種が曲の構造、DiTの種が音色と細部を決める。vary=sound では全候補が同じ構造"""
    v = r["seed"] * 100 + n; return (r["seed"], v) if r["vary"] == "sound" else (v, v)


def _make_music(d, r, c, up, s):
    from . import audio, gen
    allc = []; t0 = time.time()
    for rnd in range(r["max_rounds"]):
        c.start(lambda st: up(st)); up("generating", round=rnd + 1); new = []
        for j in range(r["candidates"]):
            n = len(allc) + 1; lm, dit = seeds(r, n); f = c.run(gen.music(r, lm, dit), limit=600); shutil.copy(f, d / f"raw_{n}.flac"); x = dict(n=n, lm_seed=lm, dit_seed=dit, round=rnd + 1); new.append(x); allc.append(x)
        up("inspecting", round=rnd + 1)
        for x in new:
            y, info, x["checks"] = audio.process(audio.load(d / f"raw_{x['n']}.flac"), r); x["ok"] = all(z["ok"] for z in x["checks"]); x["audio"] = info
            tags = dict(TITLE=r["name"], COMMENT=f"asset-factory job {d.name} candidate {x['n']}")
            if info["loop"]: tags.update(LOOPSTART=info["loop_start"], LOOPLENGTH=info["loop_length"])
            (d / f"cand_{x['n']}.ogg").write_bytes(audio.ogg_bytes(y, tags)); (d / f"cand_{x['n']}.wav").write_bytes(audio.wav_bytes(y))
        if any(x["ok"] for x in allc) or time.time() - t0 > JOB_LIMIT_S: break
    best = min(allc, key=lambda x: (sum(not y["ok"] for y in x["checks"]), -x["audio"].get("seconds", 0), x["n"])); ok = best["ok"]
    for e in ("ogg", "wav"): shutil.copy(d / f"cand_{best['n']}.{e}", d / f"music.{e}")
    man = music_manifest(d, r, allc, best); write(d / "manifest.json", man); sheet_music(d, r, allc, best["n"])
    up("accepted" if ok else "rejected", best=best["n"], rounds=best["round"] if ok else rnd + 1, candidates=[{k: c[k] for k in ("n", "ok", "failed")} for c in man["candidates"]], problems=[f"{y['check']}: {y['detail']}" for y in best["checks"] if not y["ok"]], hints=list(dict.fromkeys(y["hint"] for y in best["checks"] if not y["ok"])))


def music_manifest(d, r, allc, best, note=None):
    return dict(id=d.name, name=r["name"], kind="music", verdict="accepted" if best["ok"] else "REJECTED - do not ship", best=best["n"], lm_seed=best["lm_seed"], dit_seed=best["dit_seed"], request_seed=r["seed"], vary=r["vary"],
                audio={k: best["audio"][k] for k in AUDIO_KEYS if k in best["audio"]}, files=dict(ogg="music.ogg: Ogg Opus 128 kbps, LOOPSTART/LOOPLENGTH tags in samples at 48 kHz when it loops", wav="music.wav: 16-bit PCM, the same audio"),
                models=MUSIC_MODELS, license_note="Generated locally with ACE-Step 1.5 (MIT); the model card allows commercial use of generated music. Nobody has listened to it: listen before shipping.",
                checks=best["checks"], candidates=[dict(n=x["n"], ok=x["ok"], failed=[y["check"] for y in x["checks"] if not y["ok"]], lm_seed=x["lm_seed"], dit_seed=x["dit_seed"], checks=x["checks"], audio={k: x["audio"][k] for k in AUDIO_KEYS if k in x["audio"]}) for x in allc],
                **({"note": note} if note else {}))


def sheet_music(d, r, allc, best):
    """耳の代わりに目で見る一覧: 候補ごとの波形、ループの範囲（色の付いた所）と小節の位置、検品の結果"""
    from . import audio
    W, H = 1000, 110; w = Image.new("RGB", (W, 30 + H * len(allc)), (40, 44, 52)); dr = ImageDraw.Draw(w); top = max(x["audio"]["seconds"] for x in allc)
    dr.text((8, 8), f"{r['name']}: {r['seconds']} s asked, {r['bpm']} BPM, {r['key']}, {'loop' if r['loop'] else 'once'}; one time scale, full width = {top:.1f} s; shaded = the part that repeats; ticks = bars", fill="white")
    for i, x in enumerate(allc):
        y0 = 30 + i * H; a = x["audio"]; y = audio.load(d / f"cand_{x['n']}.ogg")
        head = f"#{x['n']}{' (best)' if x['n'] == best else ''} " + ("OK" if x["ok"] else "NG: " + ", ".join(c["check"] for c in x["checks"] if not c["ok"]))
        dr.text((8, y0 + 2), head, fill=(120, 255, 120) if x["ok"] else (255, 150, 150))
        dr.text((420, y0 + 2), f"{a['seconds']:.1f} s, {a['bpm_measured']} BPM measured, {a['lufs']} LUFS" + (f", loop {a['bars']} bars from {a['loop_start_s']} s, seam {a.get('seam_similarity')}" if "bars" in a else ""), fill=(200, 200, 200))
        audio.draw(dr, y, a, (8, y0 + 18, max(1, round((W - 16) * a["seconds"] / top)), H - 26), x["ok"])
    w.save(d / "sheet.png")


def fetch_music(i, candidate=None, allow_rejected=False):
    d = jp(i); s = status(i)
    if s["state"] == "error": raise Refused("job_failed", [f"the job ended with an error: {s.get('error')}. {s.get('hint', '')}"])
    if s["state"] not in DONE: raise Refused("not_ready", [f"job is {s['state']}. Wait for it first."])
    man = read(d / "manifest.json"); ns = {c["n"]: c for c in man["candidates"]}; n = s["best"] if candidate is None else candidate
    if type(n) is not int or n not in ns: raise Refused("invalid_request", [f"there is no candidate {str(n)[:20]}. Choose from {sorted(ns)}."])
    ok = ns[n]["ok"]; files = {"sheet.png": d / "sheet.png"}; out = dict(id=i, state=s["state"], candidate=n, candidate_ok=ok, best=s["best"], files=files)
    if not ok and not allow_rejected:
        files["manifest.json"] = d / "manifest.json"; out.update(manifest=man, note="This candidate was rejected, so only the sheet is given for looking. Use revise, choose another candidate, or set allow_rejected if you judge it usable."); return out
    with _lock:
        v = d if n == s["best"] else d / f"v{n}"
        if v != d and not (v / "manifest.json").exists():
            v.mkdir(exist_ok=True); c = ns[n]
            for e in ("ogg", "wav"): shutil.copy(d / f"cand_{n}.{e}", v / f"music.{e}")
            write(v / "manifest.json", {**man, "verdict": "accepted" if ok else "REJECTED - do not ship", "best": n, "lm_seed": c["lm_seed"], "dit_seed": c["dit_seed"], "audio": c["audio"], "checks": c["checks"], "note": f"candidate {n}, chosen by the caller"})
        man = read(v / "manifest.json")
    files.update({"music.ogg": v / "music.ogg", "music.wav": v / "music.wav", "manifest.json": v / "manifest.json"}); out.update(manifest=man, audio=man["audio"]); return out


# ---- 効果音 ----
SFX_AUDIO_KEYS = ("seconds", "seconds_asked", "onset_ms", "samples", "sample_rate", "channels", "lufs", "lufs_asked", "peak_dbfs")


def _make_sfx(d, r, c, up, s):
    from . import audio, gen
    allc = []; t0 = time.time()
    for rnd in range(r["max_rounds"]):
        c.start(lambda st: up(st)); up("generating", round=rnd + 1); new = []
        for j in range(r["candidates"]):
            n = len(allc) + 1; seed = 1000 + r["seed"] * 100 + n; f = c.run(gen.sfx(r, seed), limit=300); shutil.copy(f, d / f"raw_{n}.flac"); x = dict(n=n, seed=seed, round=rnd + 1); new.append(x); allc.append(x)
        up("inspecting", round=rnd + 1)
        for x in new:
            y, info, x["checks"] = audio.process_sfx(audio.load(d / f"raw_{x['n']}.flac"), r); x["ok"] = all(z["ok"] for z in x["checks"]); x["audio"] = info
            tags = dict(TITLE=r["name"], COMMENT=f"asset-factory job {d.name} candidate {x['n']}")
            (d / f"cand_{x['n']}.ogg").write_bytes(audio.ogg_bytes(y, tags)); (d / f"cand_{x['n']}.wav").write_bytes(audio.wav_bytes(y))
        if any(x["ok"] for x in allc) or time.time() - t0 > JOB_LIMIT_S: break
    best = min(allc, key=lambda x: (sum(not y["ok"] for y in x["checks"]), abs(x["audio"].get("seconds", 0) - r["seconds"]), x["n"])); ok = best["ok"]
    for e in ("ogg", "wav"): shutil.copy(d / f"cand_{best['n']}.{e}", d / f"sfx.{e}")
    man = sfx_manifest(d, r, allc, best); write(d / "manifest.json", man); sheet_sfx(d, r, allc, best["n"])
    up("accepted" if ok else "rejected", best=best["n"], rounds=best["round"] if ok else rnd + 1, candidates=[{k: c[k] for k in ("n", "ok", "failed")} for c in man["candidates"]], problems=[f"{y['check']}: {y['detail']}" for y in best["checks"] if not y["ok"]], hints=list(dict.fromkeys(y["hint"] for y in best["checks"] if not y["ok"])))


def sfx_manifest(d, r, allc, best, note=None):
    return dict(id=d.name, name=r["name"], kind="sfx", verdict="accepted" if best["ok"] else "REJECTED - do not ship", best=best["n"], seed=best["seed"], request_seed=r["seed"],
                audio={k: best["audio"][k] for k in SFX_AUDIO_KEYS if k in best["audio"]}, files=dict(ogg="sfx.ogg: Ogg Opus 128 kbps", wav="sfx.wav: 16-bit PCM, the same audio"),
                models=SFX_MODELS, license_note="Generated locally with Stable Audio 3 Small-SFX (Stability AI Community License: free commercial use under $1M annual revenue, registration required; outputs owned by user) and T5Gemma (Gemma Terms of Use). Nobody has listened to it: listen before shipping.",
                checks=best["checks"], candidates=[dict(n=x["n"], ok=x["ok"], failed=[y["check"] for y in x["checks"] if not y["ok"]], seed=x["seed"], checks=x["checks"], audio={k: x["audio"][k] for k in SFX_AUDIO_KEYS if k in x["audio"]}) for x in allc],
                **({"note": note} if note else {}))


def sheet_sfx(d, r, allc, best):
    """耳の代わりに目で見る一覧: 候補ごとの波形、20ms のオンセット境界（水色）と目標秒数（黄）、検品の結果"""
    from . import audio
    W, H = 1000, 110; w = Image.new("RGB", (W, 30 + H * len(allc)), (40, 44, 52)); dr = ImageDraw.Draw(w); top = max([float(r["seconds"])] + [x["audio"]["seconds"] for x in allc])
    dr.text((8, 8), f"{r['name']}: {r['seconds']} s asked; one time scale, full width = {top:.2f} s; cyan = 20 ms onset limit; yellow = asked length", fill="white")
    for i, x in enumerate(allc):
        y0 = 30 + i * H; a = x["audio"]; y = audio.load(d / f"cand_{x['n']}.ogg")
        head = f"#{x['n']}{' (best)' if x['n'] == best else ''} " + ("OK" if x["ok"] else "NG: " + ", ".join(c["check"] for c in x["checks"] if not c["ok"]))
        dr.text((8, y0 + 2), head, fill=(120, 255, 120) if x["ok"] else (255, 150, 150))
        dr.text((420, y0 + 2), f"{a['seconds']:.2f} s, onset {a['onset_ms']} ms, {a['lufs']} LUFS, peak {a['peak_dbfs']} dBFS", fill=(200, 200, 200))
        audio.draw_sfx(dr, y, a, (8, y0 + 18, max(1, round((W - 16) * a["seconds"] / top)), H - 26), x["ok"], top)
    w.save(d / "sheet.png")


def fetch_sfx(i, candidate=None, allow_rejected=False):
    d = jp(i); s = status(i)
    if s["state"] == "error": raise Refused("job_failed", [f"the job ended with an error: {s.get('error')}. {s.get('hint', '')}"])
    if s["state"] not in DONE: raise Refused("not_ready", [f"job is {s['state']}. Wait for it first."])
    man = read(d / "manifest.json"); ns = {c["n"]: c for c in man["candidates"]}; n = s["best"] if candidate is None else candidate
    if type(n) is not int or n not in ns: raise Refused("invalid_request", [f"there is no candidate {str(n)[:20]}. Choose from {sorted(ns)}."])
    ok = ns[n]["ok"]; files = {"sheet.png": d / "sheet.png"}; out = dict(id=i, state=s["state"], candidate=n, candidate_ok=ok, best=s["best"], files=files)
    if not ok and not allow_rejected:
        files["manifest.json"] = d / "manifest.json"; out.update(manifest=man, note="This candidate was rejected, so only the sheet is given for looking. Use revise, choose another candidate, or set allow_rejected if you judge it usable."); return out
    with _lock:
        v = d if n == s["best"] else d / f"v{n}"
        if v != d and not (v / "manifest.json").exists():
            v.mkdir(exist_ok=True); c = ns[n]
            for e in ("ogg", "wav"): shutil.copy(d / f"cand_{n}.{e}", v / f"sfx.{e}")
            write(v / "manifest.json", {**man, "verdict": "accepted" if ok else "REJECTED - do not ship", "best": n, "seed": c["seed"], "audio": c["audio"], "checks": c["checks"], "note": f"candidate {n}, chosen by the caller"})
        man = read(v / "manifest.json")
    files.update({"sfx.ogg": v / "sfx.ogg", "sfx.wav": v / "sfx.wav", "manifest.json": v / "manifest.json"}); out.update(manifest=man, audio=man["audio"]); return out
