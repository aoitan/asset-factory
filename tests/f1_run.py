import sys,json,time; sys.path[:0]=[".","tests"]
from reqs import R; from factory import core
J={}
for m in"cba":
    for k,r in R.items():
        q=dict(r,max_rounds=1,candidates=2)
        if m!="c": q["shape"]=json.load(open(f"tests/f1/{m}_{k}.json"))
        try: J[f"{m}_{k}"]=core.submit(q)["id"]
        except core.Refused as e: print(m,k,e.problems)
json.dump(J,open("tests/f1/jobs.json","w"),indent=1); t=time.time()
while any(core.status(i)["state"] not in core.DONE for i in J.values()): time.sleep(5)
for n,i in J.items(): s=core.status(i); print(n,s["state"],s.get("seconds"),s.get("problems"),s.get("error"),s.get("detail"))
print("total",round(time.time()-t))
