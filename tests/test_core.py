"""GPUを使わない自動テスト: .venv/Scripts/python tests/test_core.py"""
import sys, pathlib, tempfile, json, unittest; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import numpy as np, warnings; warnings.simplefilter("ignore", ResourceWarning)
from PIL import Image
from factory import core, image, audio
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
        for b in (dict(MUSIC, description="sfx for a button click"), dict(MUSIC, description="sound effect of a sword"), dict(MUSIC, lyrics="la la la")): self.refuse("unsupported", core.submit, b)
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
