#!/usr/bin/env python
"""受付: HTTP API と MCP。127.0.0.1 だけで待つ。 使い方は ADMIN.ja.md"""
import argparse, asyncio, base64, contextlib, functools, io, json, pathlib, subprocess, sys, urllib.parse
ROOT = pathlib.Path(__file__).resolve().parent; sys.path.insert(0, str(ROOT))
if sys.stderr is None:     # pythonw(画面なし)で動くとき。ほかの部品が記録を始める前に、出し先を決める
    (ROOT / "work").mkdir(exist_ok=True); sys.stdout = sys.stderr = open(ROOT / "work/server.log", "a", encoding="utf8", buffering=1)
from PIL import Image as Pic
from starlette.applications import Starlette
from starlette.responses import FileResponse, JSONResponse, PlainTextResponse
from starlette.routing import Mount, Route
from mcp.server import MCPServer
from mcp.server.mcpserver import Context, Image
from mcp.server.transport_security import TransportSecuritySettings
from mcp_types import ToolAnnotations
from factory import core, service as sv

CODE = {"not_found": 404, "not_ready": 409, "job_failed": 409, "no_cutout": 409, "too_many_jobs": 429, "rate_limited": 429}
heavy = asyncio.Semaphore(2)     # 下見などの重い計算は同時に2つまで


async def run(client, op, what, f, *a, **k):
    """別スレッドで動かし、結果を記録する"""
    try:
        sv.quota(client, "call")
        if op == "preview": sv.quota(client, "preview")
        async with heavy: r = await asyncio.to_thread(f, *a, **k)
    except core.Refused as e: sv.log(client, op, what, e.code); raise
    except Exception as e: sv.log(client, op, what, f"internal:{type(e).__name__}"); print(f"{op}: {type(e).__name__}: {e}", file=sys.stderr, flush=True); raise core.Refused("internal", ["the factory failed on this request. Try again once, then tell the factory owner."])
    sv.log(client, op, what or (r.get("id", "") if isinstance(r, dict) else "")); return r


def refused(e): return sv.scrub(dict(refused=e.code, problems=e.problems))


# ---- HTTP ----
def api(f):
    @functools.wraps(f)
    async def g(q):
        try:
            o = await f(q, q.headers["x-af-client"]); return o if not isinstance(o, dict) else JSONResponse(o)
        except core.Refused as e: return JSONResponse(refused(e), CODE.get(e.code, 500 if e.code == "internal" else 400))
    return g


async def body(q, empty=False):
    b = await q.body()
    if empty and not b.strip(): return {}
    try: o = json.loads(b)
    except (ValueError, RecursionError) as e: raise core.Refused("bad_input", [f"the body is not JSON: {type(e).__name__}"])
    if not isinstance(o, dict): raise core.Refused("bad_input", ["the body must be a JSON object"])
    return o


def allowed(o, *names):
    if set(o) - set(names): raise core.Refused("invalid_request", [f"unknown fields: {sorted(set(o) - set(names))}. Allowed: {list(names)}."])
    return o


def shown(r):
    img, o = core.preview(r); b = io.BytesIO(); img.save(b, "PNG"); return b.getvalue(), o


@api
async def h_kinds(q, c): return await run(c, "kinds", "", sv.kinds)
@api
async def h_guide(q, c): return PlainTextResponse(sv.guide(), media_type="text/markdown")
@api
async def h_preview(q, c): png, o = await run(c, "preview", "-", shown, await body(q)); return dict(o, png_base64=base64.b64encode(png).decode())
@api
async def h_submit(q, c): return await run(c, "submit", "", sv.submit, c, await body(q))
@api
async def h_revise(q, c): return await run(c, "revise", "", sv.revise, c, q.path_params["id"], await body(q))
@api
async def h_wait(q, c):
    try: sec = float(q.query_params.get("wait", 0))
    except ValueError: raise core.Refused("invalid_request", ["'wait' must be a number of seconds, 45 at most."])
    sv.quota(c, "call"); return await sv.wait(c, [i for i in q.query_params.get("ids", "").split(",") if i], sec if sec == sec else 0)
@api
async def h_fetch(q, c):
    i = q.path_params["id"]; o = allowed(await body(q, True), "candidate", "allow_rejected", "civ_rgb", "tile_rgb", "ship"); return (await run(c, "fetch", i if i.isascii() and len(i) < 30 and "\t" not in i and "\n" not in i else "?", sv.fetch, c, i, **o))[0]
def _commit():
    try: return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=10).stdout.strip() or None
    except OSError: return None
COMMIT = _commit()


async def h_health(q): return JSONResponse(dict(ok=True, commit=COMMIT))
async def h_file(q):
    p = await asyncio.to_thread(sv.opened, q.path_params["token"], q.path_params["name"])
    return FileResponse(p, headers={"Cache-Control": "no-store"}) if p else JSONResponse(dict(refused="bad_or_expired_url", problems=["this download URL is wrong or older than 30 minutes. Call fetch again."]), 403)


