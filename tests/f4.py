"""F4: 納品物(image_small/anchor_small/civ_maskだけ使う)を既存素材と同じ盤面へ。"""
import sys,json,pathlib; sys.path[:0]=[".","tests"]
import numpy as np
from PIL import Image
from factory.image import HEX,lab,_rock,_ref
J=json.load(open("tests/f2_jobs.json",encoding="utf8")); V=pathlib.Path("../asset-smoke-test-20261211/verification/r2/cut"); N={k[6:]:pathlib.Path("jobs")/v for k,v in J.items() if k.startswith("shape_")}
def tint(d,rgb):
    im=Image.open(d/"image.png").convert("RGBA"); m=Image.open(d/"civ_mask.png"); a=np.array(im).astype(float); g=a[...,:3].max(-1,keepdims=True)/215; M=np.array(m)[...,None]/255; a[...,:3]=a[...,:3]*(1-M)+np.clip(g*np.array(rgb),0,255)*M; man=json.load(open(d/"manifest.json",encoding="utf8")); o=Image.fromarray(a.astype(np.uint8),"RGBA"); s=Image.open(d/"image_small.png").size; return o.resize(s,Image.LANCZOS),man["anchor_small"],man["civ_mask_share"]
K=96/HEX["width"]; T={p.stem[:-1]:p for p in V.glob("*2.png")}
def old(k): im=Image.open(V/f"{k}2.png").resize((round(1024*K),)*2,Image.LANCZOS); return im,(HEX["cx"]*K,HEX["cy"]*K)
def new(k): d=N[k]; return Image.open(d/"image_small.png").convert("RGBA"),json.load(open(d/"manifest.json",encoding="utf8"))["anchor_small"]
B=[[old("plain"),old("forest"),new("wheat"),old("hill"),old("mountain"),old("plain")],[old("plain"),new("ironmine"),old("plain"),old("plain"),old("ruins"),old("sea")],[new("wheat"),old("plain"),old("resource"),old("plain"),new("ironmine"),old("forest")]]
P={(1,0):("harbor",(30,70,190)),(0,0):("market",(30,70,190)),(1,2):("market",(215,160,40)),(1,3):("archer",None),(2,1):("cavalry",None),(2,3):("harbor",(215,160,40)),(0,5):("archer",None)}
cv=Image.new("RGBA",(700,330),(38,52,74,255)); share={}
for r,row in enumerate(B):
    for c,(im,a) in enumerate(row):
        x,y=70+c*99+(r%2)*49,70+r*49; cv.alpha_composite(im.crop((0,0,im.width,min(im.height,330-round(y-a[1])))),(round(x-a[0]),max(0,round(y-a[1]))))
        if (r,c) in P:
            k,col=P[r,c]
            if col: q,b,share[k]=tint(N[k],col)
            else: q,b=new(k)
            cv.alpha_composite(q,(round(x-b[0]),round(y+9-b[1])))
cv=cv.convert("RGB"); cv.resize((1400,660),Image.LANCZOS).save("tests/f4_board.png"); print("civ share",share)
for k in("wheat","ironmine"):
    for i in(1,2): print(k,i,"dE",round(float(np.linalg.norm(lab(np.array(Image.open(N[k]/f"raw_{i}.png").convert("RGB")).astype(float))[_rock].mean(0)-_ref)),2))
