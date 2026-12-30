"""音楽の後処理。耳を使わずにできることだけ: 末尾の無音を切る、実際のテンポと拍の位置を測る、小節の切れ目でループを決める、音量をそろえる、OGG(Opus)とWAVに書く。

生成された曲のテンポは、頼んだBPMから1〜3%ずれる（96 -> 93.8 など）。頼んだ値で小節を数えると60秒で1秒以上ずれるので、必ず測った値を使う。
"""
import io, wave
import numpy as np
from scipy.signal import lfilter, stft
from scipy.ndimage import minimum_filter1d, uniform_filter1d

SR = 48000
HOP = 256            # 拍を測る細かさ（約5ms）
CEILING_DB = -1.0    # 音量をそろえた後のピークの上限


def load(src):
    """ファイル -> (2, N) float32, 48kHz"""
    import av
    c = av.open(str(src) if not hasattr(src, "read") else src); rs = av.AudioResampler(format="fltp", layout="stereo", rate=SR); xs = []
    for f in c.decode(audio=0):
        for g in rs.resample(f): xs.append(g.to_ndarray())
    for g in rs.resample(None): xs.append(g.to_ndarray())
    c.close(); return np.concatenate(xs, axis=1).astype(np.float32)


def k_weight(x):
    """ITU-R BS.1770 の K 重み付けフィルタ（48kHz の係数）"""
    return lfilter([1.0, -2.0, 1.0], [1, -1.99004745483398, 0.99007225036621], lfilter([1.53512485958697, -2.69169618940638, 1.19839281085285], [1, -1.69065929318241, 0.73248077421585], x, axis=1), axis=1)


def lufs(x):
    """ITU-R BS.1770 の積分ラウドネス（48kHz の係数）"""
    y = k_weight(x)
    blk, hop = int(.4 * SR), int(.1 * SR)
    if y.shape[1] < blk: return -99.0
    p = np.array([np.mean(y[:, i:i + blk] ** 2, axis=1).sum() for i in range(0, y.shape[1] - blk + 1, hop)])
    l = -0.691 + 10 * np.log10(p + 1e-12); p = p[l > -70]
    if not len(p): return -99.0
    g = -0.691 + 10 * np.log10(p.mean()) - 10; l = -0.691 + 10 * np.log10(p + 1e-12)
    return float(-0.691 + 10 * np.log10(p[l > g].mean()))


def sfx_lufs(x):
    """短い効果音にも対応したラウドネス。400ms 以上なら ITU-R BS.1770 積分値、短音や極小音なら全体の K 重み平均パワー"""
    if x.shape[1] == 0: return -99.0
    if x.shape[1] >= int(.4 * SR):
        v = lufs(x)
        if v > -90: return v
    y = k_weight(x); p = float(np.mean(y ** 2, axis=1).sum())
    return -99.0 if p <= 1e-11 else float(-0.691 + 10 * np.log10(p + 1e-12))


def audible_sfx(x, win=0.002, below_start=30, below_end=45):
    """効果音の聞こえる範囲 (始め, 終わり) をサンプルで。2ms 窓で立ち上がりと末尾を細かく測る"""
    w = max(1, int(win * SR)); n = x.shape[1] // w
    if not n: return 0, x.shape[1]
    r = 10 * np.log10((x[:, :n * w] ** 2).mean(0).reshape(n, w).mean(1) + 1e-12); rmax = float(r.max())
    if rmax < -60: return 0, x.shape[1]
    on_s = np.where(r > max(rmax - below_start, -60))[0]; on_e = np.where(r > max(rmax - below_end, -65))[0]
    if not len(on_s) or not len(on_e): return 0, x.shape[1]
    return int(on_s[0] * w), int(min(x.shape[1], (on_e[-1] + 1) * w))


def onset_ms(x, win=0.001, below=20):
    """効果音の鳴り始め位置（頭からの ms）。1ms 窓で RMS dB が最大から below dB 以内かつ -55 dB 超になる最初"""
    w = max(1, int(win * SR)); n = x.shape[1] // w
    if not n: return float(x.shape[1] / SR * 1000)
    r = 10 * np.log10((x[:, :n * w] ** 2).mean(0).reshape(n, w).mean(1) + 1e-12); rmax = float(r.max())
    on = np.where(r > max(rmax - below, -55))[0]
    return float(on[0] * w / SR * 1000) if len(on) else float(x.shape[1] / SR * 1000)


