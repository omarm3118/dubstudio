"""Fit generated speech to the original rhythm, and mix the final soundtrack."""
from __future__ import annotations
from pathlib import Path
import numpy as np
import soundfile as sf
from . import media
from .config import digest, replace

SR = 48000


def plan(segs, tr, durs, cfg, speeds, total):
    """Decide where every line starts and how fast it plays.

    Order of preference: natural speed, then borrow the silence that follows, then a gentle speed-up up to the
    user's limit. Anything that still does not fit is flagged instead of being squeezed until it sounds wrong."""
    out, prev_end = {}, {}
    items = [s for s in segs if s["id"] in durs]
    for n, s in enumerate(items):
        t = tr[s["id"]]
        d = durs[s["id"]]
        start = max(0.0, s["start"] + (t.get("offset") or 0))
        if not t.get("offset"):
            start = max(start, min(prev_end.get("any", 0) + 0.04, start + 0.6))
        nxt = next((x["start"] for x in items[n + 1:] if x["start"] >= s["end"] - 0.25), total)
        slot = max(0.3, s["end"] - start)
        room = max(slot, slot + max(0.0, nxt - s["end"] - 0.12) * cfg["borrow"])
        base = speeds.get(s["speaker"], 1.0)
        if t.get("speed"):
            rate = t["speed"]
        else:
            need = d / base
            if need <= slot:
                rate = base * max(0.94, min(1.0, need / slot * 1.08))  # ease into the slot rather than rush
            elif need <= room:
                rate = base
            else:
                rate = base * min(cfg["max_speed"], need / room)
        dur = d / rate
        late = start + dur - max(room + start, nxt - 0.02)
        out[s["id"]] = {"start": round(start, 3), "dur": round(dur, 3), "rate": round(rate, 4), "over": round(max(0.0, late), 3), "room": round(room, 3)}
        prev_end["any"] = start + dur
    return out


def stretched(path: str, rate: float, cache: Path) -> str:
    if abs(rate - 1) < 0.015:
        return path
    out = cache / f"st-{digest(Path(path).name, round(rate, 3))}.wav"
    if not out.exists():
        media.stretch(path, out, rate)
    return str(out)


def _read(path):
    a, sr = sf.read(path, dtype="float32", always_2d=True)
    a = a.mean(1)
    if sr != SR:
        import soxr
        a = soxr.resample(a, sr, SR)
    return a


def level(path, a, b):
    """Loudness (RMS, dB) of one stretch of a file."""
    info = sf.info(path)
    x, _ = sf.read(path, start=int(a * info.samplerate), frames=max(1, int((b - a) * info.samplerate)), dtype="float32", always_2d=True)
    return float(20 * np.log10(np.sqrt((x ** 2).mean()) + 1e-6)) if len(x) else -60.0


def mix(clips, background, original, out, total, cfg, progress=None):
    """clips: [{path, start, gain}]. Works in 30 s blocks so a three-hour film needs no more memory than a short clip."""
    block, n = SR * 30, int(total * SR)
    clips = sorted(clips, key=lambda c: c["start"])
    ready: dict = {}
    # Smooth ducking envelope at 100 points per second.
    env = np.zeros(int(total * 100) + 200, np.float32)
    for c in clips:
        i = sf.info(c["path"])
        c["n"] = int(i.frames / i.samplerate * SR) + 2
        env[max(0, int(c["start"] * 100) - 12):int((c["start"] + c["n"] / SR) * 100) + 25] = 1
    k = np.hanning(31)
    env = np.convolve(env, k / k.sum(), "same")
    g_bg, g_og = 10 ** (cfg["background"] / 20), 10 ** (cfg["original"] / 20) if cfg["original"] > -60 else 0
    fb = sf.SoundFile(background) if background else None
    fo = sf.SoundFile(original) if original and g_og else None
    part = str(out) + ".part.wav"
    with sf.SoundFile(part, "w", SR, 2, "PCM_16") as f:
        for p in range(0, n, block):
            m = min(block, n - p)
            y = np.zeros((m, 2), np.float32)
            duck = 10 ** (-cfg["duck"] * np.interp((p + np.arange(m)) / SR * 100, np.arange(len(env)), env) / 20)
            for src, g in ((fb, g_bg), (fo, g_og)):
                if src:
                    x = src.read(m, dtype="float32", always_2d=True)
                    x = np.repeat(x, 2, 1) if x.shape[1] == 1 else x[:, :2]
                    y[:len(x)] += x * g * duck[:len(x), None].astype(np.float32)
            for c in clips:
                a = int(c["start"] * SR)
                if a >= p + m or a + c["n"] <= p:
                    continue
                if c["path"] not in ready:
                    v = _read(c["path"]) * 10 ** (c["gain"] / 20)
                    q = min(int(SR * 0.008), len(v) // 2)
                    v[:q] *= np.linspace(0, 1, q)
                    v[-q:] *= np.linspace(1, 0, q)
                    ready[c["path"]] = v
                v = ready[c["path"]]
                s0, d0 = max(0, p - a), max(0, a - p)
                z = v[s0:s0 + m - d0]
                y[d0:d0 + len(z)] += z[:, None]
                if a + c["n"] <= p + m:
                    ready.pop(c["path"], None)
            over = np.abs(y).max()
            if over > 0.97:  # soft limiter
                y = np.where(np.abs(y) > 0.8, np.sign(y) * (0.8 + 0.19 * np.tanh((np.abs(y) - 0.8) / 0.19)), y)
            f.write(y)
            if progress:
                progress(min(1, (p + m) / n))
    for x in (fb, fo):
        if x:
            x.close()
    replace(part, out)
