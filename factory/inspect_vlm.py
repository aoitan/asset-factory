"""ローカルVLMによる検品。前回の検証で合格した聞き方だけを使う。"""
import base64, io, json, urllib.request as ur
from .config import OLLAMA, VLM


def ask(msg, img, props, keep="2m"):
    b = io.BytesIO(); img.convert("RGB").save(b, "PNG")
    d = {"model": VLM, "stream": False, "think": False, "format": {"type": "object", "properties": {k: {"type": t} for k, t in props.items()}, "required": list(props)}, "keep_alive": keep, "options": {"temperature": 0, "seed": 1, "num_ctx": 4096, "num_predict": 300},
         "messages": [{"role": "user", "content": msg, "images": [base64.b64encode(b.getvalue()).decode()]}]}
    with ur.urlopen(ur.Request(OLLAMA + "/api/chat", data=json.dumps(d).encode(), headers={"Content-Type": "application/json"}), timeout=300) as r: return json.loads(json.load(r)["message"]["content"])


def unload():
    try: ur.urlopen(ur.Request(OLLAMA + "/api/generate", data=json.dumps({"model": VLM, "keep_alive": 0}).encode(), headers={"Content-Type": "application/json"}), timeout=60).read()
    except OSError: pass


def inspect(r, img):
    o = []; add = lambda k, ok, msg, fix="": o.append(dict(check=k, ok=bool(ok), detail=msg, hint="" if ok else fix))
    ctx = "The picture is a game tile: whatever is described stands on top of a floating hexagonal island with an ornate blue and gold underside. The island and its ornament are normal and not a mistake. " if r["kind"] == "terrain" else "The plain colored background is normal. "
    a = ask(f"{ctx}This should be a game picture of: {r['description']}. First describe in a few words what the picture really shows. Then say whether a player would recognize it as that.", img, {"shows": "string", "recognizable": "boolean"})
    add("recognizable", a["recognizable"], "inspector sees: " + a["shows"][:160], "Describe the most typical feature of the subject first, and give it one big obvious part in the shape.")
    for c in r["must_have"]:
        if c["count"]:
            v = ask(f"Count the {c['what']} in this game picture. Count only clearly separate ones. Answer with the number only.", img, {"count": "integer"})["count"]
            add(f"count:{c['what']}", v == c["count"], f"wanted {c['count']}, inspector counted {v}", "Give each one its own clearly separated part in the shape (same name, no overlap), or lower the count.")
        else:
            v = ask(f"Is there at least one {c['what']} clearly visible in this game picture?", img, {"visible": "boolean"})["visible"]
            add(f"has:{c['what']}", v, "visible" if v else "not visible", "Add it as a part in the shape and make it bigger or closer to the viewer.")
    v = ask("Look at the whole picture, including the empty background, the corners and the underside of the island. Is there any handwriting, letters, words, a signature or a stamp? Curly scroll ornaments are not text.", img, {"has_text": "boolean"})["has_text"]
    add("no_text", not v, "text-like marks" if v else "none", "Change the seed, and remove words such as 'sign' or 'label' from the description.")
    if not any(w in r["description"].lower() for w in ("smoke", "steam", "fog", "cloud")):
        v = ask("Is there any smoke, steam, fog or white cloud in this picture?", img, {"has_smoke": "boolean"})["has_smoke"]; add("no_smoke", not v, "smoke or cloud" if v else "none", "Change the seed, or say 'cold, no smoke' in the description.")
    return o