def peak_db(x): return float(20 * np.log10(np.abs(x).max() + 1e-9))


def audible(x, win=0.05, below=40):
    """聞こえる範囲 (始め, 終わり) をサンプルで。いちばん大きい所より below dB 小さければ無音とみなす"""
    w = int(win * SR); n = x.shape[1] // w
    if not n: return 0, x.shape[1]
    r = 10 * np.log10((x[:, :n * w] ** 2).mean(0).reshape(n, w).mean(1) + 1e-12); on = np.where(r > r.max() - below)[0]
    return int(on[0] * w), int(min(x.shape[1], (on[-1] + 1) * w))


def onsets(x):
    """音の立ち上がりの強さ（スペクトルの増え方）。1秒あたり SR/HOP 個"""
    _, _, Z = stft(x.mean(0), SR, nperseg=1024, noverlap=1024 - HOP); s = np.log1p(np.abs(Z))
    d = np.maximum(np.diff(s, axis=1), 0).sum(0); return d - d.mean()


def tempo(fl, asked):
    """頼んだBPMの ±8% の中で、実際のテンポを測る。(bpm, 確からしさ 0〜1)。長い間隔（16拍など）で測るほど細かく分かる"""
    fps = SR / HOP; ac = np.correlate(fl, fl, "full")[len(fl) - 1:]; ac = ac / (ac[0] + 1e-12)
    for beats in (16, 8, 4, 2, 1):
        L = beats * 60 * fps / asked; lo, hi = int(L * .92), int(L * 1.08) + 1
        if hi + 1 >= len(ac) or lo < 2: continue
        i = lo + int(np.argmax(ac[lo:hi])); y0, y1, y2 = ac[i - 1], ac[i], ac[i + 1]; dv = y0 - 2 * y1 + y2
        off = 0.5 * (y0 - y2) / dv if dv else 0.0
        return float(beats * 60 * fps / (i + off)), float(y1)
    return float(asked), 0.0


def beat_phase(fl, bpm):
    """拍の頭がどこにあるか（最初の拍の位置, 秒）"""
    fps = SR / HOP; P = 60 * fps / bpm; k = np.arange(int(len(fl) / P)); best, ph = -1e9, 0
    for p in np.arange(0, P, 0.5):
        idx = np.round(p + k * P).astype(int); idx = idx[idx < len(fl)]; v = fl[idx].mean()
        if v > best: best, ph = v, p
    return ph / fps


SEAM_OK = 0.75      # 1小節分の音の並びの相関。同じ曲の無関係な位置どうしは平均0前後、最大0.5程度だった


def _bands(x):
    """時間ごとの帯域の強さ（対数、帯域ごとに曲全体の平均を引いたもの）と、時間ごとの音量。ループのつなぎ目の比較用"""
    f, _, Z = stft(x.mean(0), SR, nperseg=2048, noverlap=2048 - 512); P = np.abs(Z) ** 2; e = np.geomspace(40, 16000, 25)
    B = np.log10(np.stack([P[(f >= a) & (f < b)].sum(0) for a, b in zip(e[:-1], e[1:])]) + 1e-10); return B - B.mean(1, keepdims=True), P.sum(0), SR / 512


def seam(F, E, fps, s, e, w):
    """ループの終わり e で始め s に戻ったとき、本来続くはずの1小節 [e, e+w) と、戻った先の1小節 [s, s+w) の
    音の並び（リズムと音色の時間変化）の相関と、音量の差 dB"""
    i, j, n = int(e * fps), int(s * fps), int(w * fps)
    a, b = F[:, i:i + n], F[:, j:j + n]; n = min(a.shape[1], b.shape[1])
    if n < 4: return -1.0, 99.0
    a, b = a[:, :n].ravel(), b[:, :n].ravel(); a, b = a - a.mean(), b - b.mean()
    c = float((a * b).sum() / (np.sqrt((a * a).sum() * (b * b).sum()) + 1e-9))
    return c, float(abs(10 * np.log10((E[i:i + n].mean() + 1e-12) / (E[j:j + n].mean() + 1e-12))))


