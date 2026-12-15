"""G3: 断るべきものを断るか。 python tests/g3.py <公開URL> <トークンのファイル>"""
import sys, json, time, base64, http.client, urllib.parse, socket, subprocess, re; sys.path.insert(0, ".")
from factory import service as sv, core
import shutil, atexit, pathlib
U = urllib.parse.urlsplit(sys.argv[1].rstrip("/")); TOK = open(sys.argv[2]).read().strip(); A = {"Authorization": "Bearer " + TOK}; bad = 0
J = "g3-" + time.strftime("%H%M%S"); shutil.copytree(core.JOBS / json.load(open("tests/f2_jobs.json", encoding="utf8"))["shape_market"], core.JOBS / J); st = core.read(core.JOBS / J / "status.json"); st.update(id=J, client=sv.who(A["Authorization"])); core.write(core.JOBS / J / "status.json", st)
atexit.register(shutil.rmtree, core.JOBS / J, True)   # 試験用の複製は最後に消す


def go(m, path, body=None, h=A, host=None, raw=False):
    c = (http.client.HTTPSConnection if U.scheme == "https" else http.client.HTTPConnection)(U.netloc, timeout=60); h = dict(h)
    if host: h["Host"] = host
    c.request(m, U.path + path, body if raw or body is None else json.dumps(body), h, encode_chunked=raw == "chunk"); r = c.getresponse(); return r.status, r.read().decode("utf8", "replace")


def want(name, codes, r):
    global bad
    leak = re.search(r"[A-Za-z]:[\\/](?!/)|" + re.escape(pathlib.Path.home().name) + "|Traceback", r[1]); ok = r[0] in codes and not leak; bad += not ok; print("ok " if ok else "NG ", name, r[0], r[1][:110].replace("\n", " ") if not ok else "")


M = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}; CALL = lambda n, a: dict(jsonrpc="2.0", id=1, method="tools/call", params=dict(name=n, arguments=a))
for p, m in (("/v1/kinds", "GET"), ("/v1/guide", "GET"), ("/v1/preview", "POST"), ("/v1/jobs", "POST"), ("/v1/jobs?ids=" + J, "GET"), (f"/v1/jobs/{J}/fetch", "POST"), (f"/v1/jobs/{J}/revise", "POST"), ("/mcp", "POST"), ("/nothing", "GET")):
    want("no token " + p[:14], (401,), go(m, p, {}, {}))
