"""部品表(JSON) -> 下見画像・深度画像・診断。GPUは使わない。"""
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as nd

PITCH = np.radians(35)
F = np.array([0, -np.sin(PITCH), np.cos(PITCH)])   # 視線。+z は奥
R = np.array([1., 0, 0])
U = np.cross(F, R)
TILE_HALF, TILE_SHIFT, NEAR, FAR = 1.75, .4, 2.95, 4.95
SHAPES = ("box", "cylinder", "cone", "ball", "dome", "roof", "rod")
COLORS = [(214, 96, 77), (67, 147, 195), (120, 170, 70), (200, 160, 50), (150, 110, 190), (90, 180, 170), (220, 130, 170), (150, 130, 110)]


class ShapeError(ValueError):
    pass


def _nums(v, n, what):
    if not isinstance(v, (list, tuple)) or len(v) != n or not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v):
        raise ShapeError(f"{what} must be a list of {n} numbers")
    if not all(abs(x) <= 100 for x in v): raise ShapeError(f"{what} must stay between -100 and 100")
    return np.array(v, float)


def _num(v, what, hi):
    if not isinstance(v, (int, float)) or isinstance(v, bool) or not abs(v) <= hi: raise ShapeError(f"{what} must be a number between -{hi} and {hi}")
    return float(v)


def check(parts):
    if not isinstance(parts, list) or not 1 <= len(parts) <= 60:
        raise ShapeError("shape.parts must be a list of 1 to 60 parts")
    out = []
    for i, p in enumerate(parts):
        w = f"shape.parts[{i}]"
        if not isinstance(p, dict) or p.get("shape") not in SHAPES:
            raise ShapeError(f"{w}.shape must be one of {', '.join(SHAPES)}")
        q = dict(shape=p["shape"], name=str(p.get("name", f"{p['shape']}{i}")), civ=bool(p.get("civ", False)))
        unknown = set(p) - {"shape", "name", "civ", "at", "size", "turn", "tilt", "from", "to", "thick"}
        if unknown:
            raise ShapeError(f"{w} has unknown keys: {sorted(unknown)}")
        if p["shape"] == "rod":
            q["a"], q["b"] = _nums(p.get("from"), 3, w + ".from"), _nums(p.get("to"), 3, w + ".to")
            q["thick"] = _num(p.get("thick", .1), w + ".thick", 100)
            if q["thick"] <= 0: raise ShapeError(f"{w}.thick must be positive")
        else:
            q["at"], q["size"] = _nums(p.get("at"), 3, w + ".at"), _nums(p.get("size"), 3, w + ".size")
            if (q["size"] <= 0).any(): raise ShapeError(f"{w}.size must be positive [width, height, depth]")
            q["turn"], q["tilt"] = _num(p.get("turn", 0), w + ".turn", 360), _num(p.get("tilt", 0), w + ".tilt", 360)
        out.append(q)
    return out


def _rot(q):
    a, b = np.radians(q["turn"]), np.radians(q["tilt"])
    ry = np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])
    rz = np.array([[np.cos(b), -np.sin(b), 0], [np.sin(b), np.cos(b), 0], [0, 0, 1]])
    return ry @ rz


def sdf(q, p):
    if q["shape"] == "rod":
        ax = q["b"] - q["a"]; d = p - q["a"]; t = np.clip((d @ ax) / max(ax @ ax, 1e-9), 0, 1)
        return np.linalg.norm(d - t[..., None] * ax, axis=-1) - q["thick"] / 2
    l = (p - q["at"]) @ _rot(q); x, y, z = l[..., 0], l[..., 1], l[..., 2]; w, h, d = q["size"]
    if q["shape"] == "box":
        k = np.stack([np.abs(x) - w / 2, np.abs(y - h / 2) - h / 2, np.abs(z) - d / 2], -1)
        return np.linalg.norm(np.maximum(k, 0), axis=-1) + np.minimum(k.max(-1), 0)
    if q["shape"] == "roof":   # 棟は幅(x)方向
        return np.maximum(np.maximum((np.abs(z) * h + y * d / 2 - d / 2 * h) / np.hypot(h, d / 2), -y), np.abs(x) - w / 2)
    m = min(w, d) / 2; rr = np.hypot(x / (w / 2), z / (d / 2))
    if q["shape"] == "cylinder": return np.maximum((rr - 1) * m, np.abs(y - h / 2) - h / 2)
    if q["shape"] == "cone": return np.maximum((rr - (1 - y / h)) * m * h / np.hypot(h, m), -y)
    if q["shape"] == "ball": return (np.sqrt(rr ** 2 + ((y - h / 2) / (h / 2)) ** 2) - 1) * min(w, h, d) / 2
    return np.maximum((np.sqrt(rr ** 2 + (y / h) ** 2) - 1) * min(w / 2, h, d / 2), -y)   # dome


def _hexd(x, z, r):
    x, z = np.abs(x), np.abs(z); return np.maximum(x * .5 + z * .8660254, x) - r


def island(p):
    x, y, z = p[..., 0], p[..., 1], p[..., 2]
    plate = np.maximum(_hexd(x, z, 1.1), np.abs(y + .06) - .06)
    r = np.clip(1.05 * (1 + y / 1.9), 0, None) + .05 * np.sin(7 * np.arctan2(z, x)) * np.clip(-y, 0, 1)
    return np.minimum(plate, np.maximum(np.maximum(_hexd(x, z, r) * .6, y + .1), -1.7 - y))


