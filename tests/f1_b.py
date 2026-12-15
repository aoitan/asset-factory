import sys,json; sys.path[:0]=[".","tests"]
from reqs import R; from factory import core; from PIL import Image
P=lambda s,n,at,size,**k:dict(shape=s,name=n,at=at,size=size,**k); L=lambda n,a,b,t,**k:{"shape":"rod","name":n,"from":a,"to":b,"thick":t,**k}
B={}
B["harbor"]=[P("box","pier",[-.45,.28,0],[.6,.1,1.7]),*[L(f"post{i}",[x,0,z],[x,.5,z],.12) for i,(x,z) in enumerate([(-.75,-.8),(-.15,-.8),(-.75,0),(-.15,0),(-.15,.75)])],P("ball","boat",[.5,-.15,-.1],[.55,.5,1.25],turn=-15),L("flagpole",[-.45,.38,.7],[-.45,1.35,.7],.08),P("box","flag",[-.18,1.0,.7],[.5,.32,.05],civ=True)]
B["market"]=[q for i,(x,z) in enumerate([(-1,.1),(0,-.35),(1,.1)]) for q in(P("box",f"counter{i+1}",[x,0,z],[.62,.3,.42]),L(f"poleL{i+1}",[x-.33,0,z-.2],[x-.33,.75,z-.2],.07),L(f"poleR{i+1}",[x+.33,0,z-.2],[x+.33,.75,z-.2],.07),P("roof",f"canopy{i+1}",[x,.7,z],[.8,.28,.66],civ=True))]
B["wheat"]=[P("box",f"row{i+1}",[0,0,z],[w,.26,.2]) for i,(z,w) in enumerate([(-.72,1.5),(-.36,1.8),(0,1.8),(.36,1.8),(.72,1.5)])]
B["ironmine"]=[P("dome","hill",[0,0,.25],[1.7,.85,1.2]),P("dome","hill2",[-.55,0,.0],[.8,.5,.8]),P("box","entrance",[.1,0,-.4],[.5,.46,.3]),P("box","beam",[.1,.46,-.42],[.64,.1,.34]),P("dome","ore",[.65,0,-.6],[.42,.24,.36])]
B["archer"]=[L("leg1",[-.15,0,0],[-.06,.75,0],.2),L("leg2",[.22,0,0],[.06,.75,0],.2),P("cylinder","torso",[0,.7,0],[.42,.65,.32]),P("ball","head",[0,1.35,0],[.36,.4,.36]),L("bowarm",[.1,1.2,-.1],[.75,1.22,-.1],.13),L("drawarm",[-.1,1.2,-.1],[-.5,1.2,-.15],.13),L("bow1",[.5,.5,-.12],[.8,.85,-.12],.08),L("bow2",[.8,.85,-.12],[.8,1.55,-.12],.08),L("bow3",[.8,1.55,-.12],[.5,1.9,-.12],.08),L("quiver",[-.12,.85,.25],[-.35,1.5,.25],.2)]
B["cavalry"]=[P("ball","body",[0,.6,0],[1.3,.55,.45]),*[L(f"leg{i+1}",[x,0,z],[x*.85,.8,z],.14) for i,(x,z) in enumerate([(-.45,-.12),(-.3,.15),(.42,-.12),(.6,.15)])],L("neck",[.5,.95,0],[.8,1.4,0],.26),P("ball","horsehead",[.95,1.25,0],[.5,.26,.24],tilt=-20),L("tail",[-.62,.95,0],[-.85,.45,0],.13),P("cylinder","rider",[-.05,1.05,0],[.36,.6,.32]),P("ball","helmet",[-.05,1.62,0],[.32,.36,.32]),L("riderleg",[0,1.1,-.22],[.1,.6,-.28],.15),L("lance",[-.6,1.2,-.28],[1.6,1.65,-.28],.08)]
import math
def arc(n,a0,a1,r=.85,c=.95):
    q=[(r*math.cos(math.radians(a0+(a1-a0)*i/4)),c+r*math.sin(math.radians(a0+(a1-a0)*i/4))) for i in range(5)]; o=[L(f"{n}{i}",[*q[i],0],[*q[i+1],0],.17) for i in range(4)]
    d=math.degrees(math.atan2(q[4][1]-q[3][1],q[4][0]-q[3][0])); return o+[P("cone",n+"tip",[*q[4],0],[.5,.42,.2],tilt=d-90)]
B["trade"]=[P("ball","coin",[0,.6,0],[.75,.7,.16]),*arc("up",170,40),*arc("down",350,220)]
B["warning"]=[P("roof","triangle",[0,0,0],[.2,1.7,1.9],turn=90),P("box","bar",[0,.55,-.16],[.2,.6,.12]),P("ball","dot",[0,.2,-.16],[.24,.24,.14])]
w=Image.new("RGB",(4*384,2*384))
for i,k in enumerate(R):
    img,d=core.preview(dict(R[k],shape=dict(parts=B[k]))); json.dump(dict(parts=B[k]),open(f"tests/f1/b_{k}.json","w"),indent=1); w.paste(img,(i%4*384,i//4*384)); print(k,d["notes"])
w.save("tests/f1/b_sheet.png")
