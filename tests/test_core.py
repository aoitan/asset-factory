"""GPUを使わない自動テスト: .venv/Scripts/python tests/test_core.py"""
import sys, pathlib, tempfile, json, unittest; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import numpy as np, warnings; warnings.simplefilter("ignore", ResourceWarning)
from PIL import Image
from factory import core, image, audio, gen
T = pathlib.Path(tempfile.mkdtemp()); SRC = core.JOBS; core.JOBS = T / "jobs"; core.JOBS.mkdir(); core.ROOT = T; core.wake = lambda: None
WELL = json.loads((pathlib.Path(__file__).parent / "well.json").read_text(encoding="utf8"))


def finish(i, oks=(True, False)):
    """作り終えた状態を、GPUなしで作る"""
    d = core.jp(i); r = core.read(d / "request.json"); cs = []
    for n, ok in enumerate(oks, 1):
        a = np.zeros((1024, 1024, 4), np.uint8); a[300:800, 300:600 + n * 20] = (200, 40, 30, 255); a[500:800, 300:600] = (120, 90, 60, 255); Image.fromarray(a).save(d / f"cut_{n}.png"); Image.fromarray(a).save(d / f"raw_{n}.png"); cs.append(dict(n=n, ok=ok, failed=[] if ok else ["no_text"], seed=n, checks=[]))
    civ, cam = core.geometry(r); core.write(d / "manifest.json", dict(id=i, size_px=r["size_px"], best=1, candidates=cs, checks=[], **core.deliver(d, r, 1, civ, cam, d))); core.sheet(d, r, [dict(n=c["n"], ok=c["ok"], checks=[]) for c in cs])
    s = core.read(d / "status.json"); s.update(state="accepted" if oks[0] else "rejected", best=1); core.write(d / "status.json", s)


MUSIC = dict(kind="music", name="theme", description="calm lyre and frame drum, ancient mediterranean", seconds=40, bpm=120, key="D minor")


def song(bpm=120, bars=20, tail=3.0, seed=0):
    """拍ごとの太鼓と、4小節で一回りする和音。終わりに無音"""
    sr, beat = audio.SR, 60 / bpm; t = np.arange(int((bars * 4 * beat + tail) * sr)) / sr; rng = np.random.default_rng(seed); x = np.zeros_like(t)
    for b in range(bars * 4):
        i = int(b * beat * sr); n = int(.12 * sr); x[i:i + n] += (rng.standard_normal(n) * np.exp(-np.arange(n) / (.02 * sr))) * (1.0 if b % 4 == 0 else .5)
    for k in range(bars):
        f0 = (220, 175, 196, 165)[k % 4]; i, j = int(k * 4 * beat * sr), int((k + 1) * 4 * beat * sr); tt = t[i:j] - t[i]
        x[i:j] += sum(.15 * np.sin(2 * np.pi * f0 * m * tt) for m in (1, 1.25, 1.5)) * np.exp(-tt / 3)
    x[int(bars * 4 * beat * sr):] = 0; return np.stack([x, x]).astype(np.float32) * .3


def finish_music(i, oks=(True, False)):
    """作り終えた状態の音楽の依頼を、GPUなしで作る"""
    d = core.jp(i); r = core.read(d / "request.json"); allc = []
    for n, ok in enumerate(oks, 1):
        y, info, checks = audio.process(song(bars=16 + 4 * n), r); x = dict(n=n, lm_seed=1, dit_seed=100 + n, round=1, ok=ok, checks=checks if ok else checks + [dict(check="length", ok=False, detail="short", hint="")], audio=info); allc.append(x)
        (d / f"cand_{n}.ogg").write_bytes(audio.ogg_bytes(y, dict(LOOPSTART=info.get("loop_start", 0), LOOPLENGTH=info.get("loop_length", 0)))); (d / f"cand_{n}.wav").write_bytes(audio.wav_bytes(y))
    best = allc[0]
    for e in ("ogg", "wav"): (d / f"music.{e}").write_bytes((d / f"cand_1.{e}").read_bytes())
    core.write(d / "manifest.json", core.music_manifest(d, r, allc, best)); core.sheet_music(d, r, allc, 1)
    s = core.read(d / "status.json"); s.update(state="accepted" if oks[0] else "rejected", best=1); core.write(d / "status.json", s)


