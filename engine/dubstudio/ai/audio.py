"""Speaker detection, vocal separation, noise reduction and recording-quality analysis."""
from __future__ import annotations
import numpy as np
from ..config import replace
from .common import load_wav, save_wav, threads as _threads

_cache: dict = {}


def _unit(v):
    return v / (np.linalg.norm(v) + 1e-9)


def _db(x):
    return float(20 * np.log10(max(float(x), 1e-6)))


def embedding(a, sr, model):
    if ("emb", model) not in _cache:
        import sherpa_onnx as so
        _cache["emb", model] = so.SpeakerEmbeddingExtractor(so.SpeakerEmbeddingExtractorConfig(model=model, num_threads=_threads()))
    ex = _cache["emb", model]
    st = ex.create_stream()
    st.accept_waveform(sr, a)
    st.input_finished()
    return np.array(ex.compute(st), np.float32)


def do_diarize(progress, path, seg_model, emb_model, count=0, sensitivity=0.5, threads=0):
    import sherpa_onnx as so
    a, sr = load_wav(path, 16000)
    # Higher sensitivity separates more voices, so the clustering threshold goes down.
    th = float(np.interp(sensitivity, [0, 0.5, 1], [0.8, 0.6, 0.4]))
    cfg = so.OfflineSpeakerDiarizationConfig(
        segmentation=so.OfflineSpeakerSegmentationModelConfig(
            pyannote=so.OfflineSpeakerSegmentationPyannoteModelConfig(model=seg_model), num_threads=_threads(threads)),
        embedding=so.SpeakerEmbeddingExtractorConfig(model=emb_model, num_threads=_threads(threads)),
        clustering=so.FastClusteringConfig(num_clusters=count or -1, threshold=th),
        min_duration_on=0.25, min_duration_off=0.4)
    if not cfg.validate():
        raise RuntimeError("The speaker detection model is missing or damaged. Repair it in Settings, AI models.")
    d = so.OfflineSpeakerDiarization(cfg)
    res = d.process(a, callback=lambda i, n: (progress(0.85 * i / max(n, 1)), 0)[1]).sort_by_start_time()
    turns = [{"s": round(r.start, 3), "e": round(r.end, 3), "k": int(r.speaker)} for r in res]
    if not turns:
        return {"turns": [], "count": 0, "overlaps": []}
    # Voices heard for under 1.5 s in total are usually clustering noise: fold them into the closest real voice.
    tot: dict = {}
    for t in turns:
        tot[t["k"]] = tot.get(t["k"], 0) + t["e"] - t["s"]
    cents: dict = {}
    for k in tot:
        clips = sorted((t for t in turns if t["k"] == k), key=lambda t: t["s"] - t["e"])[:6]
        cents[k] = _unit(embedding(np.concatenate([a[int(t["s"] * sr):int(t["e"] * sr)] for t in clips]), sr, emb_model))
    major = [k for k in tot if tot[k] >= 1.5] or [max(tot, key=tot.get)]
    remap = {k: k if k in major else max(major, key=lambda m: float(cents[k] @ cents[m])) for k in tot}
    order: dict = {}
    for t in turns:
        t["k"] = order.setdefault(remap[t["k"]], len(order))
    cent = {order[k]: cents[k] for k in major if k in order}
    for i, t in enumerate(turns):
        c = a[int(t["s"] * sr):int(t["e"] * sr)]
        if len(cent) < 2:
            t["c"] = 1.0
        elif len(c) > 0.5 * sr:
            v = _unit(embedding(c, sr, emb_model))
            sims = {k: float(v @ x) for k, x in cent.items()}
            other = max(s for k, s in sims.items() if k != t["k"])
            t["c"] = round(float(np.clip(0.5 + (sims[t["k"]] - other) * 1.6, 0, 1)), 3)
        else:
            t["c"] = 0.5
        progress(0.85 + 0.15 * i / len(turns))
    overlaps = []
    for x, y in zip(turns, turns[1:]):
        o = min(x["e"], y["e"]) - y["s"]
        if o > 0.15 and x["k"] != y["k"]:
            overlaps.append([y["s"], round(y["s"] + o, 3)])
    return {"turns": turns, "count": len(cent), "overlaps": overlaps}


