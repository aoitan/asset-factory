"""受付の権限と上限のテスト(GPUなし): .venv/Scripts/python tests/test_service.py"""
import sys, pathlib, tempfile, json, asyncio, unittest, warnings; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent)); warnings.simplefilter("ignore", ResourceWarning)
from factory import core, service as sv
T = pathlib.Path(tempfile.mkdtemp()); core.JOBS = T / "jobs"; core.JOBS.mkdir(); core.ROOT = T; core.wake = lambda: None; sv.SEC = T / "private/server.json"; sv.LOG = T / "access.log"
W = json.loads((pathlib.Path(__file__).parent / "well.json").read_text(encoding="utf8"))
sys.path.insert(0, str(pathlib.Path(__file__).parent)); import test_core; test_core.core.JOBS = core.JOBS


class Case(unittest.TestCase):
    def refuse(self, code, f, *a):
        with self.assertRaises(core.Refused) as e: f(*a)
        self.assertEqual(e.exception.code, code); return e.exception.problems

    def test_tokens_see_only_their_jobs(self):
        a = sv.submit("pc-a", dict(W, seed=1))["id"]; test_core.finish(a)
        self.assertEqual(sv.fetch("pc-a", a)[0]["id"], a); self.assertEqual(asyncio.run(sv.wait("pc-a", [a], 0))["jobs"][0]["id"], a)
        p1 = self.refuse("not_found", sv.fetch, "pc-b", a); p2 = self.refuse("not_found", sv.fetch, "pc-b", "nope"); self.assertEqual(p1[0].replace(a, "X"), p2[0].replace("nope", "X"))   # あるかどうかも分からない
        self.refuse("not_found", sv.revise, "pc-b", a, {"seed": 2}); self.refuse("not_found", lambda: asyncio.run(sv.wait("pc-b", [a], 0)))
        b = sv.submit("pc-b", dict(W, seed=1))["id"]; self.assertNotEqual(a, b); self.assertEqual(sv.submit("pc-a", dict(W, seed=1))["id"], a)   # 同じ依頼でも、別のトークンとは共有しない
        self.refuse("not_found", sv.fetch, "pc-a", "../private")

    def test_music_downloads(self):
        a = sv.submit("pc-m", dict(test_core.MUSIC, seed=5))["id"]; test_core.finish_music(a); o, files = sv.fetch("pc-m", a)
        self.assertEqual(set(o["files"]), {"sheet.png", "music.ogg", "music.wav", "manifest.json"}); self.assertIn("loop_start", o["audio"])
        for name in ("music.ogg", "music.wav"):
            tok = o["files"][name].split("/v1/files/")[1].split("/")[0]; self.assertEqual(sv.opened(tok, name), files[name].resolve()); self.assertIsNone(sv.opened(tok, "music.mp3"))
        self.refuse("not_found", sv.fetch, "pc-x", a); self.assertIn("music", sv.kinds()["kinds"]); self.assertIn("D minor", sv.kinds()["music_keys"])

    def test_sfx_downloads(self):
        a = sv.submit("pc-s", dict(test_core.SFX, seed=7))["id"]; test_core.finish_sfx(a); o, files = sv.fetch("pc-s", a)
        self.assertEqual(set(o["files"]), {"sheet.png", "sfx.ogg", "sfx.wav", "manifest.json"}); self.assertIn("onset_ms", o["audio"])
        for name in ("sfx.ogg", "sfx.wav"):
            tok = o["files"][name].split("/v1/files/")[1].split("/")[0]; self.assertEqual(sv.opened(tok, name), files[name].resolve()); self.assertIsNone(sv.opened(tok, "sfx.mp3"))
        self.refuse("not_found", sv.fetch, "pc-x", a); self.assertIn("sfx", sv.kinds()["kinds"]); self.assertNotIn("sound effect", sv.kinds()["cannot"])

    def test_limits(self):
        for n in range(sv.MAX_OPEN): sv.submit("busy", dict(W, seed=100 + n))
        self.refuse("too_many_jobs", sv.submit, "busy", dict(W, seed=99)); sv.submit("calm", dict(W, seed=99))
        old = sv.RATE["job"]; sv.RATE["job"] = (3, 3600)
        try:
            for n in range(3): sv.quota("fast", "job")
            p = self.refuse("rate_limited", sv.quota, "fast", "job"); self.assertIn("60 minutes", p[0]); sv.quota("slow", "job")
        finally: sv.RATE["job"] = old

    def test_limits_per_token(self):
        c = sv.conf(); c["tokens"].update(big="x", small="y"); c["limits"] = dict(big=dict(open=16, jobs_per_hour=60)); sv.save(c)
        self.assertEqual(sv.limits("big"), dict(open=16, jobs_per_hour=60)); self.assertEqual(sv.limits("small"), dict(open=8, jobs_per_hour=30))
        for n in range(16): sv.submit("big", dict(W, seed=300 + n))
        self.assertIn("16 unfinished", self.refuse("too_many_jobs", sv.submit, "big", dict(W, seed=399))[0])
        for n in range(8): sv.submit("small", dict(W, seed=400 + n))
        self.assertIn("8 unfinished", self.refuse("too_many_jobs", sv.submit, "small", dict(W, seed=499))[0])
        sv._used.clear()
        for n in range(60): sv.quota("big", "job", sv.limits("big")["jobs_per_hour"])
        self.assertIn("60 times", self.refuse("rate_limited", sv.quota, "big", "job", 60)[0])
        for n in range(30): sv.quota("small", "job", 30)
        self.refuse("rate_limited", sv.quota, "small", "job", 30); sv._used.clear()
        q = sv._used[("lowered", "job")]; now = sv.time.time(); q.extend([now - 3000] * 30 + [now - 60] * 30)   # 60回の上限を30回に下げた直後
        p = self.refuse("rate_limited", sv.quota, "lowered", "job", 30)[0]; self.assertIn("60 times", p); self.assertIn("Wait 60 minutes", p); sv._used.clear()

    def test_gpu_lock_is_shared_between_processes(self):
        import subprocess
        from factory import gen
        old = gen.GPU_LOCK; gen.GPU_LOCK = T / "gpu.lock"; a = gen.GpuLock()
        other = [sys.executable, "-c", f"import sys; sys.path.insert(0, {str(pathlib.Path(__file__).resolve().parent.parent)!r}); from factory import gen; import pathlib; gen.GPU_LOCK = pathlib.Path({str(T / 'gpu.lock')!r}); print(gen.GpuLock().take())"]
        try:
            self.assertTrue(a.take()); self.assertEqual(subprocess.run(other, capture_output=True, text=True).stdout.strip(), "False")
            a.drop(); self.assertEqual(subprocess.run(other, capture_output=True, text=True).stdout.strip(), "True")
        finally: a.drop(); gen.GPU_LOCK = old


if __name__ == "__main__": unittest.main(warnings="ignore")