# ---- MCP ----
mcp = MCPServer("asset-factory", instructions="These tools never read, write or run anything on your computer; they only talk to the asset factory, and each token sees only its own jobs. Makes still game pictures (terrain tiles, buildings, units, icons) in one fixed art style and returns transparent PNGs, instrumental game music (loops and jingles) as music.ogg and music.wav, and short sound effects (kind 'sfx') as sfx.ogg and sfx.wav. Call asset_kinds first: it returns the guide for requests. Then asset_preview (free, pictures only), asset_submit, asset_wait until done, asset_fetch, and look at the sheet yourself before using a picture, music, or sound effect.")


READ = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)
ORDER = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True, open_world_hint=False)


def tool(f, notes=READ):
    @functools.wraps(f)
    async def g(*a, ctx: Context, **k):
        try: o = await f(*a, ctx.headers["x-af-client"], **k)
        except core.Refused as e: return json.dumps(refused(e), ensure_ascii=False)
        t = lambda x: json.dumps(x, ensure_ascii=False); return [t(o[0]), *[Image(data=b, format="png") for b in o[1:]]] if isinstance(o, tuple) else t(o)
    import inspect
    ps = [p for n, p in inspect.signature(f).parameters.items() if n != "c"]; g.__signature__ = inspect.Signature(ps + [inspect.Parameter("ctx", inspect.Parameter.KEYWORD_ONLY, annotation=Context)]); g.__annotations__ = {p.name: p.annotation for p in ps} | {"ctx": Context}; del g.__wrapped__
    return mcp.tool(structured_output=False, annotations=notes)(g)


def small(p, w=1000):
    im = Pic.open(p).convert("RGB"); im.thumbnail((w, w)); b = io.BytesIO(); im.save(b, "PNG"); return b.getvalue()


@tool
async def asset_kinds(c):
    """What can be made, and the full guide: request format, 3D shape format, returned files, recoloring. Read it before the first request."""
    o = await run(c, "kinds", "", sv.kinds); return dict(o, guide=sv.guide())


@tool
async def asset_preview(c, request: dict):
    """Draw only the 3D shape of a request, in 1-2 seconds, without using the GPU. Returns a picture and `notes` on what to fix. `request` is the same object as for asset_submit and needs `shape`."""
    png, o = await run(c, "preview", "-", shown, request); return o, png


@functools.partial(tool, notes=ORDER)
async def asset_submit(c, request: dict):
    """Order one picture, one piece of music, or one sound effect. Returns the job id at once; then call asset_wait. Submit all the assets you need, then wait for them together. Sending the same request again returns the same job."""
    return await run(c, "submit", "", sv.submit, c, request)


@functools.partial(tool, notes=ORDER)
async def asset_revise(c, id: str, patch: dict):
    """New job from an old one. `patch` holds only what changes (JSON Merge Patch, null deletes), e.g. {"seed": 2} or {"edit": "remove the second boat"}. Returns a new job id."""
    return await run(c, "revise", "", sv.revise, c, id, patch)


@tool
async def asset_wait(c, ids: list[str], seconds: int = 45):
    """State of one or more jobs. Returns when one more of them finishes or after `seconds` (45 at most). Call it again until all_done is true. A job works 1-3 minutes, after the jobs `ahead` of it."""
    sv.quota(c, "call"); return await sv.wait(c, ids, seconds)


@tool
async def asset_fetch(c, id: str, candidate: int | None = None, allow_rejected: bool = False, civ_rgb: list[int] | None = None, tile_rgb: list[int] | None = None, ship: dict | None = None):
    """Finished pictures, music, or sound effects. Shows the sheet with all candidates and gives download URLs for the files (save them with curl; the URLs need no token and work for 30 minutes). For music the files are music.ogg (loop tags inside) and music.wav, and the answer's `audio` gives the loop points; for sfx the files are sfx.ogg and sfx.wav; the options below are for pictures only. `candidate`: take another one than the best. `civ_rgb` [r,g,b]: also a copy recolored for one side. `tile_rgb`: also a sample at real size on a tile of that color. `ship` {"long_side": px, "max_kb": 80}: also image_ship.png, the file to put into the game: empty margin cut, long side scaled, under max_kb; the answer's `ship` says its anchor and how it was made smaller."""
    o, f = await run(c, "fetch", id if id.isascii() and len(id) < 30 and id.isprintable() else "?", sv.fetch, c, id, candidate, allow_rejected, civ_rgb, tile_rgb, ship)
    return (o, *[small(f[n]) for n in ("sheet.png", "on_tile.png") if n in f])