def do_separate(progress, path, vocals, background, method, model, threads=0):
    """Split speech from everything else, in cross-faded chunks so long videos stay within memory."""
    import sherpa_onnx as so
    import soundfile as sf
    key = ("sep", method)
    if key not in _cache:
        n = _threads(threads)
        if method == "uvr":
            mc = so.OfflineSourceSeparationModelConfig(uvr=so.OfflineSourceSeparationUvrModelConfig(model=model), num_threads=n)
        else:
            mc = so.OfflineSourceSeparationModelConfig(spleeter=so.OfflineSourceSeparationSpleeterModelConfig(
                vocals=f"{model}/vocals.fp16.onnx", accompaniment=f"{model}/accompaniment.fp16.onnx"), num_threads=n)
        _cache[key] = so.OfflineSourceSeparation(so.OfflineSourceSeparationConfig(model=mc))
    sep = _cache[key]
    info = sf.info(path)
    sr, total = info.samplerate, info.frames
    size, fade = int(sr * 40), int(sr * 1.0)
    pos, tail = 0, None
    ramp = np.linspace(0, 1, fade, dtype=np.float32)[:, None]
    with sf.SoundFile(vocals + ".part.wav", "w", sr, 2, "PCM_16") as fv, \
            sf.SoundFile(background + ".part.wav", "w", sr, 2, "PCM_16") as fb:
        while pos < total:
            a, _ = sf.read(path, start=pos, frames=size + fade, dtype="float32", always_2d=True)
            a = np.repeat(a, 2, 1) if a.shape[1] == 1 else a[:, :2]
            r = sep.process(sample_rate=sr, samples=np.ascontiguousarray(a.T))
            v = np.array(r.stems[0].data, np.float32).T
            if r.sample_rate != sr:
                import soxr
                v = soxr.resample(v, r.sample_rate, sr)
            v = np.pad(v, ((0, max(0, len(a) - len(v))), (0, 0)))[: len(a)]
            stems = [v, a - v]  # the residual keeps the mix exact: vocals + background == original
            last = pos + size >= total
            for i, f in enumerate((fv, fb)):
                y = stems[i]
                if tail is not None:
                    m = min(fade, len(y))
                    y[:m] = tail[i][:m] * (1 - ramp[:m]) + y[:m] * ramp[:m]
                f.write(np.clip(y if last else y[:size], -1, 1))
            tail = None if last else [s[size:].copy() for s in stems]
            pos += size
            progress(min(1, pos / total))
    replace(vocals + ".part.wav", vocals)
    replace(background + ".part.wav", background)
    return True


def do_denoise(progress, path, out, model, threads=0):
    import sherpa_onnx as so
    if ("dn", model) not in _cache:
        mc = so.OfflineSpeechDenoiserModelConfig(gtcrn=so.OfflineSpeechDenoiserGtcrnModelConfig(model=model),
                                                 num_threads=_threads(threads))
        _cache["dn", model] = so.OfflineSpeechDenoiser(so.OfflineSpeechDenoiserConfig(model=mc))
    dn = _cache["dn", model]
    a, sr = load_wav(path)
    parts, r, n = [], None, sr * 60
    for i in range(0, len(a), n):
        r = dn.run(a[i:i + n], sr)
        parts.append(np.array(r.samples, np.float32))
        progress(min(1, (i + n) / len(a)))
    save_wav(out, np.concatenate(parts), r.sample_rate)
    return {"sr": r.sample_rate}


