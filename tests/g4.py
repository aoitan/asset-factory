"""G4: 途中で切れても困らないか。 python tests/g4.py <URL> <トークン1> <トークン2>。このテストが起動した物と受付だけを止める。"""
import sys, json, time, threading, subprocess, urllib.request as ur, psutil, random; sys.path.insert(0, ".")
from factory.config import OLLAMA, ROOT, JOBS; from factory.gen import vram_free; from factory import core
URL = sys.argv[1].rstrip("/"); TK = [open(f).read().strip() for f in sys.argv[2:4]]; S = random.randrange(10000, 900000); Q = lambda n, **k: dict(kind="icon", name=f"g4_{n}", description="warning: a triangle with a bold exclamation mark inside", candidates=1, max_rounds=1, seed=S + n, **k); ok = True


def api(m, p, o=None, t=0, timeout=90): return json.load(ur.urlopen(ur.Request(URL + p, method=m, data=None if o is None else json.dumps(o).encode(), headers={"Authorization": "Bearer " + TK[t]}), timeout=timeout))
def sub(n, t=0, **k): return api("POST", "/v1/jobs", Q(n, **k), t)["id"]
def state(i): return json.loads((JOBS / i / "status.json").read_text(encoding="utf8"))
def wait(ids, t=900):
    e = time.time() + t
    while time.time() < e:
        try:
            s = api("GET", f"/v1/jobs?ids={','.join(ids)}&wait=45")
            if s["all_done"]: return [x["state"] for x in s["jobs"]]
        except OSError: time.sleep(2)
    return ["timeout"]
def until(i, st, t=300):
    e = time.time() + t
    while time.time() < e and state(i)["state"] != st: time.sleep(.2)
    return state(i)["state"] == st
def say(n, good, *a): global ok; ok &= bool(good); print("ok " if good else "NG ", n, *a, flush=True)
fin = lambda r: all(x in ("accepted", "rejected") for x in r)


i = sub(1)
try: api("GET", f"/v1/jobs?ids={i}&wait=45", timeout=3); cut = False
except OSError: cut = True
say("connection lost while waiting", cut and fin(wait([i])))
o = []; n0 = len(list(JOBS.iterdir())); th = [threading.Thread(target=lambda: o.append(sub(2))) for k in range(6)]; [t.start() for t in th]; [t.join() for t in th]; say("same request 6 times at once", len(set(o)) == 1 and len(list(JOBS.iterdir())) == n0 + 1, len(set(o)), "job"); say("  it finishes", fin(wait([o[0]]))); say("  and again after the end", sub(2) == o[0])
i = sub(3, ); until(i, "generating"); time.sleep(2); t = time.time(); c = [p for p in psutil.net_connections("tcp") if p.status == "LISTEN" and p.laddr.port == 8200][0].pid; assert "server.py" in " ".join(psutil.Process(c).cmdline()); psutil.Process(c).kill(); time.sleep(1); subprocess.run(["powershell", "-NoProfile", "-Command", "Start-ScheduledTask -TaskName AssetFactory"], check=True); r = wait([i]); say("server killed while generating, started again", fin(r), r, round(time.time() - t), "s")
i = sub(4); until(i, "generating"); time.sleep(2); psutil.Process(int((ROOT / "work/worker.lock").read_text())).kill(); t = time.time(); tr = state(i).get("tries")
while state(i).get("tries") == tr and time.time() - t < 120: time.sleep(.5)
d = time.time() - t; r = wait([i]); say("worker killed, no new request", d <= 60 and fin(r), f"working again after {d:.0f} s", r)
ids = {}; th = [threading.Thread(target=lambda t, n: ids.__setitem__((t, n), sub(10 + t * 3 + n, t)), args=(t, n)) for t in (0, 1) for n in range(3)]; [x.start() for x in th]; [x.join() for x in th]; r = wait(list(ids.values()), 1500); right = all(json.loads((JOBS / v / "request.json").read_text(encoding="utf8"))["seed"] == S + 10 + t * 3 + n for (t, n), v in ids.items()) and len(set(ids.values())) == 6; say("2 callers, 3 jobs each", fin(r) and right, r)
while (ROOT / "work/worker.lock").exists(): time.sleep(1)
def load(k): ur.urlopen(ur.Request(OLLAMA + "/api/generate", data=json.dumps(dict(model="gemma4:12b-it-qat", keep_alive=k, prompt="hi" if k else "", stream=False, options=dict(num_predict=1))).encode(), headers={"Content-Type": "application/json"}), timeout=200).read()
load("30m"); i = sub(20); w = until(i, "waiting_gpu", 60); time.sleep(330); still = state(i)["state"]; ps = [m["name"] for m in json.load(ur.urlopen(OLLAMA + "/api/ps"))["models"]]; load(0); r = wait([i]); say("GPU busy for over 5 minutes", w and still == "waiting_gpu" and ps and fin(r), still, "other program kept:", ps, "->", r)
while (ROOT / "work/worker.lock").exists(): time.sleep(1)
time.sleep(2); say("GPU given back", vram_free() > 11000, vram_free()); print("G4", "PASS" if ok else "FAIL")
