"""HTTPとMCPの共通部分: 呼び出し元の確認、ダウンロードURL、記録。絵の処理はcoreに任せる。"""
import asyncio, base64, collections, hashlib, hmac, json, os, re, secrets, threading, time
from . import core
from .config import ROOT

SEC, LOG = ROOT / "private/server.json", ROOT / "work/access.log"
HOST = "127.0.0.1"; from .config import PORT
MAX_BODY, MAX_OPEN, MAX_WAIT, URL_LIFE = 256 * 1024, 8, 45, 1800
RATE = dict(job=(30, 3600), preview=(120, 3600), fetch=(240, 3600), call=(1200, 3600))   # トークンごと: (回数, 秒)
_used = collections.defaultdict(collections.deque)
ONCE = not os.environ.get("AF_REPEAT")     # 検証のときだけ、同じ依頼でも作り直す
_l = threading.Lock()


def conf():
    if not SEC.exists(): SEC.parent.mkdir(exist_ok=True); save(dict(url_key=secrets.token_hex(32), public_url=f"http://{HOST}:{PORT}", tokens={}))
    return json.loads(SEC.read_text(encoding="utf8"))


def save(c): core.write(SEC, c)


def add_token(name):
    """発行。生のトークンはここでしか見えない"""
    c = conf(); t = "af_" + secrets.token_urlsafe(32); c["tokens"][name] = hashlib.sha256(t.encode()).hexdigest(); save(c); return t


def who(header):
    """Authorizationヘッダー -> PC名。分からなければNone"""
    if not header.startswith("Bearer "): return None
    h = hashlib.sha256(header[7:].strip().encode()).hexdigest(); r = None
    for n, v in conf()["tokens"].items():
        if hmac.compare_digest(v, h): r = n
    return r


def log(client, op, what="", result="ok"):
    with _l:
        LOG.parent.mkdir(exist_ok=True)
        with open(LOG, "a", encoding="utf8") as f: f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}\t{client}\t{op}\t{what}\t{result}\n")


def scrub(v):
    """このPCの場所を外に出さない"""
    if isinstance(v, dict): return {k: scrub(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)): return [scrub(x) for x in v]
    return re.sub(r"\b[A-Za-z]:[\\/][^'\"\n]*", "<path>", v) if isinstance(v, str) else v


def brief(s): return scrub({k: s[k] for k in ("id", "state", "parent", "ahead", "same_request", "best", "rounds", "seconds", "shape_notes", "problems", "hints", "candidates", "error", "detail", "hint", "incidents") if s.get(k) not in (None, [])})


# ---- ダウンロードURL ----
def sign(path, name):
    b = base64.urlsafe_b64encode(json.dumps([str(path.relative_to(core.JOBS).as_posix()), int(time.time()) + URL_LIFE]).encode()).decode().rstrip("=")
    c = conf(); return f"{os.environ.get('AF_PUBLIC_URL') or c['public_url']}/v1/files/{b}.{_mac(c, b, name)}/{name}"


def _mac(c, b, name): return hmac.new(bytes.fromhex(c["url_key"]), f"{b}/{name}".encode(), hashlib.sha256).hexdigest()


def opened(tok, name):
    """URLの中身 -> 場所。署名が違う・期限切れならNone"""
    b, _, m = tok.partition(".")
    if not b.isascii() or not m.isascii() or not hmac.compare_digest(_mac(conf(), b, name), m): return None
    rel, end = json.loads(base64.urlsafe_b64decode(b + "=" * (-len(b) % 4))); p = (core.JOBS / rel).resolve()
    return p if time.time() < end and p.is_relative_to(core.JOBS.resolve()) and p.suffix in (".png", ".json", ".ogg", ".wav") and p.is_file() else None


# ---- 権限と上限 ----
def mine(client, i):
    """そのトークンで作った依頼だけを見せる。ほかの依頼は「ない」と答える"""
    s = core.status(i)
    if s.get("client") != client: raise core.Refused("not_found", [f"no job '{i}'"])
    return s


LIMIT_KEYS = dict(open=(1, 64), jobs_per_hour=(1, 600))   # トークンごとに変えられる上限と、その範囲


def limits(client):
    """そのトークンの上限。server.json の limits に書いたものだけ既定と違う"""
    o = dict(open=MAX_OPEN, jobs_per_hour=RATE["job"][0]); o.update({k: v for k, v in conf().get("limits", {}).get(client, {}).items() if k in o}); return o


def quota(client, what, n=None):
    n, per = n or RATE[what][0], RATE[what][1]; q = _used[(client, what)]; now = time.time()
    with _l:
        while q and q[0] < now - per: q.popleft()
        if len(q) >= n: raise core.Refused("rate_limited", [f"this token used '{what}' {len(q)} times in the last {per // 60} minutes (limit {n}). Wait {int(q[-n] + per - now) // 60 + 1} minutes."])   # q[-n] が消えると n 未満になる（上限を下げた後も正しい）
        q.append(now)


# ---- 操作 ----
def kinds(): return dict(kinds=core.KINDS, cannot=list(core.UNSUPPORTED), shapes=core.sh.SHAPES, style="medieval illuminated manuscript", music_keys=core.KEYS, unfinished_jobs=len(core.pending()))


def guide(): return (ROOT / "GUIDE.md").read_text(encoding="utf8")


def submit(client, r): L = limits(client); quota(client, "job", L["jobs_per_hour"]); return brief(core.submit(r, client=client, dedupe=ONCE, limit=L["open"]))


def revise(client, i, patch): mine(client, i); L = limits(client); quota(client, "job", L["jobs_per_hour"]); return brief(core.revise(i, patch, client=client, dedupe=ONCE, limit=L["open"]))


def states(client, ids):
    o = [brief(mine(client, i)) for i in ids]; p = [s["id"] for s in o if s["state"] not in core.DONE]
    return dict(jobs=o, unfinished=p, all_done=not p)


async def wait(client, ids, sec):
    """呼んだ時点で終わっていなかったものが1つ終わるか、時間が来たら返す"""
    if not isinstance(ids, list) or not 1 <= len(ids) <= 40 or not all(isinstance(i, str) for i in ids): raise core.Refused("invalid_request", ["'ids' must be a list of 1 to 40 job ids."])
    end = time.time() + max(0, min(MAX_WAIT, sec)); ids = list(dict.fromkeys(ids)); o = await asyncio.to_thread(states, client, ids); n = len(o["unfinished"])
    while len(o["unfinished"]) == n and n and time.time() < end: await asyncio.sleep(1); o = await asyncio.to_thread(states, client, ids)
    return o


def fetch(client, i, candidate=None, allow_rejected=False, civ_rgb=None, tile_rgb=None, ship=None):
    """(答え, 一覧画像などの場所)"""
    mine(client, i); quota(client, "fetch"); f = core.fetch(i, candidate, allow_rejected is True, civ_rgb, tile_rgb, ship); files = f.pop("files"); m = f.pop("manifest")     # 納品書の全文はファイルで渡す
    f.update({k: m[k] for k in ("anchor", "anchor_small", "width", "height", "civ_mask_share", "audio") if k in m})
    return scrub(f) | dict(files={n: sign(p, n) for n, p in files.items()}, save_with="one curl per file: curl -sSf -o NAME 'URL' ; check each exit code (no token needed; the URLs work for 30 minutes, then call fetch again)"), files
