"""GPUを使わない自動テスト: .venv/Scripts/python tests/test_core.py"""
import sys, pathlib, tempfile, json, unittest; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import numpy as np, warnings; warnings.simplefilter("ignore", ResourceWarning)
from PIL import Image
from factory import core, image
T = pathlib.Path(tempfile.mkdtemp()); SRC = core.JOBS; core.JOBS = T / "jobs"; core.JOBS.mkdir(); core.ROOT = T; core.wake = lambda: None
WELL = json.loads((pathlib.Path(__file__).parent / "well.json").read_text(encoding="utf8"))


def finish(i, oks=(True, False)):
    """作り終えた状態を、GPUなしで作る"""
    d = core.jp(i); r = core.read(d / "request.json"); cs = []
    for n, ok in enumerate(oks, 1):
        a = np.zeros((1024, 1024, 4), np.uint8); a[300:800, 300:600 + n * 20] = (200, 40, 30, 255); a[500:800, 300:600] = (120, 90, 60, 255); Image.fromarray(a).save(d / f"cut_{n}.png"); Image.fromarray(a).save(d / f"raw_{n}.png"); cs.append(dict(n=n, ok=ok, failed=[] if ok else ["no_text"], seed=n, checks=[]))
    civ, cam = core.geometry(r); core.write(d / "manifest.json", dict(id=i, size_px=r["size_px"], best=1, candidates=cs, checks=[], **core.deliver(d, r, 1, civ, cam, d))); core.sheet(d, r, [dict(n=c["n"], ok=c["ok"], checks=[]) for c in cs])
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