SFX = dict(kind="sfx", name="melee_hit", description="sharp metallic sword clash hitting wooden shield, crisp dry impact", seconds=0.4)


def hit(dur=0.35, lead=0.05, tail=0.2, freq=180, amp=0.5, seed=0):
    """前後に無音のある短い打撃音。合成テスト用"""
    sr = audio.SR; n_lead = int(lead * sr); n_dur = int(dur * sr); n_tail = int(tail * sr)
    tt = np.arange(n_dur) / sr; rng = np.random.default_rng(seed)
    body = (0.7 * np.sin(2 * np.pi * freq * tt) + 0.3 * rng.standard_normal(n_dur)) * np.exp(-tt / max(dur * 0.25, 0.03))
    x = np.concatenate([np.zeros(n_lead), body, np.zeros(n_tail)]).astype(np.float32) * amp
    return np.stack([x, x])


def finish_sfx(i, oks=(True, False)):
    """作り終えた状態の効果音の依頼を、GPUなしで作る"""
    d = core.jp(i); r = core.read(d / "request.json"); allc = []
    for n, ok in enumerate(oks, 1):
        y, info, checks = audio.process_sfx(hit(dur=0.35 + 0.05 * n), r)
        x = dict(n=n, seed=1000 + r["seed"] * 100 + n, round=1, ok=ok, checks=checks if ok else checks + [dict(check="onset", ok=False, detail="late", hint="")], audio=info); allc.append(x)
        (d / f"cand_{n}.ogg").write_bytes(audio.ogg_bytes(y, dict(TITLE=r["name"]))); (d / f"cand_{n}.wav").write_bytes(audio.wav_bytes(y))
    best = allc[0]
    for e in ("ogg", "wav"): (d / f"sfx.{e}").write_bytes((d / f"cand_1.{e}").read_bytes())
    core.write(d / "manifest.json", core.sfx_manifest(d, r, allc, best)); core.sheet_sfx(d, r, allc, 1)
    s = core.read(d / "status.json"); s.update(state="accepted" if oks[0] else "rejected", best=1); core.write(d / "status.json", s)