def do_quality(progress, vocals, background, segments, overlaps):
    """Per-phrase and overall recording checks: noise, music, echo, overlap, clipping, level."""
    v, sr = load_wav(vocals, 16000)
    b = load_wav(background, 16000)[0] if background else None
    w = 400
    n = len(v) // w
    env = np.sqrt((v[:n * w].reshape(n, w) ** 2).mean(1) + 1e-12)
    speech = np.zeros(n, bool)
    for s in segments:
        speech[int(s["start"] * sr / w):int(s["end"] * sr / w) + 1] = True
    floor = _db(np.percentile(env[~speech], 50)) if (~speech).sum() > 8 else _db(np.percentile(env, 3))
    level = _db(np.sqrt((env[speech] ** 2).mean())) if speech.any() else -60.0
    music = _db(np.sqrt((b ** 2).mean())) - level if b is not None and len(b) else -60.0
    # Echo: how slowly the level falls after loud speech stops. A dry room drops within about 100 ms.
    decays, d = [], 20 * np.log10(env + 1e-6)
    if n > 20:
        for i in np.where((d[:-14] > level - 3) & (d[1:-13] < d[:-14] - 2))[0][:4000]:
            run = d[i:i + 14]
            if (np.diff(run) <= 1.0).all():
                hit = np.where(run < run[0] - 18)[0]
                decays.append(hit[0] if len(hit) else 14)
    decay = float(np.median(decays)) * w / sr if len(decays) > 5 else 0.0
    issues = {}
    for s in segments:
        i0, i1 = int(s["start"] * sr), int(s["end"] * sr)
        a = v[i0:i1]
        if len(a) < 200:
            continue
        f, seg_db = [], _db(np.sqrt((a ** 2).mean()))
        if (np.abs(a) > 0.985).mean() > 0.002:
            f.append("clipping")
        if seg_db - floor < 12:
            f.append("noise")
        if seg_db < level - 12:
            f.append("quiet")
        if b is not None and len(b[i0:i1]) and _db(np.sqrt((b[i0:i1] ** 2).mean())) > seg_db - 3:
            f.append("music")
        if any(min(o[1], s["end"]) - max(o[0], s["start"]) > 0.2 for o in overlaps):
            f.append("overlap")
        issues[s["id"]] = f
    m = max(1, int(sr * 0.05))
    k = len(v) // m
    peaks = np.abs(v[:k * m].reshape(k, m)).max(1) if k else np.zeros(1)
    peaks = (peaks / (peaks.max() + 1e-6) * 100).astype(int).tolist()
    return {"issues": issues, "peaks": peaks, "overall": {
        "speech_db": round(level, 1), "noise_db": round(floor, 1), "snr": round(level - floor, 1), "music_db": round(music, 1),
        "echo": round(decay, 2), "has_music": bool(music > -18), "has_echo": bool(decay > 0.27),
        "is_noisy": bool(level - floor < 18), "overlap": round(sum(o[1] - o[0] for o in overlaps), 1)}}


def do_reference(progress, path, spans, out, seconds=9.0, emb_model=None):
    """Build one clean reference clip for a speaker from their best moments."""
    a, sr = load_wav(path, 24000)
    cand = []
    for s, e, conf, bad in spans:
        c = a[int(s * sr):int(e * sr)]
        dur = len(c) / sr
        if dur < 0.8:
            continue
        w = int(sr * 0.025)
        n = len(c) // w
        env = 20 * np.log10(np.sqrt((c[:n * w].reshape(n, w) ** 2).mean(1)) + 1e-6)
        loud = float(np.percentile(env, 85))
        snr = loud - float(np.percentile(env, 8))
        clip = float((np.abs(c) > 0.98).mean())
        score = min(dur, 8) * 0.5 + min(snr, 45) * 0.08 + conf * 3 - bad * 2.5 - clip * 400 - max(0, -38 - loud) * 0.3
        cand.append([score, s, c])
    if not cand:
        return None
    if emb_model and len(cand) > 2:  # prefer moments that sound like the speaker's average voice
        cand = sorted(cand, key=lambda x: -x[0])[:14]
        vs = [_unit(embedding(x[2][: sr * 8], sr, emb_model)) for x in cand]
        mean = _unit(np.mean(vs, 0))
        for x, v in zip(cand, vs):
            x[0] += float(v @ mean) * 4
    cand.sort(key=lambda x: -x[0])
    parts, used, total = [], [], 0.0
    gap, f = np.zeros(int(sr * 0.18), np.float32), int(sr * 0.012)
    for _, s, c in cand:
        take = c[: int((seconds - total) * sr)].copy()
        if len(take) < 0.7 * sr:
            continue
        take[:f] *= np.linspace(0, 1, f)
        take[-f:] *= np.linspace(1, 0, f)
        take *= 0.12 / (np.sqrt((take ** 2).mean()) + 1e-6)
        parts += [np.clip(take, -0.97, 0.97), gap]
        used.append([s, round(s + len(take) / sr, 3)])
        total += len(take) / sr
        if total >= seconds - 0.7:
            break
    if not parts:
        return None
    save_wav(out, np.concatenate(parts[:-1]).astype(np.float32), sr)
    return {"used": used, "seconds": round(total, 2)}


def do_ping(progress):
    return True
