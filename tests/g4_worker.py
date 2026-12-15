"""G4のうち「実行係が落ちたら1分以内に再開」だけを3回測る。 python tests/g4_worker.py <URL> <トークン>"""
import sys, json, time, random, urllib.request as ur, psutil; sys.path.insert(0, ".")
from factory.config import ROOT; from factory import core
URL, TOK = sys.argv[1], open(sys.argv[2]).read().strip(); L = ROOT / "work/worker.lock"; res = []
for n in range(3):
    b = json.dumps(dict(kind="icon", name="g4_w", description="warning: a triangle with a bold exclamation mark inside", candidates=1, max_rounds=1, seed=random.randrange(10 ** 6))).encode()
    i = json.load(ur.urlopen(ur.Request(URL + "/v1/jobs", data=b, headers={"Authorization": "Bearer " + TOK})))["id"]; st = lambda: core.read(core.JOBS / i / "status.json")
    while st()["state"] != "generating": time.sleep(.2)
    time.sleep(3); p = int(L.read_text()); psutil.Process(p).kill(); t = time.time(); up = None
    while st().get("tries") != 2:
        if up is None and (q := core._alive(L, "_worker")) and q.pid != p: up = time.time() - t
        time.sleep(.2)
    d = time.time() - t
    while st()["state"] not in core.DONE: time.sleep(.5)
    res.append(d); print(f"worker back after {up or d:.0f} s, drawing again after {d:.0f} s, {st()['state']}", flush=True)
print("PASS" if max(res) <= 60 else "FAIL")