def corners(q):
    if q["shape"] == "rod":
        t = q["thick"] / 2; return np.array([e + s * t * np.eye(3)[k] for e in (q["a"], q["b"]) for k in range(3) for s in (-1, 1)])
    w, h, d = q["size"]
    return np.array([[x, y, z] for x in (-w / 2, w / 2) for y in (0, h) for z in (-d / 2, d / 2)]) @ _rot(q).T + q["at"]


def march(parts, tile, n):
    c = np.concatenate([corners(q) for q in parts]) if parts else np.zeros((1, 3))
    if tile: half, cu, cv = TILE_HALF, 0., -TILE_SHIFT
    else:
        a, b = c @ R, c @ U; cu, cv = (a.min() + a.max()) / 2, (b.min() + b.max()) / 2; half = max(np.ptp(a), np.ptp(b)) / 2 / .76
    v, u = np.mgrid[0:n, 0:n]; u = ((u + .5) / n * 2 - 1) * half + cu; v = (1 - (v + .5) / n * 2) * half + cv
    far = 4. if tile else 4 + np.abs(c @ F).max()
    O = (u[..., None] * R + v[..., None] * U - far * F).reshape(-1, 3)
    t = np.zeros(n * n); who = np.full(n * n, -2); act = np.arange(n * n)
    for _ in range(170):
        p = O[act] + t[act, None] * F; ds = [sdf(q, p) for q in parts]
        if tile: ds.append(island(p))
        ds = np.stack(ds); k = ds.argmin(0); d = ds.min(0)
        h = d < .003; who[act[h]] = k[h]; t[act] += np.where(h, 0, d * .72); act = act[~h & (t[act] < far + 4)]
        if not len(act): break
    if tile: who[who == len(parts)] = -1
    P = O + t[:, None] * F
    return t.reshape(n, n), who.reshape(n, n), P.reshape(n, n, 3), dict(half=half, cu=cu, cv=cv)


def depth(parts, tile, n=512):
    t, who, P, cam = march(parts, tile, n); hit = who > -2
    if tile: g = np.where(hit, np.clip(255 - (t - NEAR) / (FAR - NEAR) * 190, 50, 255), 0)
    else: lo, hi = t[hit].min(), t[hit].max(); g = np.where(hit, 255 - (t - lo) / max(hi - lo, .3) * 170, 0)
    up = lambda a, f=Image.BICUBIC: Image.fromarray(a.astype(np.uint8)).resize((1024, 1024), f)
    civ = np.isin(who, [i for i, q in enumerate(parts) if q["civ"]])
    return up(g).convert("RGB"), np.array(up(hit * 255)) > 127, np.array(up(civ * 255)) > 127, cam


def preview(parts, tile, display_px=96, flat=False):
    """下見画像と、直すための診断を返す。"""
    n = 384; t, who, P, cam = march(parts, tile, n); gy, gx = np.gradient(t); s = 2 * cam["half"] / n
    shade = np.clip(.95 - .28 * gx / s * .6 + .2 * gy / s * .35, .35, 1.15); im = np.full((n, n, 3), 245.)
    im[who == -1] = (150, 160, 110)
    for i in range(len(parts)): im[who == i] = COLORS[i % len(COLORS)]
    im = np.where((who > -2)[..., None], im * shade[..., None], im); edge = (who != np.roll(who, 1, 0)) | (who != np.roll(who, 1, 1)); im[edge] = 30
    img = Image.fromarray(im.clip(0, 255).astype(np.uint8)); d = ImageDraw.Draw(img); notes = []; info = []; thin = []
    ppu = (display_px / 2.2) if tile else display_px / (2 * cam["half"] * .76)     # 表示時の1単位あたりpx
    grounded = [corners(q)[:, 1].min() <= .03 for q in parts]
    for i, q in enumerate(parts):
        m = who == i; c = corners(q); ext = np.ptp(c, 0)
        px = int(m.sum()); info.append(dict(part=q["name"], visible_px=px))
        if px < 12: notes.append(f"'{q['name']}' is hidden or outside the picture. Move it toward the viewer (smaller z) or make it bigger.")
        else:
            ys, xs = np.where(m); d.text((xs.mean() - 12, ys.mean() - 5), q["name"][:14], fill=(0, 0, 0))
        small = (q["thick"] if q["shape"] == "rod" else sorted(ext)[1]) * ppu
        if small < 2: thin.append(q["name"])
        if tile and (_hexd(c[:, 0], c[:, 2], 1.1) > .02).any(): notes.append(f"'{q['name']}' sticks out over the edge of the hexagon (keep |x| below 1.1 and |z| below about 1.1).")
        if tile and c[:, 1].max() > 1.35: notes.append(f"'{q['name']}' is very tall (top {c[:, 1].max():.2f}); above 1.3 it is cut off by the top of the picture.")
        if c[:, 1].min() > .05 and not flat:   # 浮いている部品
            o = [j for j in range(len(parts)) if j != i]; pts = c
            lo, hi = pts.min(0) - .06, pts.max(0) + .06
            if not any((corners(parts[j]).min(0) <= hi).all() and (corners(parts[j]).max(0) >= lo).all() for j in o): notes.append(f"'{q['name']}' floats in the air and touches nothing.")
    if thin: notes.append(f"Thinner than 2px at the final {display_px}px, so hard to see there: {', '.join(thin)}. If they matter, make them at least {2 / ppu:.2f} thick.")
    if not any(grounded) and not flat: notes.append("Nothing stands on the ground (y=0).")
    if len(parts) > 18: notes.append(f"{len(parts)} parts is a lot for a {display_px}px picture. Fewer, bigger parts read better.")
    return img, dict(ok=not notes, notes=notes, parts=info)
