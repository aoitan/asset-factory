"""F5: 安定性。自分で起動したものと、このテストが読み込ませたOllamaモデルだけを扱う。"""
import sys,json,time,os,subprocess,hashlib,psutil,urllib.request as ur; sys.path[:0]=[".","tests"]
from reqs import R; from factory import core; from factory.config import *; from factory.gen import vram_free
CLI=[sys.executable,"-X","utf8","assetfactory.py"]; Q=dict(R["warning"],seed=7,candidates=1,max_rounds=1)
def wait(i,t=400,until=core.DONE):
    e=time.time()+t
    while time.time()<e:
        s=core.status(i)
        if s["state"] in until and (until!=core.DONE or "seconds" in s): return s
        time.sleep(.3)
    return core.status(i)
def idle(t=120):
    e=time.time()+t
    while time.time()<e and (ROOT/"work/worker.lock").exists(): time.sleep(1)
    time.sleep(2); return dict(lock=(ROOT/"work/worker.lock").exists(),comfy=any("main.py" in " ".join(p.info["cmdline"] or []) and str(ROOT/"work") in " ".join(p.info["cmdline"] or []) for p in psutil.process_iter(["cmdline"])),free=vram_free())
h=lambda i:hashlib.sha256((JOBS/i/"raw_1.png").read_bytes()).hexdigest()[:12]
px=lambda i:__import__("numpy").array(__import__("PIL.Image").Image.open(JOBS/i/"raw_1.png"))
json.dump(Q,open("tests/q.json","w"))
print("0 idle",idle(),flush=True)
# 1+2: 別々のプロセスが同時に同じ依頼
P=[subprocess.Popen(CLI+["submit","tests/q.json","--wait","400"],stdout=subprocess.PIPE,text=True,encoding="utf8") for _ in(1,2)]; O=[json.loads(p.communicate()[0]) for p in P]
print("2 concurrent",[(o["id"],o["state"]) for o in O]); print("1 same picture",bool((px(O[0]["id"])==px(O[1]["id"])).all()),flush=True)
# 3: 生成中に画像サーバーを落とす
i=core.submit(dict(Q,seed=8,candidates=3))["id"]; wait(i,200,("generating",)); time.sleep(4); pid=int((ROOT/"work/comfy.pid").read_text()); psutil.Process(pid).kill(); s=wait(i); print("3 server killed",s["state"],s.get("incidents"),s.get("seconds"),flush=True)
# 3b: 実行係ごと落とす -> 次の依頼で続きから
i=core.submit(dict(Q,seed=9))["id"]; wait(i,200,("generating",)); time.sleep(2); psutil.Process(int((ROOT/"work/worker.lock").read_text())).kill(); time.sleep(1); j=core.submit(dict(Q,seed=10))["id"]; print("3b worker killed",wait(i)["state"],wait(j)["state"],flush=True)
print("5 after",idle(),flush=True)
# 4: 別のプログラムがGPUを使用中
def load(keep): ur.urlopen(ur.Request(OLLAMA+"/api/generate",data=json.dumps(dict(model="gemma4:12b-it-qat",keep_alive=keep,prompt="hi" if keep else "",stream=False,options=dict(num_predict=1))).encode(),headers={"Content-Type":"application/json"}),timeout=200).read()
load("10m"); print("other program loaded, free",vram_free()); os.environ["AF_GPU_WAIT"]="25"; i=core.submit(dict(Q,seed=11))["id"]; a=wait(i,60,("waiting_gpu",))["state"]; s=wait(i,120); ps=json.load(ur.urlopen(OLLAMA+"/api/ps"))["models"]
print("4a never freed",a,"->",s["state"],s.get("error"),s.get("detail"),"| other still loaded:",[m["name"] for m in ps],flush=True); idle()
os.environ["AF_GPU_WAIT"]="300"; i=core.submit(dict(Q,seed=12))["id"]; a=wait(i,60,("waiting_gpu",))["state"]; time.sleep(8); load(0); s=wait(i); print("4b freed later",a,"->",s["state"],flush=True); print("end",idle())