class Case(unittest.TestCase):
    def refuse(self, code, f, *a, **k):
        with self.assertRaises(core.Refused) as e: f(*a, **k)
        self.assertEqual(e.exception.code, code); return e.exception.problems

    def test_bad_requests(self):
        for b in (None, [], "x", {}, dict(WELL, kind=["a"]), dict(WELL, kind={}), dict(WELL, size_px=True), dict(WELL, name="../x"), dict(WELL, name="a" * 99), dict(WELL, description="a" * 3000), dict(WELL, must_have=[{"what": 3}]), dict(WELL, must_have=[{"what": "a", "count": True}]), dict(WELL, civ_color="yes"),
                  dict(WELL, background=[]), dict(WELL, edit=5), dict(WELL, shape=5), dict(WELL, shape={"parts": [{"shape": "box", "at": [0, 0, 1e300], "size": [1, 1, 1]}]}), dict(WELL, shape={"parts": [{"shape": "box", "at": [0, 0, float("nan")], "size": [1, 1, 1]}]}),
                  dict(WELL, shape={"parts": [{"shape": "box", "at": [0, 0, 0], "size": [1, 1, 1], "turn": None}]}), dict(WELL, shape={"parts": [{"shape": ["box"]}]}), dict(WELL, extra=1)): self.refuse("invalid_request", core.submit, b)
        self.refuse("unsupported", core.submit, dict(WELL, description="walk cycle of a knight"))
        for i in ("../jobs", "..", "", "a/b", "C:", "x\\y", "nope"): self.refuse("not_found", core.status, i)

    def test_same_request_once(self):
        a = core.submit(dict(WELL, seed=50), client="m", dedupe=True); b = core.submit(dict(WELL, seed=50), client="m", dedupe=True); self.assertEqual(a["id"], b["id"]); self.assertTrue(b["same_request"]); self.assertNotEqual(a["id"], core.submit(dict(WELL, seed=50), client="n", dedupe=True)["id"])
        self.assertNotEqual(a["id"], core.submit(dict(WELL, seed=51), dedupe=True)["id"]); self.assertNotEqual(a["id"], core.submit(dict(WELL, seed=50))["id"])
        d = core.jp(a["id"]); c = core.submit(dict(WELL, seed=52), dedupe=True); s = core.read(core.jp(c["id"]) / "status.json"); core.write(core.jp(c["id"]) / "status.json", dict(s, state="error")); self.assertNotEqual(c["id"], core.submit(dict(WELL, seed=52), dedupe=True)["id"])

    def test_limit(self):
        for n in range(3): core.submit(dict(WELL, seed=60 + n), client="lim", limit=3)
        self.refuse("too_many_jobs", core.submit, dict(WELL, seed=69), client="lim", limit=3); core.submit(dict(WELL, seed=69), client="other", limit=3)

    def test_fetch(self):
        i = core.submit(dict(WELL, seed=70))["id"]; self.refuse("not_ready", core.fetch, i); finish(i); a = core.fetch(i); self.assertIn("image.png", a["files"]); self.assertEqual(a["candidate"], 1)
        b = core.fetch(i, 2); self.assertNotIn("image.png", b["files"]); self.assertIn("note", b)
        c = core.fetch(i, 2, allow_rejected=True); self.assertIn("image.png", c["files"]); self.assertNotEqual(Image.open(a["files"]["image.png"]).size, Image.open(c["files"]["image.png"]).size); self.assertTrue(c["manifest"]["verdict"].startswith("REJECTED")); self.assertEqual(core.fetch(i)["manifest"]["best"], 1)
        for x in (9, "1", True, 1.0): self.refuse("invalid_request", core.fetch, i, x)
        t = core.fetch(i, civ_rgb="#1e46be", tile_rgb=[220, 200, 90]); self.assertIn("on_tile.png", t["files"]); q = np.array(Image.open(t["files"]["image_civ.png"])); o = np.array(Image.open(t["files"]["image.png"])); self.assertGreater(q[50, 100, 2], q[50, 100, 0]); self.assertTrue((q[350, 100] == o[350, 100]).all()); self.assertEqual(Image.open(t["files"]["image_small_civ.png"]).size, Image.open(t["files"]["image_small.png"]).size)
        for x in ("red", [1, 2], [1, 2, 300], "../../a"): self.refuse("invalid_request", core.fetch, i, civ_rgb=x)

    def test_ship(self):
        import io
        i = core.submit(dict(WELL, seed=72))["id"]; finish(i); a = core.fetch(i, ship=dict(long_side=160)); s = a["ship"]; p = a["files"]["image_ship.png"]
        im = Image.open(p); self.assertEqual(max(im.size), 160); self.assertLessEqual(p.stat().st_size, 80 * 1024); self.assertEqual((s["width"], s["height"]), im.size)
        al = np.array(im.convert("RGBA"))[..., 3]; self.assertTrue(al[0].any() and al[:, 0].any() and al[-1].any() and al[:, -1].any())   # 余白なし
        self.assertEqual(core.fetch(i, ship=dict(long_side=160))["ship"], s)   # 2回目は同じもの
        big = core.fetch(i, ship=dict(long_side=5000 // 5))["ship"]; self.assertIn("not enlarged", " ".join(big["steps"]))
        for x in (dict(long_side=8), dict(max_kb=80), dict(long_side=100, max_kb=2), dict(long_side=100, x=1), dict(long_side="100"), 100): self.refuse("invalid_request", core.fetch, i, ship=x)
        n = np.random.default_rng(1).integers(0, 255, (700, 700, 4), np.uint8); n[..., 3] = 255   # 縮めにくい絵
        b, info = image.ship(Image.fromarray(n), (350, 700), 600, 30 * 1024); self.assertLessEqual(len(b), 30 * 1024); self.assertLess(max(info["width"], info["height"]), 600); self.assertEqual(info["colors"], 64)
        q = Image.open(io.BytesIO(b)).convert("RGBA"); self.assertEqual((q.width, q.height), (info["width"], info["height"])); self.assertAlmostEqual(info["anchor"][1], q.height, delta=1)

    def test_rejected(self):
        i = core.submit(dict(WELL, seed=71))["id"]; finish(i, (False, False)); self.assertNotIn("image.png", core.fetch(i)["files"]); self.assertIn("image.png", core.fetch(i, allow_rejected=True)["files"])

    def test_revise(self):
        i = core.submit(dict(WELL, seed=72))["id"]; self.refuse("invalid_request", core.revise, i, {"edit": "remove it"}); self.refuse("invalid_request", core.revise, i, []); self.refuse("invalid_request", core.revise, i, {"shape": {"parts_update": None}}); self.refuse("invalid_request", core.revise, i, {"shape": {"parts_update": {"zzz": None}}})
        n = core.revise(i, {"shape": {"parts_update": {"roof": {"size": [1.4, .4, .9]}}}})["id"]; self.assertEqual(core.read(core.jp(n) / "request.json")["shape"]["parts"][3]["size"], [1.4, .4, .9])


    def test_music_requests(self):
        r = core.normalize(dict(MUSIC)); self.assertEqual((r["loop"], r["vary"], r["time_signature"], r["candidates"], r["loudness_lufs"]), (True, "sound", 4, 2, -18))
        for b in (dict(MUSIC, seconds=200), dict(MUSIC, seconds=30.5), dict(MUSIC, bpm=10), dict(MUSIC, key="H major"), dict(MUSIC, time_signature="4"), dict(MUSIC, loop="yes"), dict(MUSIC, vary="x"), dict(MUSIC, loudness_lufs=0),
                  dict(MUSIC, size_px=40), dict(MUSIC, shape={}), dict(MUSIC, description="x"), dict(MUSIC, name="a b"), dict(MUSIC, loudness_lufs=True)): self.refuse("invalid_request", core.submit, b)
        for b in (dict(MUSIC, description="sfx for a button click"), dict(MUSIC, description="sound effect of a sword")): self.refuse("invalid_request", core.submit, b)
        self.refuse("unsupported", core.submit, dict(MUSIC, lyrics="la la la"))
        core.normalize(dict(MUSIC, description="animated lively tune for the movie-like intro frames"))   # 絵の断り文句は音楽には当てない
        core.normalize(dict(WELL, description="a music hall with a round stone well"))                     # 絵の説明に music があってもよい
        self.refuse("no_shape", core.preview, dict(MUSIC)); self.assertIn("music", core.KINDS)

    def test_music_seeds(self):
        r = core.normalize(dict(MUSIC, seed=3)); self.assertEqual([core.seeds(r, n) for n in (1, 2)], [(3, 301), (3, 302)])
        r = core.normalize(dict(MUSIC, seed=3, vary="structure")); self.assertEqual([core.seeds(r, n) for n in (1, 2)], [(301, 301), (302, 302)])

    def test_music_process(self):
        r = core.normalize(dict(MUSIC)); y, info, checks = audio.process(song(), r); bar = 4 * 60 / 120 * audio.SR
        self.assertTrue(all(c["ok"] for c in checks), checks); self.assertAlmostEqual(info["bpm_measured"], 120, delta=.5)
        self.assertAlmostEqual(info["loop_length"] / bar, info["bars"], delta=.02); self.assertGreaterEqual(info["bars"], 12)     # 小節の切れ目で、長く
        self.assertEqual(y.shape[1], info["loop_start"] + info["loop_length"]); self.assertAlmostEqual(info["lufs"], -18, delta=.5); self.assertLessEqual(info["peak_dbfs"], -1)
        z, i2, _ = audio.process(song(), dict(r, loop=False)); self.assertNotIn("loop_start", i2); self.assertLess(z.shape[1], song().shape[1] - 2 * audio.SR)   # 末尾の無音を切る
        _, _, c3 = audio.process(np.zeros((2, 10 * audio.SR), np.float32), r); self.assertFalse(next(c for c in c3 if c["check"] == "not_silent")["ok"])
        loud = song() * 20; self.assertLessEqual(audio.peak_db(audio.limit(loud, 10 ** (-1 / 20))), -1 + 1e-3)
        o = audio.ogg_bytes(y, dict(LOOPSTART=info["loop_start"], LOOPLENGTH=info["loop_length"])); import av, io
        c = av.open(io.BytesIO(o)); self.assertEqual(c.streams.audio[0].metadata["LOOPLENGTH"], str(info["loop_length"])); self.assertEqual(sum(f.samples for f in c.decode(audio=0)), y.shape[1])   # 長さが1サンプルも変わらない
        self.assertEqual(audio.load(io.BytesIO(audio.wav_bytes(y))).shape, y.shape)

    def test_music_fetch(self):
        i = core.submit(dict(MUSIC, seed=80))["id"]; self.refuse("not_ready", core.fetch, i); finish_music(i); a = core.fetch(i)
        self.assertEqual(set(a["files"]), {"sheet.png", "music.ogg", "music.wav", "manifest.json"}); self.assertTrue(a["audio"]["loop"]); self.assertIn("MIT", a["manifest"]["license_note"])
        b = core.fetch(i, 2); self.assertNotIn("music.ogg", b["files"]); c = core.fetch(i, 2, allow_rejected=True); self.assertTrue(c["manifest"]["verdict"].startswith("REJECTED")); self.assertNotEqual(c["audio"]["samples"], a["audio"]["samples"])
        self.assertEqual(core.fetch(i)["manifest"]["best"], 1)
        for k in (dict(civ_rgb=[1, 2, 3]), dict(tile_rgb=[1, 2, 3]), dict(ship=dict(long_side=100))): self.refuse("invalid_request", core.fetch, i, **k)
        n = core.revise(i, {"seed": 81, "vary": "structure"})["id"]; q = core.read(core.jp(n) / "request.json"); self.assertEqual((q["seed"], q["vary"], q["bpm"]), (81, "structure", 120))
        self.refuse("invalid_request", core.revise, i, {"edit": "louder drums"})

    def test_sfx_requests(self):
        r = core.normalize(dict(SFX)); self.assertEqual((r["seconds"], r["loudness_lufs"], r["candidates"], r["max_rounds"], r["seed"]), (0.4, -18, 2, 2, 1))
        self.assertEqual(core.normalize(dict(SFX, seconds=0.1))["seconds"], 0.1)
        self.assertEqual(core.normalize(dict(SFX, seconds=5.0))["seconds"], 5.0)
        self.assertEqual(core.normalize(dict(SFX, seconds=1))["seconds"], 1)
        self.assertIn("sfx", core.KINDS); self.assertNotIn("sound effect", core.UNSUPPORTED)
        for b in (dict(SFX, seconds=0.05), dict(SFX, seconds=5.1), dict(SFX, seconds=True), dict(SFX, seconds="0.4"), dict(SFX, loudness_lufs=0), dict(SFX, loudness_lufs=True),
                  dict(SFX, bpm=120), dict(SFX, key="D minor"), dict(SFX, size_px=40), dict(SFX, shape={}), dict(SFX, description="short"), dict(SFX, name="a b")): self.refuse("invalid_request", core.submit, b)
        self.refuse("unsupported", core.submit, dict(SFX, lyrics="la la la"))
        core.normalize(dict(SFX, description="animated cartoon spring boing sound effect for a movie scene"))
        self.refuse("no_shape", core.preview, dict(SFX))

    def test_sfx_workflow(self):
        r = core.normalize(dict(SFX, seconds=0.4)); g = gen.sfx(r, 1234)
        self.assertEqual(g["1"]["class_type"], "CheckpointLoaderSimple")
        self.assertEqual(g["1"]["inputs"]["ckpt_name"], "stable_audio_3_small_sfx.safetensors")
        self.assertEqual(g["2"]["inputs"]["clip_name"], "t5gemma_b_b_ul2.safetensors")
        self.assertTrue(g["3"]["inputs"]["text"].startswith("TrackType: SFX, "))
        self.assertEqual(g["5"]["class_type"], "ConditioningStableAudio")
        self.assertEqual(g["5"]["inputs"]["seconds_total"], 1.0)
        self.assertEqual(g["6"]["inputs"]["seconds"], 3.0)
        self.assertEqual(g["7"]["inputs"]["model"], ["1", 0])
        self.assertEqual(g["7"]["inputs"]["positive"], ["5", 0])
        self.assertEqual(g["7"]["inputs"]["negative"], ["5", 1])
        self.assertEqual(g["7"]["inputs"]["sampler_name"], "lcm")
        self.assertEqual(g["8"]["inputs"]["vae"], ["1", 2])
        self.assertEqual(g["9"]["class_type"], "SaveAudio")
        self.assertNotIn("ModelComputeDtype", [nd["class_type"] for nd in g.values()])
        self.assertNotIn("VAEComputeDtype", [nd["class_type"] for nd in g.values()])
        r2 = core.normalize(dict(SFX, description="TrackType: SFX, heavy drum impact hit", seconds=2.0)); g2 = gen.sfx(r2, 5678)
        self.assertFalse(g2["3"]["inputs"]["text"].startswith("TrackType: SFX, TrackType:"))
        self.assertEqual(g2["5"]["inputs"]["seconds_total"], 2.0)
        self.assertEqual(g2["6"]["inputs"]["seconds"], 3.0)
        r3 = core.normalize(dict(SFX, seconds=3.0)); g3 = gen.sfx(r3, 9012)
        self.assertEqual(g3["5"]["inputs"]["seconds_total"], 3.0)
        self.assertEqual(g3["6"]["inputs"]["seconds"], 4.0)

    def test_sfx_process(self):
        import av, io
        r = core.normalize(dict(SFX, seconds=0.4))
        y, info, checks = audio.process_sfx(hit(dur=0.35, lead=0.1, tail=0.2), r)
        self.assertEqual([c["check"] for c in checks], ["valid_signal", "not_silent", "onset", "length", "peak"])
        self.assertTrue(all(c["ok"] for c in checks), checks)
        self.assertLessEqual(info["onset_ms"], 20.0); self.assertLessEqual(info["peak_dbfs"], -1.0)
        self.assertAlmostEqual(info["lufs"], -18.0, delta=1.0)
        # 3.0秒バッファ内の0.1秒極短SEでも5検品が通り、音量揃えが効く
        rs = core.normalize(dict(SFX, seconds=0.1))
        ys, infos, cs = audio.process_sfx(hit(dur=0.1, lead=0.2, tail=2.7, amp=0.2), rs)
        self.assertTrue(all(c["ok"] for c in cs), cs); self.assertGreater(infos["lufs"], -30.0); self.assertLessEqual(infos["peak_dbfs"], -1.0)
        # 無音・一定 DC・微小ノイズ付き破損 DC・NaN -> valid_signal と not_silent がともに不合格
        rng_bad = np.random.default_rng(42)
        for bad_raw in (
            np.zeros((2, int(0.5 * audio.SR)), np.float32),
            np.full((2, int(0.5 * audio.SR)), -1.0, np.float32),
            (-1.0 + rng_bad.standard_normal((2, int(0.5 * audio.SR))) * 3e-6).astype(np.float32),
            np.full((2, int(0.5 * audio.SR)), np.nan, np.float32),
        ):
            _, _, c_bad = audio.process_sfx(bad_raw, r)
            self.assertFalse(next(c for c in c_bad if c["check"] == "valid_signal")["ok"])
            self.assertFalse(next(c for c in c_bad if c["check"] == "not_silent")["ok"])
        # 20ms超の弱いノイズ後に鳴る -> onset 不合格
        sr = audio.SR; pre_n = int(0.05 * sr); rng = np.random.default_rng(7)
        weak = (rng.standard_normal(pre_n) * 0.025).astype(np.float32)  # 約 -32 dB: audible_sfx (-35 dB閾値) に残るが onset_ms (-25 dB閾値) より低い
        main_n = int(0.3 * sr); tt = np.arange(main_n) / sr
        main = (np.sin(2 * np.pi * 300 * tt) * np.exp(-tt / 0.1) * 0.8).astype(np.float32)
        slow = np.stack([np.concatenate([weak, main]), np.concatenate([weak, main])])
        _, i_slow, c_slow = audio.process_sfx(slow, r)
        self.assertGreater(i_slow["onset_ms"], 20.0); self.assertFalse(next(c for c in c_slow if c["check"] == "onset")["ok"])
        # 長さが大きく外れる -> length 不合格
        _, _, c_len = audio.process_sfx(hit(dur=2.5, lead=0.0, tail=0.0), r)
        self.assertFalse(next(c for c in c_len if c["check"] == "length")["ok"])
        # 過大入力 -> ピークが -1 dBFS 以下に抑えられる
        _, i_loud, c_loud = audio.process_sfx(hit(dur=0.35, lead=0.0, tail=0.0, amp=10.0), r)
        self.assertLessEqual(i_loud["peak_dbfs"], -1.0); self.assertTrue(next(c for c in c_loud if c["check"] == "peak")["ok"])
        # OGG/WAV 往復
        o = audio.ogg_bytes(y, dict(TITLE="melee_hit")); c = av.open(io.BytesIO(o))
        self.assertEqual(sum(f.samples for f in c.decode(audio=0)), y.shape[1]); c.close()
        self.assertEqual(audio.load(io.BytesIO(audio.wav_bytes(y))).shape, y.shape)

    def test_sfx_fetch(self):
        i = core.submit(dict(SFX, seed=90))["id"]; self.refuse("not_ready", core.fetch, i); finish_sfx(i); a = core.fetch(i)
        self.assertEqual(set(a["files"]), {"sheet.png", "sfx.ogg", "sfx.wav", "manifest.json"})
        self.assertIn("onset_ms", a["audio"]); self.assertIn("Stability AI Community License", a["manifest"]["license_note"])
        self.assertIn("Nobody has listened", a["manifest"]["license_note"])
        b = core.fetch(i, 2); self.assertNotIn("sfx.ogg", b["files"])
        c = core.fetch(i, 2, allow_rejected=True); self.assertTrue(c["manifest"]["verdict"].startswith("REJECTED"))
        self.assertEqual(core.fetch(i)["manifest"]["best"], 1)
        for k in (dict(civ_rgb=[1, 2, 3]), dict(tile_rgb=[1, 2, 3]), dict(ship=dict(long_side=100))): self.refuse("invalid_request", core.fetch, i, **k)
        n = core.revise(i, {"seed": 91, "seconds": 0.7})["id"]; q = core.read(core.jp(n) / "request.json")
        self.assertEqual((q["seed"], q["seconds"]), (91, 0.7))
        self.refuse("invalid_request", core.revise, i, {"edit": "sharper impact"})

class Old(unittest.TestCase):
    def test_same_delivery_as_before(self):
        """直す前に作った依頼を作り直しても、納品物が1画素も変わらない"""
        n = 0
        for d in sorted(x for x in SRC.iterdir() if (x / "status.json").exists()) if SRC.is_dir() else ():
            s = core.read(d / "status.json")
            if s["state"] not in ("accepted", "rejected") or not (d / "image.png").exists() or n >= 12: continue
            r = core.read(d / "request.json"); t = T / "old" / d.name; t.mkdir(parents=True); civ, cam = core.geometry(r); m = core.deliver(d, r, s["best"], civ, cam, t); old = core.read(d / "manifest.json"); n += 1
            self.assertEqual(m["anchor"], old["anchor"])
            for f in ("image.png", "image_small.png", "civ_mask.png"):
                if (d / f).exists(): self.assertTrue((np.array(Image.open(d / f)) == np.array(Image.open(t / f))).all(), (d.name, f))
        print("checked old jobs:", n)


if __name__ == "__main__": unittest.main(warnings="ignore")