def find_loop(x, bpm, beats_per_bar, phase_s, end):
    """小節単位のループ。始めは最初の拍から0〜3小節目、終わりは聞こえる範囲の中で、その後に1小節分の「本来続く音」がある所。
    つなぎ目が良い（SEAM_OK 以上、音量差3dB以下）ものの中でいちばん長いもの。なければ、つなぎ目がいちばん良いもの"""
    F, E, fps = _bands(x); bar = beats_per_bar * 60 / bpm; e_s = end / SR; good = []; other = []
    for k in range(4):
        s = phase_s + k * bar
        for m in range(int((e_s - s - bar) / bar), 1, -1):
            c, dl = seam(F, E, fps, s, s + m * bar, bar); o = (m, c, -k, s, dl)
            (good if c >= SEAM_OK and dl <= 3 else other).append(o)
    if not good and not other: return None
    m, c, _, s, dl = max(good) if good else max(other, key=lambda o: (o[1], o[0]))
    return dict(start_s=s, length_s=m * bar, bars=m, seam_similarity=round(c, 3), seam_level_db=round(dl, 1))


def limit(x, ceiling, win=0.02):
    """ピークが ceiling を超えないよう、前後 win 秒かけてなめらかに下げる。
    前後 w の最小値を、幅 w の移動平均にする: 平均に入る値はどれも、その時点で要る倍率以下なので、上限を必ず守る"""
    need = np.minimum(1.0, ceiling / (np.abs(x).max(0) + 1e-9)); w = max(1, int(win * SR))
    g = uniform_filter1d(minimum_filter1d(need, 2 * w + 1, mode="nearest"), w + 1, mode="nearest")
    return x * np.minimum(g, need)


def level(y, target, extra_db=3.0):
    """積分ラウドネスを target に。ピークは CEILING_DB で抑え、抑えた分の不足は3回まで、合わせて extra_db まで足し直す"""
    l0 = lufs(y)
    if l0 < -90: return y
    g = 10 ** ((target - l0) / 20); top = g * 10 ** (extra_db / 20); out = y
    for _ in range(3):
        out = limit(y * g, 10 ** (CEILING_DB / 20)).astype(np.float32); short = target - lufs(out)
        if short < .2 or g >= top: break
        g = min(top, g * 10 ** (short / 20))
    return out


def level_sfx(y, target, extra_db=3.0):
    """効果音向けの音量揃え。短い打撃のアタックを潰しにくい 5ms リミッタでピーク -1 dBFS 以下を守る"""
    l0 = sfx_lufs(y)
    if l0 < -90: return y
    g = 10 ** ((target - l0) / 20); top = g * 10 ** (extra_db / 20); out = y
    for _ in range(3):
        out = limit(y * g, 10 ** (CEILING_DB / 20), win=0.005).astype(np.float32); short = target - sfx_lufs(out)
        if short < .2 or g >= top: break
        g = min(top, g * 10 ** (short / 20))
    return out


RAW_STD_MIN = 1e-4


