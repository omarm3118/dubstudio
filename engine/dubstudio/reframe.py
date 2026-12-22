"""Decide where the camera looks when a wide video becomes a vertical one."""
from __future__ import annotations
import numpy as np
from . import models, projects as P
from .config import digest, file_sig, read_json, uid, write_json
from .host import host


def faces(c, a, b, fps=5, progress=None):
    """Face tracks for a stretch of the project timeline (cached)."""
    if not models.installed("faces"):
        return []
    src, m, t0 = P.source_path(c.pid, c.doc), c.doc["media"], (c.doc["trim"] or [0])[0]
    f = c.work / f"faces-{digest(file_sig(src), t0 + a, b - a, fps)}.json"
    r = read_json(f)
    if r is None:
        r = host.call("vision", "faces", dict(video=str(src), start=t0 + a, dur=b - a, w=m["width"], h=m["height"], fps=fps,
                      model=str(models.path("faces") / "yunet.onnx"), threads=c.perf["threads"]), progress, c.check)
        write_json(f, r)
    return r


def active(tracks, segs, a, b, fps):
    """For every sample, the face that is speaking: the visible one whose mouth moves most while the phrase is spoken."""
    n = int((b - a) * fps) + 1
    at = [dict() for _ in range(n)]
    for t in tracks:
        for p in t["pts"]:
            i = int(round(p[0] * fps))
            if i < n:
                at[i][t["id"]] = p
    pick: list = [None] * n
    voice: dict = {}
    for s in segs:
        i0, i1 = max(0, int((s["start"] - a) * fps)), min(n, int((s["end"] - a) * fps) + 1)
        if i1 <= 0 or i0 >= n:
            continue
        score: dict = {}
        for i in range(i0, i1):
            for k, p in at[i].items():
                score.setdefault(k, []).append(p[5] * (p[3] * p[4]) ** .15)
        if not score:
            continue
        cover = max(len(v) for v in score.values())
        rank = {k: float(np.mean(v)) * (len(v) / cover) ** .5 * (1.25 if voice.get(s["speaker"]) == k else 1) for k, v in score.items()}
        best = max(rank, key=rank.get)
        voice[s["speaker"]] = best
        for i in range(i0, i1):
            pick[i] = best if best in at[i] else max(at[i], key=lambda k: at[i][k][3] * at[i][k][4], default=None)
    last = None
    out = []
    for i in range(n):
        k = pick[i] if pick[i] is not None else last if last in at[i] else max(at[i], key=lambda q: at[i][q][3] * at[i][q][4], default=None)
        out.append(at[i].get(k))
        last = k if k is not None else last
    return out


def path(points, w, h, cw, ch):
    """Smooth follow inside a shot, hard cut when the speaker changes: the way a camera operator would do it."""
    x, y, out = None, None, []
    for p in points:
        if p is not None:
            tx, ty = p[1] + p[3] / 2 - cw / 2, p[2] + p[4] * .5 - ch * .4
            if x is None or abs(tx - x) > cw * .55:
                x, y = tx, ty
            else:
                dx, dy = tx - x, ty - y
                x += dx * .22 if abs(dx) > cw * .06 else 0
                y += dy * .22 if abs(dy) > ch * .06 else 0
        elif x is None:
            out.append(None)
            continue
        out.append((float(np.clip(x, 0, w - cw)), float(np.clip(y, 0, h - ch))))
    first = next((o for o in out if o), ((w - cw) / 2, (h - ch) / 2))
    return [o or first for o in out]


def crop(c, a, b, cw, ch, progress=None) -> str:
    """FFmpeg crop filter that follows the active speaker."""
    from .media import filter_path
    w, h, fps = c.doc["media"]["width"], c.doc["media"]["height"], 5
    tr = faces(c, a, b, fps, progress)
    if not tr:
        return f"crop={cw}:{ch}"
    pts = path(active(tr, c.doc["segments"], a, b, fps), w, h, cw, ch)
    lines, step = [], 25 // fps
    for i, (x, y) in enumerate(pts):
        nx, ny = pts[min(i + 1, len(pts) - 1)]
        jump = abs(nx - x) > cw * .3
        for j in range(step):
            k = 0 if jump else j / step
            lines.append(f"{(i + j / step) / fps:.3f} crop x {x + (nx - x) * k:.1f}, crop y {y + (ny - y) * k:.1f};")
    f = c.work / f"cam-{uid()}.txt"
    f.write_text("\n".join(lines))
    return f"sendcmd=f='{filter_path(f)}',crop={cw}:{ch}:{pts[0][0]:.0f}:{pts[0][1]:.0f}"