# ---- 入口 ----
class Gate:
    """全部の入口で、トークンと大きさを確かめる"""
    def __init__(self, app): self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http": return await self.app(scope, receive, send)
        h = [(k, v) for k, v in scope["headers"] if k != b"x-af-client"]; d = dict(h); path = scope["path"]
        if path != "/v1/health" and not path.startswith("/v1/files/"):
            c = await asyncio.to_thread(sv.who, d.get(b"authorization", b"").decode("latin1"))
            if not c: await asyncio.to_thread(sv.log, "?", path.split("/")[1][:8] if path.isascii() and path.isprintable() else "?", "", "unauthorized"); return await JSONResponse(dict(refused="unauthorized", problems=["a valid token is needed: 'Authorization: Bearer <token>'"]), 401)(scope, receive, send)
            h.append((b"x-af-client", c.encode()))
        try: big = int(d.get(b"content-length", b"0")) > sv.MAX_BODY
        except ValueError: big = True
        got = []; more = not big
        while more:        # 先に全部受け取り、長さの偽りや分割送信も止める
            m = await receive()
            if m["type"] == "http.disconnect": return
            got.append(m.get("body", b"")); more = m.get("more_body", False)
            if sum(map(len, got)) > sv.MAX_BODY: big = True; break
        if big: return await JSONResponse(dict(refused="too_large", problems=["a request may have 256 KB at most"]), 413)(scope, receive, send)
        sent = False

        async def again():
            nonlocal sent
            if sent: return await receive()
            sent = True; return dict(type="http.request", body=b"".join(got), more_body=False)
        await self.app({**scope, "headers": h}, again, send)


async def watch():
    while True:
        try:
            if await asyncio.to_thread(core.watch): sv.log("-", "restart_worker")
        except Exception as e: print("watch:", type(e).__name__, e, file=sys.stderr, flush=True)
        await asyncio.sleep(5)


def build():
    pub = urllib.parse.urlsplit(sv.conf()["public_url"]).netloc; hosts = [pub, f"127.0.0.1:{sv.PORT}", f"localhost:{sv.PORT}"]
    m = mcp.streamable_http_app(stateless_http=True, json_response=True, max_request_body_size=sv.MAX_BODY, transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=True, allowed_hosts=hosts, allowed_origins=[]))

    @contextlib.asynccontextmanager
    async def life(app):
        core.JOBS.mkdir(exist_ok=True); t = asyncio.create_task(watch())
        async with mcp.session_manager.run(): yield
        t.cancel()
    R = lambda p, f, m="GET": Route(p, f, methods=[m])
    return Gate(Starlette(lifespan=life, routes=[R("/v1/health", h_health), R("/v1/kinds", h_kinds), R("/v1/guide", h_guide), R("/v1/preview", h_preview, "POST"), R("/v1/jobs", h_submit, "POST"), R("/v1/jobs", h_wait), R("/v1/jobs/{id}/revise", h_revise, "POST"), R("/v1/jobs/{id}/fetch", h_fetch, "POST"), R("/v1/files/{token}/{name}", h_file), Mount("/", m)]))


def main():
    p = argparse.ArgumentParser(); c = p.add_subparsers(dest="cmd", required=True); c.add_parser("run"); c.add_parser("tokens"); a = c.add_parser("token-limits", help="トークンごとの上限。値を省くと今の値を表示"); a.add_argument("name"); a.add_argument("--open", type=int, help="同時に持てる未完了の依頼"); a.add_argument("--jobs-per-hour", type=int, help="1時間の依頼とやり直しの回数"); a.add_argument("--reset", action="store_true", help="既定に戻す"); a = c.add_parser("token-add"); a.add_argument("name"); a.add_argument("--to-file", help="画面に出さず、ファイルに書く"); a = c.add_parser("token-remove"); a.add_argument("name"); a = c.add_parser("public-url"); a.add_argument("url", nargs="?", help="省略すると今の値を表示")
    x = p.parse_args(); k = sv.conf()
    if x.cmd == "run":
        import uvicorn
        uvicorn.run(build(), host=sv.HOST, port=sv.PORT, access_log=False, log_level="warning", server_header=False)
    elif x.cmd == "tokens": print("\n".join(f"{n}\t" + " ".join(f"{a}={b}" for a, b in sv.limits(n).items()) for n in k["tokens"]) or "(なし)")
    elif x.cmd == "token-limits":
        if x.name not in k["tokens"]: sys.exit("そのトークンはありません")
        L = k.setdefault("limits", {})
        if x.reset: L.pop(x.name, None)
        for key, v in (("open", x.open), ("jobs_per_hour", x.jobs_per_hour)):
            if v is None: continue
            lo, hi = sv.LIMIT_KEYS[key]
            if not lo <= v <= hi: sys.exit(f"{key} は {lo}〜{hi}")
            L.setdefault(x.name, {})[key] = v
        if not L: k.pop("limits")
        sv.save(k); print(x.name, " ".join(f"{a}={b}" for a, b in sv.limits(x.name).items()))
    elif x.cmd == "token-add":
        if not (x.name.isascii() and x.name.replace("-", "").replace("_", "").isalnum()): sys.exit("名前は英数字と - _ だけ")
        if x.name in k["tokens"]: sys.exit("同じ名前があります。先に token-remove してください")
        t = sv.add_token(x.name)
        if x.to_file: pathlib.Path(x.to_file).write_text(t); print("書きました")
        else: print(t)
    elif x.cmd == "token-remove": print("消しました" if k["tokens"].pop(x.name, None) else "ありません"); k.get("limits", {}).pop(x.name, None); sv.save(k)
    else:
        if x.url: k["public_url"] = x.url.rstrip("/"); sv.save(k)
        print(k["public_url"])


if __name__ == "__main__": main()
