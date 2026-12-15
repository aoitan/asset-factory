"""G1: コマンド・HTTP・MCPで同じ依頼をして、画像と断り方が同じか。 python tests/g1.py <URL> <トークンのファイル>"""
import sys, json, pathlib, subprocess, asyncio, time, io, base64, urllib.request as ur, urllib.error as ue; sys.path.insert(0, ".")
import httpx2, numpy as np
from PIL import Image
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
URL, TOK = sys.argv[1].rstrip("/"), open(sys.argv[2]).read().strip(); H = {"Authorization": "Bearer " + TOK}; T = pathlib.Path("work/g1"); T.mkdir(parents=True, exist_ok=True); FS = ("image.png", "image_small.png", "civ_mask.png")
OLD = json.load(open("tests/f2_jobs.json", encoding="utf8")); REQ = {}
for k in ("shape_wheat", "shape_market", "shape_archer", "words_warning"):
    r = json.load(open(f"jobs/{OLD[k]}/request.json", encoding="utf8")); REQ[k] = {a: b for a, b in r.items() if b is not None} | dict(candidates=1, max_rounds=1, civ_color=True)
REQ["shape_wheat"]["civ_color"] = REQ["words_warning"]["civ_color"] = False; REQ["shape_market"]["civ_color"] = json.load(open(f"jobs/{OLD['shape_market']}/request.json", encoding="utf8"))["civ_color"]; REQ["shape_archer"]["civ_color"] = json.load(open(f"jobs/{OLD['shape_archer']}/request.json", encoding="utf8"))["civ_color"]
BAD = {"nokind": dict(name="x", description="a small red house"), "walk": dict(kind="unit", name="x", description="walk cycle of a knight"), "shape": dict(kind="unit", name="x", description="a knight standing", shape=dict(parts=[dict(shape="blob")]))}
px = lambda b: np.array(Image.open(io.BytesIO(b)))


def cli(*a, inp=None): p = subprocess.run([sys.executable, "-X", "utf8", "assetfactory.py", *a], input=inp, capture_output=True, text=True, encoding="utf8"); return json.loads(p.stdout)


def http(m, path, o=None):
    q = ur.Request(URL + path, method=m, data=None if o is None else json.dumps(o).encode(), headers=H)
    try: return json.load(ur.urlopen(q, timeout=90))
    except ue.HTTPError as e: return json.load(e)


def get(files): return {n: ur.urlopen(u, timeout=60).read() for n, u in files.items() if n in FS}


async def main():
    async with httpx2.AsyncClient(headers=H, timeout=90) as hc, Client(streamable_http_client(URL + "/mcp", http_client=hc)) as m:
        async def call(n, **a): r = await m.call_tool(n, a); return json.loads(r.content[0].text), r.content[1:]
        print("tools", [t.name for t in (await m.list_tools()).tools]); ok = True
        for k, r in BAD.items(): a = [cli("submit", "-", inp=json.dumps(r)), http("POST", "/v1/jobs", r), (await call("asset_submit", request=r))[0]]; same = a[0] == a[1] == a[2]; ok &= same; print("refusal", k, "same" if same else a)
        p1 = http("POST", "/v1/preview", REQ["shape_market"]); p2, im = await call("asset_preview", request=REQ["shape_market"]); same = p1["png_base64"] == im[0].data; ok &= same; print("preview same", same, p2["notes"])
        ids = {}
        for k, r in REQ.items(): ids[k] = [cli("submit", "-", inp=json.dumps(r))["id"], http("POST", "/v1/jobs", r)["id"], (await call("asset_submit", request=r))[0]["id"]]
        al = [i for v in ids.values() for i in v]; t = time.time()
        while True:
            s, _ = await call("asset_wait", ids=al)
            if s["all_done"] or time.time() - t > 3000: break
        print("done in", round(time.time() - t), [x["state"] for x in s["jobs"]], flush=True)
        for k, (a, b, c) in ids.items():
            d = T / k; cli("fetch", a, "--out", str(d), "--allow-rejected"); A = {n: (d / n).read_bytes() for n in FS if (d / n).exists()}; B = get(http("POST", f"/v1/jobs/{b}/fetch", dict(allow_rejected=True))["files"]); o, im = await call("asset_fetch", id=c, allow_rejected=True); C = get(o["files"])
            same = A.keys() == B.keys() == C.keys() and all((px(A[n]) == px(B[n])).all() and (px(A[n]) == px(C[n])).all() for n in A); old = bool((np.array(Image.open(f"jobs/{OLD[k]}/raw_1.png")) == np.array(Image.open(f"jobs/{a}/raw_1.png"))).all()); ok &= same and old
            print(k, sorted(A), "3 ways same:", same, "| same as yesterday:", old, "| sheet bytes", len(base64.b64decode(im[0].data)))
        print("G1", "PASS" if ok else "FAIL")


asyncio.run(main())
