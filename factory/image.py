"""背景抜き・文明色マスク・機械的な検査。"""
import numpy as np
from PIL import Image
from scipy import ndimage as nd
from .config import DATA


def lab(a):
    a = a / 255; a = np.where(a > .04045, ((a + .055) / 1.055) ** 2.4, a / 12.92) @ np.array([[.4124, .2126, .0193], [.3576, .7152, .1192], [.1805, .0722, .9505]]) / np.array([.9505, 1, 1.089])
    f = np.where(a > .008856, np.cbrt(a), 7.787 * a + 16 / 116); return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def cut(img):
    a = np.array(img.convert("RGB")).astype(float); L = lab(a); E = np.concatenate([L[:12].reshape(-1, 3), L[-12:].reshape(-1, 3), L[:, :12].reshape(-1, 3), L[:, -12:].reshape(-1, 3)]); b = np.median(E, 0)
    hue = lambda x: np.degrees(np.arctan2(x[..., 2], x[..., 1])); dh = np.abs((hue(L) - hue(b) + 180) % 360 - 180); C, Cb = np.hypot(L[..., 1], L[..., 2]), np.hypot(b[1], b[2]); dab = np.hypot(L[..., 1] - b[1], L[..., 2] - b[2])
    like = (dh < 20) & (C > Cb * .5) & (L[..., 0] < b[0] + 14) | (dab < 14) & (np.abs(L[..., 0] - b[0]) < 16); like = nd.binary_opening(like); lb, n = nd.label(like)
    ed = np.unique(np.concatenate([lb[0], lb[-1], lb[:, 0], lb[:, -1]])); out = np.isin(lb, ed[ed > 0]); sz = np.bincount(lb.ravel()); m = nd.mean(dab, lb, range(n + 1)); big = np.where((sz > 150) & (np.nan_to_num(m, nan=99) < 16))[0]; out |= np.isin(lb, big[big > 0])
    s = nd.binary_opening(~out, iterations=2); sl, n = nd.label(s)
    if not n: return None, None, dict(bg_chroma=float(Cb))
    z = np.bincount(sl.ravel()); z[0] = 0; s = np.isin(sl, np.where(z > z.max() * .01)[0]); al = np.clip(nd.gaussian_filter(nd.binary_erosion(s).astype(float), 1), 0, 1)
    inn = nd.binary_erosion(s, iterations=3); ix = nd.distance_transform_edt(~inn, return_indices=True)[1] if inn.any() else np.indices(s.shape); rgb = a[tuple(ix)]
    off = np.abs((hue(L) - hue(b) + 180) % 360 - 180) > 25; fr = [float(e.mean()) for e in (off[2], off[-3], off[:, 2], off[:, -3])]
    return Image.fromarray(np.dstack([rgb, al * 255]).astype(np.uint8), "RGBA"), s, dict(bg_chroma=float(Cb), edge=max(fr))


def civ_mask(rgba, near=None):
    a = np.array(rgba).astype(float); L = lab(a[..., :3]); al = a[..., 3] > 128; h = np.degrees(np.arctan2(L[..., 2], L[..., 1])); C = np.hypot(L[..., 1], L[..., 2]); r = (h > 0) & (h < 48) & (C > 26) & al
    if near is not None and near.any(): r &= nd.binary_dilation(near, iterations=50)
    r = nd.binary_opening(nd.binary_closing(r, iterations=5), iterations=2); f = nd.binary_fill_holes(r); hl, _ = nd.label(f & ~r); z = np.bincount(hl.ravel()); z[0] = 0; r |= np.isin(hl, np.where((z < 1500) & (z > 0))[0])
    l, n = nd.label(r)
    if not n: return np.zeros_like(r)
    z = np.bincount(l.ravel()); z[0] = 0; r = np.isin(l, np.where(z > max(150, z.max() * .02))[0]) & al
    return r & ~((L[..., 2] > 38) & (L[..., 0] > 55))   # 金の星は塗らない


def tint(im, mask, col):
    """マスクの中の赤い所だけを文明の色に塗り替える。陰影は残す"""
    a = np.array(im.convert("RGBA")).astype(float); L = lab(a[..., :3]); h = np.degrees(np.arctan2(L[..., 2], L[..., 1])); red = (h > -25) & (h < 55) & (np.hypot(L[..., 1], L[..., 2]) > 14)
    M = (np.array(mask.convert("L")) / 255 * red)[..., None]; v = a[..., :3].max(-1, keepdims=True) / 215
    a[..., :3] = a[..., :3] * (1 - M) + np.clip(v * np.array(col, float), 0, 255) * M; return Image.fromarray(a.round().astype(np.uint8), "RGBA")


