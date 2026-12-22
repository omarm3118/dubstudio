"""Face tracking for vertical reframing, and optional mouth re-animation with MuseTalk (ONNX)."""
from __future__ import annotations
import os, subprocess
import numpy as np
from ..config import FFMPEG, POPEN_FLAGS, replace
from .common import load_wav, ort_session

_s: dict = {}


def _sess(path, n=0, accel="cpu"):
    if path not in _s:
        _s[path] = ort_session(path, n, accel)
    return _s[path]


def _frames(video, start, dur, fps, w, h, vf=""):
    """Decode a stretch of video as RGB arrays."""
    cmd = [FFMPEG, "-hide_banner", "-loglevel", "error", "-nostdin", "-ss", str(start), "-t", str(dur), "-i", video, "-vf",
           f"fps={fps},{vf or f'scale={w}:{h}'}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, bufsize=w * h * 3, **POPEN_FLAGS)
    try:
        while len(b := p.stdout.read(w * h * 3)) == w * h * 3:
            yield np.frombuffer(b, np.uint8).reshape(h, w, 3)
    finally:
        p.kill()
        p.wait()


def detect(sess, img640, thr=0.6):
    """YuNet on a 640x640 RGB image. Returns [x, y, w, h, score, 5 landmarks]."""
    x = img640[:, :, ::-1].astype(np.float32).transpose(2, 0, 1)[None]
    names = [o.name for o in sess.get_outputs()]
    r = dict(zip(names, sess.run(None, {"input": x})))
    out = []
    for s in (8, 16, 32):
        n = 640 // s
        score = np.sqrt(np.clip(r[f"cls_{s}"][0, :, 0], 0, 1) * np.clip(r[f"obj_{s}"][0, :, 0], 0, 1))
        for i in np.where(score > thr)[0]:
            row, col = divmod(int(i), n)
            b, k = r[f"bbox_{s}"][0, i], r[f"kps_{s}"][0, i]
            w, h = np.exp(b[2]) * s, np.exp(b[3]) * s
            cx, cy = (col + b[0]) * s, (row + b[1]) * s
            pts = [((k[2 * j] + col) * s, (k[2 * j + 1] + row) * s) for j in range(5)]
            out.append([cx - w / 2, cy - h / 2, w, h, float(score[i]), pts])
    out.sort(key=lambda d: -d[4])
    keep = []
    for d in out:
        if all(_iou(d, k) < 0.3 for k in keep):
            keep.append(d)
    return keep


def _iou(a, b):
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    i = max(0, w) * max(0, h)
    return i / (a[2] * a[3] + b[2] * b[3] - i + 1e-6)


def _patch(gray, d):
    """Mouth area, normalised for size and lighting."""
    (x1, y1), (x2, y2) = d[5][3], d[5][4]
    cx, cy, r = (x1 + x2) / 2, (y1 + y2) / 2, max(6, d[2] * 0.28)
    ys = np.clip(np.linspace(cy - r * .7, cy + r, 16).astype(int), 0, 639)
    xs = np.clip(np.linspace(cx - r, cx + r, 20).astype(int), 0, 639)
    p = gray[np.ix_(ys, xs)].astype(np.float32)
    return (p - p.mean()) / (p.std() + 8)


def track(video, start, dur, w, h, model, fps, progress, threads=0):
    k = 640 / max(w, h)
    iw, ih = round(w * k / 2) * 2, round(h * k / 2) * 2
    sess = _sess(model, threads)
    live, tracks, prev = [], [], None
    for i, f in enumerate(_frames(video, start, dur, fps, 640, 640, f"scale={iw}:{ih},pad=640:640:0:0")):
        t = i / fps
        gray = f.mean(2)
        cut = prev is not None and np.abs(gray[::8, ::8] - prev).mean() > 28
        prev = gray[::8, ::8]
        if cut:
            live = []
        nxt = []
        for d in detect(sess, f):
            best = max(live, key=lambda tr: _iou(tr["d"], d), default=None)
            if not best or _iou(best["d"], d) < 0.2:
                best = {"id": len(tracks), "pts": [], "d": d, "m": None}
                tracks.append(best)
            else:
                live.remove(best)
            m = _patch(gray, d)
            motion = float(np.abs(m - best["m"]).mean()) if best["m"] is not None else 0.0
            best.update(d=d, m=m, miss=0)
            best["pts"].append([round(t, 3), *[round(float(v) / k, 1) for v in d[:4]], round(motion, 4)])
            nxt.append(best)
        for tr in live:
            tr["miss"] = tr.get("miss", 0) + 1
            if tr["miss"] < fps:
                nxt.append(tr)
        live = nxt
        if i % 5 == 0:
            progress(min(1, t / max(dur, .1)))
    return [{"id": t["id"], "pts": t["pts"]} for t in tracks if len(t["pts"]) >= 2]


def do_faces(progress, video, start, dur, w, h, model, fps=5, threads=0):
    return track(video, start, dur, w, h, model, fps, progress, threads)


# ---- lip sync ------------------------------------------------------------------
def _mel(a):
    """Whisper log-mel features (80 bands, 30 s windows)."""
    from faster_whisper.feature_extractor import FeatureExtractor
    fe = FeatureExtractor(feature_size=80)
    a = np.pad(a, (0, max(0, 480000 - len(a))))[:480000]
    m = fe(a, padding=0)[:, :3000]
    return np.pad(m, ((0, 0), (0, 3000 - m.shape[1])), constant_values=m.min())[None].astype(np.float32)


def _audio_prompts(a, sess, n, fps):
    feats = []
    for i in range(0, len(a), 480000):
        r = sess.run(None, {sess.get_inputs()[0].name: _cast(sess, 0, _mel(a[i:i + 480000]))})
        feats.append(_stack(r))
    f = np.concatenate(feats, 0)[: int(len(a) / 16000 * 50)]
    f = np.concatenate([np.zeros((4, *f.shape[1:]), f.dtype), f, np.zeros((20, *f.shape[1:]), f.dtype)])
    out = []
    for i in range(n):
        j = min(int(i * 50 / fps), len(f) - 10)
        out.append(f[j:j + 10].reshape(50, 384))
    return np.stack(out)


def _stack(r):
    """Hidden states as [time, 5 layers, 384], whichever way the model exports them."""
    if len(r) >= 5:
        return np.stack([x[0] for x in r[:5]], 1)
    x = r[0]
    if x.ndim == 4 and x.shape[0] == 1:
        x = x[0]
        return x if x.shape[1] == 5 else x.transpose(1, 0, 2)
    if x.ndim == 4:
        return x[:, 0].transpose(1, 0, 2)
    raise RuntimeError(f"Unexpected audio encoder output {x.shape}")


def _cast(sess, i, a):
    t = sess.get_inputs()[i].type
    return a.astype(np.float16 if "float16" in t else np.int64 if "int64" in t else np.float32)


SCALE = 0.18215


class Muse:
    def __init__(self, root, n, accel):
        s = lambda f: ort_session(os.path.join(root, f + "_fp16.onnx"), n, accel)  # noqa: E731
        self.unet, self.enc, self.dec = s("unet"), s("vae_encoder"), s("vae_decoder")
        self.whisper, self.pe, self.parse = s("whisper_encoder"), s("positional_encoding"), s("face_parsing")

    def _run(self, sess, *xs):
        return sess.run(None, {i.name: _cast(sess, k, x) for k, (i, x) in enumerate(zip(sess.get_inputs(), xs))})

    def latents(self, crop):
        x = crop.astype(np.float32).transpose(2, 0, 1)[None] / 127.5 - 1
        m = x.copy()
        m[:, :, 128:] = -1
        z = [self._run(self.enc, y)[0].astype(np.float32)[:, :4] for y in (m, x)]
        return np.concatenate(z, 1) * SCALE

    def generate(self, lat, audio):
        a = self._run(self.pe, audio)[0]
        vals = {"sample": lat, "timestep": np.zeros(1), "encoder_hidden_states": a}
        feeds = {}
        for k, i in enumerate(self.unet.get_inputs()):
            v = next((v for n, v in vals.items() if n[:6] in i.name or i.name[:6] in n), None)
            v = v if v is not None else list(vals.values())[k]
            v = v.reshape(()) if "timestep" in i.name and not i.shape else v
            feeds[i.name] = _cast(self.unet, k, v)
        z = self.unet.run(None, feeds)[0].astype(np.float32) / SCALE
        y = self._run(self.dec, z)[0].astype(np.float32)
        return ((np.clip(y, -1, 1) + 1) * 127.5).transpose(0, 2, 3, 1).astype(np.uint8)

    def mask(self, img):
        """Soft mask of the lower face and mouth, so hair, hands and background stay untouched."""
        from PIL import Image
        im = np.asarray(img.resize((512, 512)), np.float32) / 255
        x = ((im - [0.485, 0.456, 0.406]) / [0.229, 0.224, 0.225]).transpose(2, 0, 1)[None]
        c = self._run(self.parse, x)[0][0].argmax(0)
        face = np.isin(c, [1, 10, 11, 12, 13]).astype(np.uint8) * 255
        return Image.fromarray(face).resize(img.size)


def do_lipsync(progress, video, audio, out, start, dur, w, h, fps, faces, spans, root, strength=1.0, margin=10, accel="auto", threads=0, encode=()):
    """faces: per-frame boxes [x, y, w, h] or null. Frames without speech or a visible face pass through unchanged."""
    from PIL import Image, ImageFilter
    if "muse" not in _s:
        _s["muse"] = Muse(root, threads, accel)
    m = _s["muse"]
    n = len(faces)
    a, _ = load_wav(audio, 16000)
    prompts = _audio_prompts(a, m.whisper, n, fps)
    talk = np.zeros(n, bool)
    for s, e in spans:
        talk[max(0, int(s * fps) - 1):int(e * fps) + 2] = True
    part = out + ".part.mp4"
    p = subprocess.Popen([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
                          *encode, part], stdin=subprocess.PIPE, **POPEN_FLAGS)
    changed, mask = 0, None
    try:
        for i, f in enumerate(_frames(video, start, dur, fps, w, h)):
            if i >= n:
                break
            if talk[i] and faces[i]:
                x, y, bw, bh = faces[i]
                # MuseTalk expects a box from the middle of the forehead to just below the chin.
                x0, x1 = max(0, int(x)), min(w, int(x + bw))
                y0, y1 = max(0, int(y + bh * .12)), min(h, int(y + bh * 1.02) + margin)
                if x1 - x0 > 40 and y1 - y0 > 40:
                    img = Image.fromarray(f)
                    crop = np.asarray(img.crop((x0, y0, x1, y1)).resize((256, 256), Image.LANCZOS))
                    new = Image.fromarray(m.generate(m.latents(crop), prompts[i:i + 1])[0]).resize((x1 - x0, y1 - y0), Image.LANCZOS)
                    cx, cy, r = (x0 + x1) // 2, (y0 + y1) // 2, int(max(x1 - x0, y1 - y0) * .75)
                    box = (cx - r, cy - r, cx + r, cy + r)
                    if changed % 3 == 0 or mask is None or mask.size != (2 * r, 2 * r):
                        seg = np.array(m.mask(img.crop(box)))
                        keep = np.zeros_like(seg)
                        a0, b0, a1, b1 = x0 - box[0], y0 - box[1], x1 - box[0], y1 - box[1]
                        keep[max(b0, r):b1, a0:a1] = seg[max(b0, r):b1, a0:a1]
                        mask = Image.fromarray((keep * strength).astype(np.uint8)).filter(ImageFilter.GaussianBlur(max(1, r * .035)))
                    big = img.crop(box)
                    big.paste(new, (x0 - box[0], y0 - box[1]))
                    img.paste(big, box[:2], mask)
                    f = np.asarray(img)
                    changed += 1
            p.stdin.write(f.tobytes())
            progress((i + 1) / n)
        p.stdin.close()
        if p.wait():
            raise RuntimeError("The lip-synced video could not be written.")
    except BaseException:
        p.kill()
        raise
    replace(part, out)
    return {"changed": changed, "frames": n}


def do_ping(progress):
    return True
