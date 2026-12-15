"""読み手4つが読み続ける間に1000回書き換えても、どちらも失敗しないか。"""
import sys,time,threading,pathlib,tempfile; sys.path.insert(0,".")
from factory import core
p=pathlib.Path(tempfile.mkdtemp())/"status.json"; core.write(p,{"n":0}); bad=[]; stop=False
def rd():
    while not stop:
        time.sleep(.005)
        try: assert core.read(p) is not None
        except Exception as e: bad.append(repr(e))
T=[threading.Thread(target=rd,daemon=True) for _ in range(4)]; [t.start() for t in T]
for i in range(1000): core.write(p,{"n":i,"x":"y"*2000})
stop=True; [t.join() for t in T]; print("bad reads",len(bad),bad[:2])
