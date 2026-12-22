"""Optional visual lip sync. Off by default, and separately authorised."""
from __future__ import annotations
from pathlib import Path
from . import media, models, projects as P, reframe, timing
from .config import digest, file_sig, lang_name
from .host import host

FPS = 25


def _key(c, lang, a, b):
    from .pipeline import mix_path
    ls = c.cfg["lipsync"]
    return digest(file_sig(P.source_path(c.pid, c.doc)), mix_path(c, lang).name, ls["strength"], ls["quality"], a, b, 2)  # the last number changes when the method does


def result(c, lang):
    from .pipeline import total_length
    f = c.work / f"lips-{lang}-{_key(c, lang, 0, total_length(c.doc, lang))}.mp4"
    return f if f.exists() else None


def run(c, lang, span=None) -> Path:
    from .pipeline import total_length
    if not (c.doc["consent"].get("face") or {}).get("granted"):
        raise RuntimeError("Lip sync changes a person's face, so it needs its own permission. Confirm it in the project's Lip sync panel.")
    if not models.installed("musetalk"):
        raise RuntimeError("The lip sync model is not installed. Open Settings, AI models to add it.")
    a, b = span or (0.0, total_length(c.doc, lang))
    out = c.work / f"lips-{lang}-{_key(c, lang, a, b)}.mp4"
    if out.exists():
        return out
    m, segs = c.doc["media"], c.doc["segments"]
    k = min(1, {"draft": 720, "balanced": 1080, "best": 9999}[c.cfg["lipsync"]["quality"]] / min(m["width"], m["height"]))
    w, h = round(m["width"] * k / 2) * 2, round(m["height"] * k / 2) * 2
    tracks = reframe.faces(c, a, b, 12.5 if b - a < 120 else 5, c.sub(0, .1))
    fps = 12.5 if b - a < 120 else 5
    pts = reframe.active(tracks, segs, a, b, fps)
    n = int((b - a) * FPS)
    boxes = []
    for i in range(n):  # interpolate boxes between samples so the pasted mouth does not jitter
        q = i / FPS * fps
        p0, p1, r = pts[min(int(q), len(pts) - 1)], pts[min(int(q) + 1, len(pts) - 1)], q % 1
        if not p0:
            boxes.append(None)
            continue
        p1 = p1 if p1 and abs(p1[1] - p0[1]) < p0[3] else p0
        boxes.append([(p0[j] * (1 - r) + p1[j] * r) * k for j in range(1, 5)])
    # Drive the mouth from speech alone, without music.
    clips, spans, cache = [], [], c.work / "tts"
    for s in segs:
        t = c.doc["tr"].get(lang, {}).get(s["id"])
        if t and t.get("audio") and t.get("fit") and t["fit"]["start"] < b and t["fit"]["start"] + t["fit"]["dur"] > a:
            clips.append({"path": timing.stretched(str(P.folder(c.pid) / t["audio"]["file"]), t["fit"]["rate"], cache), "start": max(0, t["fit"]["start"] - a), "gain": 0})
            spans.append([t["fit"]["start"] - a, t["fit"]["start"] + t["fit"]["dur"] - a])
    if not clips:
        raise RuntimeError(f"There is no {lang_name(lang)} speech in this part of the video.")
    wav = c.work / f"lips-{lang}.wav"
    timing.mix(clips, None, None, wav, b - a, c.cfg["audio"])
    t0 = (c.doc["trim"] or [0])[0]
    host.call("vision", "lipsync", dict(video=str(P.source_path(c.pid, c.doc)), audio=str(wav), out=str(out), start=t0 + a, dur=b - a, w=w, h=h, fps=FPS, faces=boxes, spans=spans,
              root=str(models.path("musetalk")), strength=c.cfg["lipsync"]["strength"], encode=[str(x) for x in media.video_args("h264", "max", c.perf["accel"])], **c.perf), c.sub(.1, 1), c.check)
    return out