want("forged client header", (401,), go("GET", "/v1/kinds", h={"x-af-client": "test"})); want("wrong token", (401,), go("GET", "/v1/kinds", h={"Authorization": "Bearer af_wrong"})); want("empty token", (401,), go("GET", "/v1/kinds", h={"Authorization": "Bearer "}))
t = sv.add_token("test-gone"); want("new token works", (200,), go("GET", "/v1/kinds", h={"Authorization": "Bearer " + t})); c = sv.conf(); del c["tokens"]["test-gone"]; sv.save(c); want("revoked token", (401,), go("GET", "/v1/kinds", h={"Authorization": "Bearer " + t}))
s, b = go("POST", f"/v1/jobs/{J}/fetch", {"allow_rejected": True}); f = json.loads(b)["files"]; p = urllib.parse.urlsplit(f["image.png"]).path.removeprefix("/assets"); want("fetch", (200,), (s, "")); want("good url, no token", (200,), (go("GET", p, h={})[0], "")); tk, nm = p.split("/")[3:]; pay, mac = tk.split(".")
want("url: other name", (403,), go("GET", f"/v1/files/{tk}/manifest.json", h={})); want("url: changed mac", (403,), go("GET", f"/v1/files/{pay}.{'0' * 64}/{nm}", h={}))
e64 = lambda o: base64.urlsafe_b64encode(json.dumps(o).encode()).decode().rstrip("=")
want("url: changed path", (403,), go("GET", f"/v1/files/{e64(['../private/server.json', int(time.time()) + 999])}.{mac}/{nm}", h={}))
cf = sv.conf(); old = e64([f"{J}/image.png", int(time.time()) - 1]); want("url: expired", (403,), go("GET", f"/v1/files/{old}.{sv._mac(cf, old, 'image.png')}/image.png", h={}))
ins = e64(["../private/server.json", int(time.time()) + 999]); want("url: signed but outside", (403,), go("GET", f"/v1/files/{ins}.{sv._mac(cf, ins, 'x.json')}/x.json", h={})); want("url: junk", (403, 404), go("GET", "/v1/files/%00%ff.%e3%81%82/x", h={}))
for i in ("..%2f..%2fprivate", "..", "%2e%2e%5cprivate", "C:", "nope", "%00"): want("id " + i, (400, 404, 405), go("POST", f"/v1/jobs/{i}/fetch", {}))
want("ids ../", (404,), go("GET", "/v1/jobs?ids=../private")); want("mcp id ../", (200,), go("POST", "/mcp", CALL("asset_fetch", dict(id="../private")), {**A, **M}))
t2 = sv.add_token("test-other"); B2 = {"Authorization": "Bearer " + t2}
want("other token: fetch", (404,), go("POST", f"/v1/jobs/{J}/fetch", {}, B2)); want("other token: wait", (404,), go("GET", "/v1/jobs?ids=" + J, h=B2)); want("other token: revise", (404,), go("POST", f"/v1/jobs/{J}/revise", {"seed": 2}, B2))
s0, b0 = go("POST", "/mcp", CALL("asset_fetch", dict(id=J)), {**B2, **M}); want("other token: mcp fetch", (200,), (s0, "" if "not_found" in b0 else "LEAK " + b0[:80]))
c = sv.conf(); del c["tokens"]["test-other"]; sv.save(c)
want("big body", (413,), go("POST", "/v1/jobs", b"x" * 300000, raw=True)); want("big chunked", (413,), go("POST", "/v1/jobs", iter([b"x" * 1000] * 300), raw="chunk")); want("big mcp", (413,), go("POST", "/mcp", b"x" * 300000, {**A, **M}, raw=True))
want("61 parts", (400,), go("POST", "/v1/jobs", dict(kind="unit", name="x", description="a knight standing", shape=dict(parts=[dict(shape="box", at=[0, 0, 0], size=[1, 1, 1])] * 61)))); want("deep json", (400,), go("POST", "/v1/jobs", b"[" * 100000, raw=True)); want("not json", (400,), go("POST", "/v1/jobs", b"\xff\x00", raw=True)); want("odd fetch", (400,), go("POST", f"/v1/jobs/{J}/fetch", dict(candidate="../x"))); want("unknown fetch field", (400,), go("POST", f"/v1/jobs/{J}/fetch", dict(client="x")))
if U.scheme == "http": want("mcp other host", (421,), go("POST", "/mcp", CALL("asset_kinds", {}), {**A, **M}, host="evil.example"))
want("mcp other origin", (403,), go("POST", "/mcp", CALL("asset_kinds", {}), {**A, **M, "Origin": "https://evil.example"}))
import psutil
for nic, a in psutil.net_if_addrs().items():
    for x in a:
        if x.family == socket.AF_INET and not x.address.startswith("127."):
            for port in (sv.PORT, 8201):
                q = socket.socket(); q.settimeout(2); r = q.connect_ex((x.address, port)); q.close(); bad += r == 0; print("ok " if r else "NG ", f"direct connection to {nic}:{port}", "refused" if r else "OPEN")
L = open("work/access.log", encoding="utf8").read(); ok = TOK not in L and t not in L and TOK not in open("private/server.json").read(); bad += not ok; print("ok " if ok else "NG ", "no token in log or store"); print("G3", "PASS" if not bad else f"FAIL {bad}")
