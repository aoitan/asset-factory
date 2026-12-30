#!/usr/bin/env python
"""assetfactory: ask for a still game picture (transparent PNG), game music (OGG/WAV), or a short sound effect (OGG/WAV). All answers are JSON on stdout. See GUIDE.md."""
import argparse, json, pathlib, shutil, sys, time
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from factory import core


def load(a): return json.loads(sys.stdin.read() if a == "-" else pathlib.Path(a).read_text(encoding="utf-8-sig"))


def brief(s): return {k: s[k] for k in ("id", "state", "parent", "ahead", "best", "rounds", "seconds", "shape_notes", "problems", "hints", "candidates", "error", "detail", "hint", "incidents") if s.get(k) not in (None, [])}


def wait(i, t):
    e = time.time() + t
    while (s := core.status(i))["state"] not in core.DONE:
        if time.time() > e: return s
        time.sleep(1)
    return s


def main():
    p = argparse.ArgumentParser(prog="assetfactory"); c = p.add_subparsers(dest="cmd", required=True); c.add_parser("kinds"); c.add_parser("_worker")
    a = c.add_parser("preview"); a.add_argument("request"); a.add_argument("--out", default="preview.png")
    a = c.add_parser("submit"); a.add_argument("request"); a.add_argument("--wait", type=int, default=0)
    a = c.add_parser("revise"); a.add_argument("id"); a.add_argument("patch"); a.add_argument("--wait", type=int, default=0)
    a = c.add_parser("status"); a.add_argument("id")
    a = c.add_parser("wait"); a.add_argument("id", nargs="+"); a.add_argument("--timeout", type=int, default=540)
    a = c.add_parser("fetch"); a.add_argument("id"); a.add_argument("--out", required=True); a.add_argument("--allow-rejected", action="store_true"); a.add_argument("--candidate", type=int); a.add_argument("--civ-rgb"); a.add_argument("--tile-rgb"); a.add_argument("--ship-long", type=int, help="配布用PNGの長辺"); a.add_argument("--ship-kb", type=int, default=80)
    x = p.parse_args(); code = 0
    if x.cmd == "_worker": return core.worker()
    try:
        if x.cmd == "kinds": o = dict(kinds=core.KINDS, cannot=list(core.UNSUPPORTED), shapes=core.sh.SHAPES)
        elif x.cmd == "preview": img, o = core.preview(load(x.request)); img.save(x.out); o["picture"] = x.out
        elif x.cmd in ("submit", "revise"):
            o = core.submit(load(x.request)) if x.cmd == "submit" else core.revise(x.id, load(x.patch)); print("id:", o["id"], file=sys.stderr, flush=True); o = brief(wait(o["id"], x.wait) if x.wait else o)
        elif x.cmd == "status": o = brief(core.status(x.id))
        elif x.cmd == "wait": e = time.time() + x.timeout; o = [brief(wait(i, max(0, e - time.time()))) for i in x.id]; o = o if len(o) > 1 else o[0]
        else:
            f = core.fetch(x.id, x.candidate, x.allow_rejected, x.civ_rgb, x.tile_rgb, dict(long_side=x.ship_long, max_kb=x.ship_kb) if x.ship_long is not None else None); out = pathlib.Path(x.out); out.mkdir(parents=True, exist_ok=True)
            for n, p in f["files"].items(): shutil.copy(p, out / n)
            o = {k: f[k] for k in ("id", "state", "candidate", "candidate_ok", "note", "ship", "audio") if k in f} | dict(files=sorted(f["files"]), out=str(out))
        if any(y.get("state") in ("rejected", "error") for y in (o if isinstance(o, list) else [o])) and not (x.cmd == "fetch" and (x.allow_rejected or f["candidate_ok"])): code = 1
    except core.Refused as e: o, code = dict(refused=e.code, problems=e.problems), 2
    except (json.JSONDecodeError, OSError) as e: o, code = dict(refused="bad_input", problems=[f"{type(e).__name__}: {e}"]), 2
    print(json.dumps(o, ensure_ascii=False, indent=1)); sys.exit(code)


if __name__ == "__main__": main()