_rock = nd.binary_erosion(np.array(Image.open(DATA / "rockmask_plain.png").convert("L")) > 0, iterations=6)
_ref = lab(np.array(Image.open(DATA / "ref.png").convert("RGB")).astype(float))[_rock].mean(0)
_g = np.array(Image.open(DATA / "groundmask_plain.png").convert("L")) > 0
_y, _x = np.where(_g)
HEX = dict(cx=float((_x.min() + _x.max()) / 2), cy=float((_y.min() + _y.max()) / 2), width=float(_x.max() - _x.min() + 1))


def machine_checks(r, img, sil, info, want_sil):
    """[(項目, 合格, 説明, 直し方)]"""
    o = []; add = lambda k, ok, msg, fix="": o.append(dict(check=k, ok=bool(ok), detail=msg, hint="" if ok else fix))
    if sil is None or not .02 < sil.mean() < .9: return [dict(check="background", ok=False, detail="could not separate the subject from the background", hint="Change the seed. If it repeats, avoid colors close to the background (see `background` in the request).")]
    add("background", info["bg_chroma"] > 22, f"background color strength {info['bg_chroma']:.0f}", "Change the seed.")
    add("not_cut_off", info["edge"] < .03, f"{info['edge'] * 100:.1f}% of an edge touched", "Subject reaches the edge of the picture. Make it lower/smaller in the shape, or say 'centered, fully visible' in the description.")
    if want_sil is not None:
        iou = float((sil & want_sil).sum() / (sil | want_sil).sum()); add("matches_shape", iou > .6, f"outline overlap with your shape {iou:.2f}", "The drawing ignored your shape. Make description and shape agree, and merge thin or tiny parts into bigger ones.")
    if r["kind"] == "terrain":
        L = lab(np.array(img.convert("RGB")).astype(float)); d = float(np.linalg.norm(L[_rock].mean(0) - _ref)); cov = float((sil & _rock).sum() / _rock.sum())
        add("island_kept", cov > .97, f"island underside covered {cov:.2f}", "The island changed shape. Change the seed."); add("palette", d < 7, f"color distance from the standard island {d:.1f}", "Change the seed.")
    return o


def ship(im, anchor, long_side, max_bytes):
    """配布用: 余白を切り、長辺を long_side にし、max_bytes 以下の PNG にする。(PNGのバイト列, 説明)
    縮め方は、そのまま -> 256色 -> 128色 -> 64色 の順に試し、それでも入らなければ長辺を1割ずつ小さくする"""
    import io
    im = im.convert("RGBA"); box = im.getchannel("A").point(lambda v: 255 * (v > 20)).getbbox() or (0, 0, *im.size)
    im = im.crop(box); steps = [f"trimmed the empty margin: {im.width}x{im.height}"]; side = min(long_side, max(im.size))
    if side < long_side: steps.append(f"not enlarged: the picture is only {side} px on its long side")
    while True:
        sc = side / max(im.size); t = np.array(im.resize((max(1, round(im.width * sc)), max(1, round(im.height * sc))), Image.LANCZOS))
        t[t[..., 3] == 0] = 0; t = Image.fromarray(t)   # 見えない画素の色を消す（迷い色をなくし、小さくもなる）
        for colors in (None, 256, 128, 64):
            q = t if colors is None else t.quantize(colors, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.FLOYDSTEINBERG)
            b = io.BytesIO(); q.save(b, "PNG", optimize=True); n = b.tell()
            if n <= max_bytes or (colors == 64 and side <= 16):
                if colors: steps.append(f"reduced to {colors} colors")
                if n > max_bytes: steps.append("could not get under the size limit")
                return b.getvalue(), dict(width=t.width, height=t.height, kb=round(n / 1024, 1), colors=colors or "all", scale=round(sc, 4),
                                          anchor=[round((anchor[0] - box[0]) * sc, 1), round((anchor[1] - box[1]) * sc, 1)], steps=steps)
        new = max(16, int(side * .9)); steps.append(f"{side} px did not fit even with 64 colors; long side {new} px"); side = new