def process_sfx(raw, r):
    """生成した効果音 (2,N) と依頼 -> (仕上げた音, 情報, 検品)"""
    checks = []
    add = lambda k, ok, msg, fix="": checks.append(dict(check=k, ok=bool(ok), detail=msg, hint="" if ok else fix))
    finite = bool(raw.size > 0 and np.isfinite(raw).all())
    raw_std = float(np.std(raw)) if finite else 0.0
    valid = finite and raw_std >= RAW_STD_MIN
    add("valid_signal", valid, f"raw std {raw_std:.4f}" if valid else ("non-finite raw audio (NaN/Inf)" if not finite else f"flat or silent raw audio (std {raw_std:.2e} < {RAW_STD_MIN:.2e})"), "The audio model returned a broken or flat waveform. Try a longer seconds value or report to the factory owner.")
    if not valid: raw = np.zeros_like(raw, dtype=np.float32)
    elif raw.shape[1] > 0: raw = (raw - raw.mean(axis=1, keepdims=True)).astype(np.float32)
    asked = float(r["seconds"]); start, end = audible_sfx(raw); before = sfx_lufs(raw[:, start:end])
    pre = min(start, int(.003 * SR)); s0 = start - pre; e0 = min(raw.shape[1], end + int(.03 * SR))
    y = raw[:, s0:e0].copy()
    if y.shape[1] > 0:
        fi = min(y.shape[1] // 8, int(.002 * SR))
        if fi > 1: y[:, :fi] *= np.linspace(0, 1, fi, dtype=np.float32)
        secs_raw = y.shape[1] / SR
        fo = min(y.shape[1] // 4, int(min(0.05, 0.15 * secs_raw) * SR))
        if fo > 1: y[:, -fo:] *= np.linspace(1, 0, fo, dtype=np.float32)
    y = level_sfx(y, r["loudness_lufs"])
    secs = y.shape[1] / SR; on_ms = onset_ms(y); lu = sfx_lufs(y); pk = peak_db(y)
    lo = max(0.05, min(asked * 0.4, asked - 0.25)); hi = max(asked * 1.8, asked + 0.5)
    add("not_silent", before > -45, f"{before:.1f} LUFS before leveling", "Change seed or the description.")
    add("onset", on_ms <= 20.0, f"onset at {on_ms:.1f} ms (limit 20 ms)", "Change seed or ask for a sharper attack.")
    add("length", lo <= secs <= hi, f"{secs:.2f} s of {asked:.2f} s asked (allowed {lo:.2f}-{hi:.2f} s)", "Adjust seconds or change seed.")
    add("peak", pk <= CEILING_DB + 0.05, f"peak {pk:.1f} dBFS (limit {CEILING_DB:.1f} dBFS)", "Lower loudness_lufs or change seed.")
    info = dict(seconds=round(secs, 3), seconds_asked=asked, onset_ms=round(on_ms, 1), samples=int(y.shape[1]), sample_rate=SR, channels=2, lufs=round(lu, 1), lufs_asked=r["loudness_lufs"], peak_dbfs=round(pk, 1))
    return y, info, checks


def process(raw, r):
    """生成した音 (2,N) と依頼 -> (仕上げた音, 情報, 検品)"""
    asked = r["bpm"]; bpb = int(r["time_signature"]); start, end = audible(raw); before = lufs(raw[:, start:end]); checks = []
    add = lambda k, ok, msg, fix="": checks.append(dict(check=k, ok=bool(ok), detail=msg, hint="" if ok else fix))
    fl = onsets(raw[:, :end]); bpm, conf = tempo(fl, asked); info = dict(bpm_asked=asked, bpm_measured=round(bpm, 2), tempo_confidence=round(conf, 3), beats_per_bar=bpb, loop=r["loop"])
    add("not_silent", before > -45, f"{before:.1f} LUFS before leveling", "Change seed or the description.")
    if r["loop"]:
        add("tempo", abs(bpm / asked - 1) <= .04 and conf >= .1, f"asked {asked} BPM, measured {bpm:.1f} (confidence {conf:.2f})", "The beat is unclear. Ask for clearer percussion in the description, or change seed.")
        ph = beat_phase(fl, bpm); lp = find_loop(raw, bpm, bpb, ph, end)
        if lp is None:
            add("loop", False, "too short for a loop of 2 bars", "Ask for more seconds."); y = raw[:, start:end]; info.update(loop=False)
        else:
            s0, s, e = int(round(ph * SR)), int(round(lp["start_s"] * SR)), int(round((lp["start_s"] + lp["length_s"]) * SR))
            y = raw[:, s0:e].copy(); k = int(.01 * SR); fo = np.linspace(1, 0, k, dtype=np.float32)
            if s - s0 >= k: y[:, -k:] = y[:, -k:] * fo + raw[:, s - k:s] * fo[::-1]     # 終わりを、ループ先の直前の音へ10msでつなぐ
            else: y[:, -k:] *= fo
            ok = lp["seam_similarity"] >= SEAM_OK and lp["seam_level_db"] <= 3
            add("loop_seam", ok, f"{lp['bars']} bars; the sound after the loop end and at the loop start match {lp['seam_similarity']:.2f} (needs {SEAM_OK}), level differs {lp['seam_level_db']} dB (3 at most)", "Change seed; with vary 'structure' the candidates also differ in structure.")
            info.update(loop_start=s - s0, loop_length=e - s, loop_start_s=round((s - s0) / SR, 3), loop_length_s=round((e - s) / SR, 3), bars=lp["bars"], seam_similarity=lp["seam_similarity"], seam_level_db=lp["seam_level_db"])
    else:
        e = min(raw.shape[1], end + int(.2 * SR)); y = raw[:, start:e].copy(); k = min(y.shape[1] // 4, int(.2 * SR)); y[:, -k:] *= np.linspace(1, 0, k, dtype=np.float32)
    secs = y.shape[1] / SR; add("length", secs >= .4 * r["seconds"], f"{secs:.1f} s of {r['seconds']} s asked" + (" (after cutting the silent end and whole bars)" if info["loop"] else ""), "Ask for more seconds, or change seed.")
    y = level(y, r["loudness_lufs"])
    info.update(seconds=round(secs, 3), samples=int(y.shape[1]), sample_rate=SR, channels=2, lufs=round(lufs(y), 1), lufs_asked=r["loudness_lufs"], peak_dbfs=round(peak_db(y), 1))
    return y, info, checks


def wav_bytes(y):
    b = io.BytesIO(); q = (np.clip(y, -1, 1) * 32767).round().astype("<i2").T.copy()
    with wave.open(b, "wb") as w: w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(q.tobytes())
    return b.getvalue()


def ogg_bytes(y, tags, kbps=128):
    """Ogg Opus。tags は LOOPSTART / LOOPLENGTH（48kHzのサンプル数）など。Opus は端を正確に保つので、ループ位置もずれない"""
    import av
    b = io.BytesIO(); o = av.open(b, "w", format="ogg"); s = o.add_stream("libopus", rate=SR, layout="stereo"); s.bit_rate = kbps * 1000
    for k, v in tags.items(): s.metadata[k] = str(v)
    f = av.AudioFrame.from_ndarray(np.ascontiguousarray(y, dtype=np.float32), format="fltp", layout="stereo"); f.sample_rate = SR; f.pts = 0
    for p in s.encode(f): o.mux(p)
    for p in s.encode(None): o.mux(p)
    o.close(); return b.getvalue()


def draw(dr, y, info, box, ok):
    """波形とループの範囲を描く（一覧画像用）"""
    x0, y0, w, h = box; n = y.shape[1]; m = np.abs(y).max(0); cols = np.array_split(m, w); mid = y0 + h // 2
    if info.get("loop") and "loop_start" in info:
        a, b = x0 + int(info["loop_start"] / n * w), x0 + int((info["loop_start"] + info["loop_length"]) / n * w); dr.rectangle([a, y0, b, y0 + h], fill=(40, 70, 60) if ok else (80, 45, 45))
        bar = info["loop_length"] / info["bars"]
        for j in range(info["bars"] + 1): xx = x0 + int((info["loop_start"] + j * bar) / n * w); dr.line([xx, y0, xx, y0 + 8], fill=(240, 200, 90))
    for i, c in enumerate(cols):
        v = int((c.max() if len(c) else 0) * h / 2); dr.line([x0 + i, mid - v, x0 + i, mid + v], fill=(200, 210, 230))


def draw_sfx(dr, y, info, box, ok, top_s):
    """効果音の波形と、20ms のオンセット境界・目標秒数の縦線を描く（一覧画像用）"""
    x0, y0, w, h = box; n = y.shape[1]; mid = y0 + h // 2; full_w = max(1, round(w * (top_s / max(info["seconds"], 1e-6))))
    dr.rectangle([x0, y0, x0 + w, y0 + h], fill=(40, 62, 54) if ok else (78, 44, 44))
    if top_s > 0:
        ox = x0 + int(0.02 / top_s * full_w); dr.line([ox, y0, ox, y0 + h], fill=(120, 220, 255))
        ax = x0 + int(info["seconds_asked"] / top_s * full_w)
        if x0 <= ax <= x0 + full_w: dr.line([ax, y0, ax, y0 + h], fill=(240, 200, 90))
    if n > 0 and w > 0:
        m = np.abs(y).max(0); cols = np.array_split(m, w)
        for i, c in enumerate(cols):
            v = int((c.max() if len(c) else 0) * h / 2); dr.line([x0 + i, mid - v, x0 + i, mid + v], fill=(200, 210, 230))
