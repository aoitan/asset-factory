"""F2: 依頼10件(形あり)を続けて流す。続けて、形なしの8件も同じ条件で流す。seedはF1と別。"""
import sys,json,time; sys.path[:0]=[".","tests"]
from reqs import R; from factory import core
J={}
def sub(n,q):
    try: J[n]=core.submit(q)["id"]
    except core.Refused as e: J[n]=dict(refused=e.code,problems=e.problems)
for k,r in R.items(): sub("shape_"+k,dict(r,seed=2,shape=json.load(open(f"tests/f1/b_{k}.json"))))
sub("09_walk",dict(kind="unit",name="walk",description="a soldier walking, 8 frame walking animation")); sub("10_nokind",dict(name="thing",description="a big ancient statue"))
for k,r in R.items(): sub("words_"+k,dict(r,seed=2))
json.dump(J,open("tests/f2_jobs.json","w",encoding="utf8"),indent=1,ensure_ascii=False); ids=[i for i in J.values() if isinstance(i,str)]; t=time.time()
while any(core.status(i)["state"] not in core.DONE or "seconds" not in core.status(i) for i in ids): time.sleep(5)
for n,i in J.items():
    if isinstance(i,dict): print(n,i); continue
    s=core.status(i); print(n,s["state"],"rounds",s.get("rounds"),s.get("seconds"),[(c["n"],c["failed"]) for c in s.get("candidates",[])],s.get("error"),s.get("detail"))
print("total",round(time.time()-t))
