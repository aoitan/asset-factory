"""F1-a: ローカルLLM(qwen3.5:9b)が部品表を書き、診断と下見画像を見て最大5回直す。"""
import sys,json,io,base64,pathlib,urllib.request as ur
sys.path[:0]=[".","tests"]
from reqs import R; from factory import core
from factory.config import *
DOC="""You design simple 3D block models for a strategy game. Answer with JSON {"parts":[...]}.
Axes: x = right, y = up, z = away from the viewer. The ground is y=0. The camera looks down from the front at 35 degrees.
Each part: {"shape": one of box cylinder cone ball dome roof, "name": text, "at":[x,y,z] = center of its BOTTOM, "size":[width,height,depth], "turn": degrees around the vertical axis, "tilt": degrees sideways}
or {"shape":"rod","name":text,"from":[x,y,z],"to":[x,y,z],"thick":number}. "roof" is a gabled roof with its ridge along the width.
A part on top of another starts at y = height of the lower part. Use 3 to 14 big, simple, recognizable parts. Things that must be counted must be clearly apart.
For kind terrain the parts stand on a hexagon: keep x and z between -0.9 and 0.9 and height below 1.2. For other kinds use a total width of about 2.
Example, a well with a roof: {"parts":[{"shape":"cylinder","name":"well","at":[0,0,0],"size":[0.8,0.4,0.8]},{"shape":"rod","name":"post_left","from":[-0.45,0,0],"to":[-0.45,1,0],"thick":0.12},{"shape":"rod","name":"post_right","from":[0.45,0,0],"to":[0.45,1,0],"thick":0.12},{"shape":"roof","name":"roof","at":[0,0.95,0],"size":[1.2,0.35,0.8]}]}"""
V={"type":"array","items":{"type":"number"},"minItems":3,"maxItems":3}
S={"type":"object","properties":{"parts":{"type":"array","maxItems":20,"items":{"anyOf":[{"type":"object","properties":{"shape":{"enum":["box","cylinder","cone","ball","dome","roof"]},"name":{"type":"string"},"at":V,"size":V,"turn":{"type":"number"},"tilt":{"type":"number"}},"required":["shape","name","at","size"]},{"type":"object","properties":{"shape":{"enum":["rod"]},"name":{"type":"string"},"from":V,"to":V,"thick":{"type":"number"}},"required":["shape","name","from","to","thick"]}]}}},"required":["parts"]}
def chat(ms):
    d=dict(model=VLM,stream=False,think=False,format=S,keep_alive="2m",options=dict(temperature=.3,seed=1,num_ctx=12288,num_predict=3000),messages=ms)
    return json.load(ur.urlopen(ur.Request(OLLAMA+"/api/chat",data=json.dumps(d).encode(),headers={"Content-Type":"application/json"}),timeout=400))["message"]["content"]
for k,r in R.items():
    ms=[dict(role="system",content=DOC),dict(role="user",content=f"Design: {r['description']}. kind: {r['kind']}")]; log=[]
    for it in range(1,6):
        t=chat(ms); q=dict(r)
        try:
            q["shape"]=json.loads(t); img,diag=core.preview(q); notes=diag["notes"]; img.save(f"tests/f1/a_{k}_{it}.png"); json.dump(q["shape"],open(f"tests/f1/a_{k}.json","w"),indent=1); b=io.BytesIO(); img.save(b,"PNG"); im=[base64.b64encode(b.getvalue()).decode()]
        except (core.Refused,json.JSONDecodeError) as e: notes=getattr(e,"problems",[str(e)]); im=None
        log.append(len(notes))
        if not notes: break
        m=dict(role="user",content="This is the rendered preview. Fix these problems, and make it look more like the request. Answer with the full JSON again.\n- "+"\n- ".join(notes))
        if im: m["images"]=im
        ms=ms[:2]+[dict(role="assistant",content=t),m]
    print(k,"tries",it,"notes per try",log,flush=True)
from factory.inspect_vlm import unload; unload()
