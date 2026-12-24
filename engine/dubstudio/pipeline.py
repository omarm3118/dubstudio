"""Processing stages. Each one is resumable: finished work is found by content hash and skipped."""
from __future__ import annotations
import re, shutil, time
from pathlib import Path
from . import hw, media, models, projects as P, reframe, subtitles, timing, translate
from . import settings as S
from .config import (CLONE_LANGS, NARRATOR_LANGS, VOICES, cps, digest, file_sig, lang_name, read_json, replace, uid, write_json)
from .db import db
from .host import host

LABELS = {"import": "Getting the video", "audio": "Extracting audio", "separate": "Separating voices from background", "transcribe": "Listening and transcribing",
          "speakers": "Recognising speakers", "analyze": "Checking quality", "translate": "Translating", "review": "Waiting for your review", "voices": "Preparing voices",
          "speak": "Generating speech", "mix": "Mixing audio", "render": "Rendering", "lipsync": "Matching lips", "shorts": "Finding the best moments"}
PLANS = {
    "dub": ["import", "audio", "separate", "transcribe", "speakers", "analyze", "translate", "review", "voices", "speak", "mix"],
    "subtitles": ["import", "audio", "transcribe", "speakers", "analyze", "translate"],
    "shorts": ["import", "audio", "transcribe", "speakers", "analyze", "shorts"],
    "voiceover": ["translate", "voices", "speak", "mix"],
    "speech": ["translate", "voices", "speak", "mix"],
    "export": ["translate", "voices", "speak", "mix", "lipsync", "render"],
}
PER_LANG = {"translate", "speak", "mix", "render", "lipsync"}


class NeedsReview(Exception):
    pass


class Ctx:
    """What a stage may use: the document, settings, progress and cancellation."""
    def __init__(self, pid, params, progress, check):
        self.pid, self.params, self.progress, self.check = pid, params, progress, check
        self.work = P.work(pid)
        self.langs_done: list[str] = []
        self.refresh()

    def refresh(self):
        self.doc = P.load(self.pid)
        self.cfg = S.effective(self.doc)
        self.perf = {"accel": self.cfg["performance"]["accel"], "threads": self.cfg["performance"]["threads"]}
        return self.doc

    @property
    def langs(self):
        want = self.params.get("langs") or self.doc["targets"]
        if "what" in self.params:  # an export may also ask for the original language
            return want
        return [x for x in want if x != self.doc["lang"] or self.kind == "voiceover"] or []

    @property
    def kind(self):
        return P.row(self.pid)["kind"]

    def edit(self, fn):
        r = P.mutate(self.pid, fn)
        self.refresh()
        return r

    def sub(self, a, b):
        return lambda p, d=None: self.progress(a + (b - a) * p, d)

    def span(self):
        t = self.doc["trim"]
        return (t[0], t[1] - t[0]) if t else (0.0, self.doc["media"]["duration"])


def _need(role, prefer="auto"):
    m = models.for_role(role, prefer, hw.hardware()["ram"])
    if not m:
        c = next(c for c in models.CATALOG.values() if c["role"] == role)
        raise RuntimeError(f"{c['name']} is not installed. Open Settings, AI models to add it.")
    return m


# ---- getting the source ------------------------------------------------------
def st_import(c: Ctx):
    src = c.doc["source"]
    if src.get("url") and not src.get("path"):
        import os, sys
        import yt_dlp
        dest = P.folder(c.pid)

        def hook(d):
            c.check()
            if d["status"] == "downloading":
                t = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                if t:
                    c.progress(min(.97, d["downloaded_bytes"] / t), {"text": f"{d['downloaded_bytes'] / 1e6:.0f} of {t / 1e6:.0f} MB"})
        q = c.cfg["export"]["resolution"]
        cap = {"720": 720, "1080": 1080, "2160": 2160}.get(q, 1080)
        opts = {"outtmpl": str(dest / "source.%(ext)s"), "format": f"bv*[height<={cap}][ext=mp4]+ba[ext=m4a]/bv*[height<={cap}]+ba/b", "merge_output_format": "mp4",
                "ffmpeg_location": str(Path(media.FFMPEG).parent), "progress_hooks": [hook], "noplaylist": True, "quiet": True, "no_warnings": True, "continuedl": True}
        node = os.environ.get("DUBSTUDIO_NODE")
        if node:
            opts["js_runtimes"] = {"node": {"path": node}}
        try:
            with yt_dlp.YoutubeDL(opts) as y:
                info = y.extract_info(src["url"])
        except yt_dlp.utils.DownloadError as e:
            m = re.sub(r"\x1b\[[0-9;]*m|^ERROR:\s*", "", str(e))
            raise RuntimeError(f"The video could not be downloaded. {m.split('. ')[0][:220]}. If this keeps happening, update the downloader in Settings, Storage.") from e
        f = next(x for x in dest.glob("source.*") if ".part" not in x.name and x.suffix in (".mp4", ".mkv", ".webm", ".m4a", ".mp3", ".opus"))
        c.edit(lambda d: d["source"].update(path=f.name, title=info.get("title"), channel=info.get("uploader")))
        if P.row(c.pid)["name"] in ("", src["url"], "YouTube video"):
            P.meta(c.pid, name=info.get("title") or "YouTube video")
    path = P.source_path(c.pid, c.doc)
    if not c.doc["media"].get("duration"):
        info = media.probe(path)
        c.edit(lambda d: d.update(media=info))
    ready(c.pid, path, c.doc["media"])


def ready(pid, path, info):
    thumb = P.folder(pid) / "thumb.jpg"
    if info.get("video") and not thumb.exists():
        try:
            media.thumbnail(path, thumb, min(info["duration"] * .2, 20))
            P.meta(pid, thumb="thumb.jpg")
        except (media.MediaError, OSError):  # only a picture: never a reason to stop the job
            pass


def _audio(c):
    return c.work / f"audio-{digest(file_sig(P.source_path(c.pid, c.doc)), c.doc['trim'])}.wav"


def st_audio(c: Ctx):
    if not c.doc["media"].get("audio"):
        raise RuntimeError("This video has no sound, so there is nothing to translate.")
    out = _audio(c)
    if not out.exists():
        a, d = c.span()
        media.to_file(["-ss", a, "-t", d, "-i", P.source_path(c.pid, c.doc), "-vn", "-ac", 2, "-ar", 48000, "-c:a", "pcm_s16le"], out,
                      progress=c.progress, duration=d, check=c.check)


def _stems(c):
    """(voices, background) for the current settings; background is None when separation is off."""
    a, cfg = _audio(c), c.cfg["audio"]
    if not cfg["separate"] or not models.for_role("separator"):
        return a, None
    m = _need("separator", cfg["separator"])
    k = digest(a.name, m)
    return c.work / f"voice-{k}.wav", c.work / f"back-{k}.wav"


def st_separate(c: Ctx):
    v, b = _stems(c)
    if b is None or (v.exists() and b.exists()):
        return
    m = _need("separator", c.cfg["audio"]["separator"])
    root = models.path(m)
    host.call("audio", "separate", dict(path=str(_audio(c)), vocals=str(v), background=str(b), method="uvr" if m == "uvr" else "spleeter",
              model=str(root / "uvr.onnx" if m == "uvr" else root / "sherpa-onnx-spleeter-2stems-fp16"), threads=c.perf["threads"]), c.progress, c.check)


def _voice_track(c, denoise=None):
    """The cleanest available speech track, optionally with noise reduction."""
    v, b = _stems(c)
    v = v if v.exists() else _audio(c)
    if denoise if denoise is not None else c.cfg["audio"]["denoise"]:
        root = models.for_role("denoise")
        if root:
            out = c.work / f"clean-{digest(v.name)}.wav"
            if not out.exists():
                host.call("audio", "denoise", dict(path=str(v), out=str(out), model=str(models.path(root) / "gtcrn_simple.onnx"), threads=c.perf["threads"]), None, c.check)
            return out
    return v


# ---- understanding speech ------------------------------------------------------
def st_transcribe(c: Ctx):
    m = _need("asr", c.cfg["asr"]["model"])
    lang = None if c.cfg["source_lang"] == "auto" else c.cfg["source_lang"]
    key = digest(_audio(c).name, m, lang, c.cfg["asr"]["vocabulary"], c.cfg["audio"]["denoise"])
    if c.doc["done"].get("transcribe") == key and c.doc["segments"]:
        return
    raw = c.work / f"asr-{key}.json"
    r = read_json(raw)
    if not r:
        r = host.call("asr", "transcribe", dict(path=str(_voice_track(c)), root=str(models.path(m)), lang=lang, vocabulary=c.cfg["asr"]["vocabulary"], backend="mlx" if m.endswith("mlx") else "ct2",
                      beam=5 if hw.hardware()["tier"] != "light" else 3, **c.perf), c.progress, c.check)
        write_json(raw, r)
    if not r["segments"]:
        raise RuntimeError("No speech was found in this recording.")

    def save(d):
        d.update(lang=r["language"], lang_prob=round(r["probability"], 3), segments=phrases(r["segments"], []), tr={}, speakers=[])
        d["done"]["transcribe"] = key
        d["done"].pop("speakers", None)
        d["targets"] = [t for t in d["targets"] if t != r["language"]]
    c.edit(save)


def _speaker_of(w, turns):
    best, score = None, 0.0
    for t in turns:
        o = min(w["e"], t["e"]) - max(w["s"], t["s"])
        if o > score:
            best, score = t, o
    if not best and turns:
        best = min(turns, key=lambda t: max(t["s"] - w["e"], w["s"] - t["e"]))
    return best


def phrases(segs, turns, max_len=9.0):
    """Rebuild natural phrases from words: break on speaker changes, sentence ends and pauses."""
    words = []
    for s in segs:
        for w in s["words"] or []:
            t = _speaker_of(w, turns)
            words.append({**w, "k": t["k"] if t else 0, "c": t["c"] if t else 1.0, "lp": s["logprob"]})
    # A single word attributed to someone else mid-sentence is a boundary artefact, not a new speaker.
    for a, b, d in zip(words, words[1:], words[2:]):
        if a["k"] == d["k"] != b["k"] and b["e"] - b["s"] < 0.6 and b["s"] - a["e"] < 0.3 and d["s"] - b["e"] < 0.3:
            b["k"] = a["k"]
    out, cur = [], []

    def flush():
        if not cur:
            return
        text = "".join(w["w"] for w in cur).strip()
        if re.search(r"\w", text):
            conf = sum(w["p"] for w in cur) / len(cur)
            sc = sum(w["c"] for w in cur) / len(cur)
            f = []
            if conf < 0.6 or min(w["p"] for w in cur) < 0.12 or cur[0]["lp"] < -1:
                f.append("unclear")
            if turns and sc < 0.52:
                f.append("speaker")
            out.append({"id": uid("s"), "start": round(cur[0]["s"], 3), "end": round(cur[-1]["e"], 3), "k": cur[0]["k"], "text": text, "conf": round(conf, 3),
                        "spk_conf": round(sc, 3), "flags": f, "words": [{x: w[x] for x in ("s", "e", "w", "p")} for w in cur]})
        cur.clear()
    for w in words:
        if cur:
            p, dur = cur[-1], cur[-1]["e"] - cur[0]["s"]
            gap, end = w["s"] - p["e"], bool(re.search(r"[.!?؟。！？…][\"'”»]?$", p["w"].strip()))
            comma = bool(re.search(r"[,;:،؛，]$", p["w"].strip()))
            if w["k"] != p["k"] or gap > 0.9 or (end and dur > 1.2) or (dur > max_len * .6 and (comma or gap > .3)) or dur > max_len:
                flush()
        cur.append(w)
    flush()
    return out


def st_speakers(c: Ctx):
    cfg = c.cfg["speakers"]
    root = models.for_role("speakers")
    key = digest(c.doc["done"].get("transcribe"), cfg, bool(root))
    if c.doc["done"].get("speakers") == key and c.doc["speakers"] and not c.params.get("again"):
        return
    turns, count, over = [], 1, []
    if root and cfg["count"] != 1:
        raw = c.work / f"spk-{key}.json"
        r = read_json(raw)
        if not r:
            b = models.path(root)
            r = host.call("audio", "diarize", dict(path=str(_voice_track(c)), seg_model=str(b / "sherpa-onnx-pyannote-segmentation-3-0/model.onnx"),
                          emb_model=str(b / "embedding.onnx"), count=cfg["count"], sensitivity=cfg["sensitivity"], threads=c.perf["threads"]), c.progress, c.check)
            write_json(raw, r)
        turns, over = r["turns"], r["overlaps"]
    raw = next(iter(c.work.glob(f"asr-{c.doc['done']['transcribe']}.json")))
    edited = any(s.get("edited") or s.get("reviewed") for s in c.doc["segments"])

    def save(d):
        if edited:  # keep the user's text; only reassign voices
            for s in d["segments"]:
                t = _speaker_of({"s": s["start"], "e": s["end"]}, turns)
                s["k"] = t["k"] if t else 0
        else:
            d["segments"] = phrases(read_json(raw)["segments"], turns)
            d["tr"] = {}
        ks = sorted({s["k"] for s in d["segments"]}, key=lambda k: next(s["start"] for s in d["segments"] if s["k"] == k))
        d["speakers"] = [{"id": f"k{i}", "name": f"Speaker {i + 1}", "color": P.COLORS[i % len(P.COLORS)], "voice": {"mode": "default"}} for i in range(len(ks))]
        for s in d["segments"]:
            s["speaker"] = f"k{ks.index(s.pop('k'))}"
        d["overlaps"], d["done"]["speakers"] = over, key
    c.edit(save)


def st_analyze(c: Ctx):
    key = digest(c.doc["done"].get("speakers"), len(c.doc["segments"]))
    if c.doc["done"].get("analyze") == key:
        return
    v, b = _stems(c)
    if not v.exists():
        v, b = _audio(c), None
    q = host.call("audio", "quality", dict(vocals=str(v), background=str(b) if b else None, segments=[{k: s[k] for k in ("id", "start", "end")} for s in c.doc["segments"]],
                  overlaps=c.doc.get("overlaps", [])), None, c.check)
    c.progress(.5)
    write_json(c.work / "peaks.json", q["peaks"])
    u = {}
    if models.for_role("llm") or c.cfg["translation"]["provider"] == "ollama":
        try:
            u = translate.understand(" ".join(s["text"] for s in c.doc["segments"]), c.cfg["translation"])
        except (ValueError, KeyError, OSError):
            u = {}

    def save(d):
        for s in d["segments"]:
            s["flags"] = [f for f in s.get("flags", []) if f in ("unclear", "speaker")] + q["issues"].get(s["id"], [])
        d["quality"], d["content"], d["topic"] = q["overall"], u.get("kind"), u.get("topic", "")
        d["tips"] = tips(d, q["overall"], u.get("kind"))
        d["done"]["analyze"] = key
    c.edit(save)
    P.index(c.pid)
    P.snapshot(c.pid, "Transcript ready")


def tips(d, q, kind):
    """Plain-language suggestions, each with the exact setting it would change."""
    t = []
    if q["is_noisy"]:
        t.append({"text": "The recording is noisy. Noise reduction will give cleaner cloned voices.", "action": "Turn on noise reduction", "patch": {"audio": {"denoise": True}}})
    if q["has_echo"]:
        t.append({"text": "There is noticeable echo. A narrator voice may sound clearer than a clone.", "action": "Use narrator voices", "patch": {"voice": {"mode": "narrator"}}})
    if kind in ("lecture", "tutorial"):
        t.append({"text": f"This sounds like a {kind}. A patient teaching tone usually works best.", "action": "Use the teaching tone", "patch": {"translation": {"tone": "educational"}}})
    if kind in ("podcast", "interview", "conversation") and len(d["speakers"]) == 1:
        t.append({"text": f"This sounds like a {kind}, but only one voice was found. Try finer speaker detection.", "action": "Detect again", "patch": {"speakers": {"sensitivity": .85}}})
    if not q["has_music"]:
        t.append({"text": "There is almost no background sound, so separation can be skipped next time to save time.", "action": "", "patch": {}})
    return t


# ---- translation -----------------------------------------------------------------
def stale(doc, lang, ids=None):
    """Lines whose translation is missing, or whose original text changed after it was translated."""
    t = doc["tr"].get(lang, {})
    return [s for s in doc["segments"] if s["text"].strip() and (ids is None or s["id"] in ids) and
            (s["id"] not in t or not t[s["id"]]["text"] or t[s["id"]].get("src") != P.src_hash(s))]


def st_translate(c: Ctx, lang):
    todo = stale(c.doc, lang, c.params.get("ids"))
    if not todo:
        return
    if lang == c.doc["lang"]:  # a voiceover read in the language it was written in
        return c.edit(lambda d: d["tr"].setdefault(lang, {}).update({s["id"]: {**d["tr"].get(lang, {}).get(s["id"], {}), "text": s["text"], "src": P.src_hash(s), "flags": []} for s in todo}))
    cfg, gl = c.cfg["translation"], db.q("SELECT * FROM glossary")
    segs = c.doc["segments"]
    pos = {s["id"]: i for i, s in enumerate(segs)}
    # Neighbouring lines go together, so the model sees whole thoughts.
    groups, cur = [], []
    for s in todo:
        if cur and (len(cur) >= 10 or sum(len(x["text"]) for x in cur) > 900 or pos[s["id"]] != pos[cur[-1]["id"]] + 1):
            groups.append(cur)
            cur = []
        cur.append(s)
    groups.append(cur)
    for n, g in enumerate(groups):
        c.check()
        a, b = pos[g[0]["id"]], pos[g[-1]["id"]]
        r = translate.batch([{"id": s["id"], "text": s["text"]} for s in g], c.doc["lang"], lang, cfg, gl,
                            [x["text"] for x in segs[max(0, a - 3):a]], [x["text"] for x in segs[b + 1:b + 2]], c.doc.get("topic", ""))

        def save(d):
            t = d["tr"].setdefault(lang, {})
            for s in g:
                x = r.get(s["id"], "")
                keep = {k: v for k, v in t.get(s["id"], {}).items() if k in ("offset", "volume")}
                t[s["id"]] = {**keep, "text": x, "src": P.src_hash(s), "flags": check_line(s, x, lang)}
        c.edit(save)
        c.progress((n + 1) / len(groups), {"text": next(iter(r.values()), "")})
    P.index(c.pid)


def check_line(s, text, lang):
    f = []
    if not text:
        return ["untranslated"]
    digits = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
    nums = lambda x: sorted(re.findall(r"\d+", x.translate(digits).replace(",", "").replace(".", "")))  # noqa: E731
    if nums(s["text"]) and nums(text) and nums(s["text"]) != nums(text):
        f.append("numbers")
    if s["end"] > s["start"] and len(text) / cps(lang) > (s["end"] - s["start"]) * 1.7 + .6:
        f.append("long")
    if len(s["text"]) > 40 and len(text) < len(s["text"]) * .22 and lang not in ("zh", "ja", "ko"):
        f.append("short")
    return f


def st_review(c: Ctx):
    if c.cfg["review"] and not c.params.get("reviewed"):
        raise NeedsReview()


# ---- voices ---------------------------------------------------------------------
def voice_for(c, sp, lang) -> dict:
    """Resolve a speaker's settings to an engine and a voice that can speak this language."""
    v, g = sp.get("voice") or {}, c.cfg["voice"]
    mode = g["mode"] if v.get("mode", "default") == "default" else v["mode"]
    narrator = v.get("narrator") or default_narrator(c, sp)
    base = {"speed": sp.get("speed") or g["speed"], "expression": sp.get("expression", g["expression"]), "steadiness": sp.get("steadiness", g["steadiness"]), "volume": sp.get("volume", 0)}
    if mode in ("clone", "library"):
        ref = text = None
        if mode == "library":
            r = db.one("SELECT * FROM voices WHERE id=?", v.get("voice_id"))
            if r and r["path"]:
                ref, text = str(VOICES / r["path"]), r["ref_text"]
        elif (c.doc["consent"].get("voice") or {}).get("granted") and sp.get("ref"):
            ref, text = str(P.folder(c.pid) / sp["ref"]["file"]), sp["ref"].get("text", "")
        engine = g["engine"] if models.installed(g["engine"]) else "chatterbox"
        if ref and Path(ref).exists() and models.installed(engine) and (engine == "omnivoice" or lang in CLONE_LANGS):
            return {**base, "engine": engine, "voice": ref, "ref_text": text or ""}
    if lang not in NARRATOR_LANGS and lang not in ("no", "ms"):
        raise RuntimeError(f"No installed voice can speak {lang_name(lang)}.")
    if not models.installed("supertonic3"):
        raise RuntimeError("The narrator voices are not installed. Open Settings, AI models to add them.")
    return {**base, "engine": "supertonic", "voice": narrator, "ref_text": ""}


def default_narrator(c, sp):
    """Different speakers get different narrators, starting from the user's favourite."""
    order = [c.cfg["voice"]["narrator"]] + [x for x in ("M1", "F2", "M2", "F3", "M3", "F4", "M4", "F5", "M5", "F1") if x != c.cfg["voice"]["narrator"]]
    i = next((i for i, s in enumerate(c.doc["speakers"]) if s["id"] == sp["id"]), 0)
    return order[i % len(order)]


def st_voices(c: Ctx):
    if not c.doc.get("source") or not (c.doc["consent"].get("voice") or {}).get("granted"):
        return
    track = _voice_track(c)
    emb = models.for_role("speakers")
    over = c.doc.get("overlaps", [])
    for n, sp in enumerate(c.doc["speakers"]):
        c.check()
        mine = [s for s in c.doc["segments"] if s["speaker"] == sp["id"]]
        spans = []
        for s in mine:
            bad = len(set(s.get("flags", [])) & {"noise", "music", "clipping", "quiet"}) + 3 * any(min(o[1], s["end"]) > max(o[0], s["start"]) for o in over)
            spans.append([s["start"], s["end"], s.get("spk_conf", 1), bad])
        key = digest(track.name, spans)
        if not spans or (sp.get("ref") or {}).get("key") == key or (sp.get("ref") or {}).get("custom"):
            continue
        out = c.work / f"ref-{sp['id']}-{key}.wav"
        r = host.call("audio", "reference", dict(path=str(track), spans=spans, out=str(out), emb_model=str(models.path(emb) / "embedding.onnx") if emb else None), None, c.check)
        text = " ".join(s["text"] for u in (r or {}).get("used", []) for s in mine if s["start"] >= u[0] - .05 and s["end"] <= u[1] + .05)

        def save(d):
            s = next(x for x in d["speakers"] if x["id"] == sp["id"])
            if r:
                s["ref"] = {"file": f"work/{out.name}", "key": key, "seconds": r["seconds"], "used": r["used"], "text": text}
                s["weak"] = r["seconds"] < 4
            else:
                s["weak"] = True
        c.edit(save)
        c.progress((n + 1) / len(c.doc["speakers"]))


def spell_numbers(text, lang):
    """Voices read digits unreliably outside English, so numbers are written out first."""
    if lang == "en" or not re.search(r"\d", text):
        return text
    from num2words import num2words
    text = text.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789"))
    comma = lang in ("ar", "zh", "ja", "ko", "hi", "he")  # 1,000 here, 1.000 in most of Europe

    def word(m):
        raw = m.group(0)
        thousands, point = (",", ".") if comma else (".", ",")
        if re.fullmatch(rf"\d{{1,3}}(?:\{thousands}\d{{3}})+", raw):
            raw = raw.replace(thousands, "")
        raw = raw.replace(point, ".")
        try:
            if lang == "ar":
                whole, _, rest = raw.partition(".")
                w = num2words(int(whole), lang="ar") + (" فاصلة " + num2words(int(rest), lang="ar") if rest else "")
                return re.sub(r"\bو ", "و", w).strip()
            return num2words(float(raw) if "." in raw else int(raw), lang={"pt": "pt_BR", "zh": "zh_CN"}.get(lang, lang)).strip()
        except (NotImplementedError, ValueError, OverflowError, KeyError, IndexError):
            return m.group(0)
    percent = {"ar": " بالمئة", "es": " por ciento", "fr": " pour cent", "de": " Prozent", "it": " per cento", "pt": " por cento"}.get(lang)
    if percent:
        text = re.sub(r"(\d)\s*[%٪]", lambda m: m.group(1) + percent, text)
    return re.sub(r"\d+(?:[.,]\d+)*", word, text)


def say(text, lang):
    """Apply the pronunciation dictionary."""
    for p in db.q("SELECT * FROM pronunciations"):
        if p["lang"] in ("", "*", lang):
            text = re.sub(rf"(?<!\w){re.escape(p['word'])}(?!\w)", lambda _: p["say"], text, flags=re.I)
    return spell_numbers(text, lang)


ROOTS = {"chatterbox": "chatterbox", "supertonic": "supertonic3", "omnivoice": "omnivoice"}


PACE = 1.12  # the narrators' own default is a little slow for video


def speak_lines(c, items, lang, v):
    """items: [(text, seed, pace)] in one voice; pace is how fast a narrator speaks naturally. Cached lines come back at once; the rest are generated together."""
    q, clone = c.cfg["voice"]["quality"], v["engine"] != "supertonic"
    sig = file_sig(v["voice"]) if clone else v["voice"]
    d = c.work / "tts"
    d.mkdir(exist_ok=True)
    out, todo = [], {}
    for text, seed, *pace in items:
        text, pace = say(text, lang), pace[0] if pace and not clone else PACE
        key = digest("speak-2", text, lang, v["engine"], sig, *([v["expression"], v["steadiness"], q] if clone else [pace]), seed)
        wav, r = d / f"{key}.wav", read_json(d / f"{key}.json")
        if r and wav.exists():
            out.append({**r, "file": f"work/tts/{wav.name}", "cached": True})
        else:
            out.append(key)
            todo[key] = {"text": text, "out": str(wav), "seed": seed, "pace": pace, "expected": max(len(text) / cps(lang), .6)}
    if todo:
        emb = models.for_role("speakers")
        rs = host.call("tts", "speak", dict(engine=v["engine"], root=str(models.path(ROOTS[v["engine"]])), items=list(todo.values()), lang=lang, voice=v["voice"],
                       ref_text=v["ref_text"], expression=v["expression"], steadiness=v["steadiness"], candidates=2 if clone and q == "best" else 1,
                       sim_model=str(models.path(emb) / "embedding.onnx") if emb and q == "best" else None, **c.perf), None, c.check)
        new = {}
        for (key, _), r in zip(todo.items(), rs):
            write_json(d / f"{key}.json", r)
            new[key] = {**r, "file": f"work/tts/{key}.wav"}
        out = [new[x] if isinstance(x, str) else x for x in out]
    return out


def st_speak(c: Ctx, lang):
    sp = {s["id"]: s for s in c.doc["speakers"]}
    voices = {i: voice_for(c, s, lang) for i, s in sp.items()}
    ids = c.params.get("ids")

    def lines():
        t = c.doc["tr"].get(lang, {})
        return [s for s in c.doc["segments"] if t.get(s["id"], {}).get("text") and (ids is None or s["id"] in ids)]

    def run(todo, a, b):
        t0, made, n = time.time(), 0.0, 0
        # Lines that share a voice are generated together; engines are not swapped back and forth.
        todo = sorted(todo, key=lambda s: (voices[s["speaker"]]["engine"], s["speaker"]))
        while n < len(todo):
            c.check()
            who = todo[n]["speaker"]
            g = [s for s in todo[n:n + 5] if s["speaker"] == who]
            tr = {s["id"]: c.doc["tr"][lang][s["id"]] for s in g}
            rs = speak_lines(c, [(tr[s["id"]]["text"], tr[s["id"]].get("seed", 0), tr[s["id"]].get("pace", PACE)) for s in g], lang, voices[who])
            made += sum(r["duration"] for r in rs if not r.get("cached"))

            def save(d):
                for s, r in zip(g, rs):
                    x = d["tr"].get(lang, {}).get(s["id"])
                    if x and x["text"] == tr[s["id"]]["text"]:  # the user may have edited this line meanwhile
                        x["audio"] = {"file": r["file"], "dur": r["duration"]}
                        x["flags"] = [f for f in x.get("flags", []) if f != "unstable"] + (["unstable"] if r.get("warning") else [])
            c.edit(save)
            n += len(g)
            c.progress(a + (b - a) * n / len(todo), {"text": tr[g[-1]["id"]]["text"], "lang": lang})
        hw.record("narrate" if all(v["engine"] == "supertonic" for v in voices.values()) else "speak", "", made, time.time() - t0)
    todo = [s for s in lines() if not c.doc["tr"][lang][s["id"]].get("audio")]
    run(todo, 0, .85)
    if c.doc.get("source"):
        fit(c, lang)
        # A narrator can speak faster on its own, which sounds better than speeding up a finished recording.
        quick = {}
        for s in lines():
            t = c.doc["tr"][lang][s["id"]]
            if voices[s["speaker"]]["engine"] == "supertonic" and t["fit"]["rate"] > 1.06 and not t.get("pace") and not t.get("speed"):
                quick[s["id"]] = round(min(PACE * t["audio"]["dur"] / max(.3, t["fit"]["room"]), 1.55), 2)
        if quick:
            c.edit(lambda d: [(d["tr"][lang][i].update(pace=p), d["tr"][lang][i].pop("audio", None)) for i, p in quick.items() if i in d["tr"][lang]])
            run([s for s in lines() if s["id"] in quick], .85, .88)
            fit(c, lang)
        # Lines that are still too long get one shorter rewrite, all together, before being flagged.
        if c.cfg["translation"]["fit"] and lang != c.doc["lang"]:
            long = [s for s in lines() if c.doc["tr"][lang][s["id"]].get("fit", {}).get("over", 0) > .25 and not c.doc["tr"][lang][s["id"]].get("manual")
                    and not c.doc["tr"][lang][s["id"]].get("short_try")]
            for s in long:
                c.check()
                t = c.doc["tr"][lang][s["id"]]
                room = t["fit"]["room"] * c.cfg["audio"]["max_speed"] * .95
                new = translate.shorten(t["text"], s["text"], lang, max(10, int(len(t["text"]) * room / t["audio"]["dur"])), c.cfg["translation"])

                def save(d):
                    x = d["tr"][lang][s["id"]]
                    x["short_try"] = True
                    if new != x["text"]:
                        x["text"] = new
                        x.pop("audio", None)
                c.edit(save)
            run([s for s in long if not c.doc["tr"][lang][s["id"]].get("audio")], .88, 1)
            fit(c, lang)
    P.index(c.pid)


def fit(c, lang):
    """Recompute the timing of every line. Cheap, so it runs after each change."""
    def save(d):
        t = d["tr"].get(lang, {})
        durs = {i: x["audio"]["dur"] for i, x in t.items() if x.get("audio")}
        speeds = {s["id"]: s.get("speed") or c.cfg["voice"]["speed"] for s in d["speakers"]}
        if d.get("source"):
            total = d["trim"][1] - d["trim"][0] if d["trim"] else d["media"]["duration"]
            plan = timing.plan(d["segments"], t, durs, c.cfg["audio"], speeds, total)
        else:  # voiceover: lines simply follow one another, separated by the chosen pauses
            plan, at = {}, 0.2
            for s in d["segments"]:
                if s["id"] in durs:
                    r = t[s["id"]].get("speed") or speeds.get(s["speaker"], 1)
                    plan[s["id"]] = {"start": round(at, 3), "dur": round(durs[s["id"]] / r, 3), "rate": r, "over": 0, "room": 0}
                    at += durs[s["id"]] / r + s.get("pause", .45)
        for i, x in t.items():
            if i in plan:
                x["fit"] = plan[i]
                brisk = plan[i]["rate"] * (x["pace"] / 1.25 if x.get("pace", 0) > 1.25 else 1) > 1.32
                x["flags"] = [f for f in x.get("flags", []) if f not in ("timing", "fast")] + (["timing"] if plan[i]["over"] > .3 else []) + (["fast"] if brisk else [])
            else:
                x.pop("fit", None)
    c.edit(save)


def total_length(doc, lang):
    if doc.get("source"):
        return doc["trim"][1] - doc["trim"][0] if doc["trim"] else doc["media"]["duration"]
    f = [x["fit"] for x in doc["tr"].get(lang, {}).values() if x.get("fit")]
    return max((x["start"] + x["dur"] for x in f), default=0) + .3


def mix_path(c, lang):
    """The mix file for the document as it is now; its name changes whenever anything audible changes."""
    d, a = c.doc, c.cfg["audio"]
    sp = {s["id"]: s for s in d["speakers"]}
    items = [[t["audio"]["file"], t["fit"]["start"], t["fit"]["rate"], t.get("volume", 0), sp[s["speaker"]].get("volume", 0)]
             for s in d["segments"] if (t := d["tr"].get(lang, {}).get(s["id"])) and t.get("audio") and t.get("fit")]
    base = _stems(c)[1].name if d.get("source") and _stems(c)[1] else None
    return c.work / f"mix-{lang}-{digest(items, base, {k: a[k] for k in ('background', 'dialogue', 'duck', 'original', 'loudness')})}.wav"


def st_mix(c: Ctx, lang):
    fit(c, lang)
    out = mix_path(c, lang)
    if out.exists():
        return
    d, a, clips = c.doc, c.cfg["audio"], []
    back = orig = None
    if d.get("source"):
        voices, back = _stems(c)
        back = back if back and back.exists() else None
        orig = str(voices if back else _audio(c))
    sp = {s["id"]: s for s in d["speakers"]}
    cache = c.work / "tts"
    lv: dict = {}
    if orig:  # keep natural loud and quiet moments, but pull every speaker towards the same average
        for s in d["segments"]:
            lv.setdefault(s["speaker"], []).append((s["id"], timing.level(orig, s["start"], s["end"])))
    rel = {i: max(-5, min(4, x - sorted(v for _, v in ls)[len(ls) // 2])) for ls in lv.values() for i, x in ls}
    segs = [s for s in d["segments"] if d["tr"].get(lang, {}).get(s["id"], {}).get("fit")]
    if not segs:
        raise RuntimeError(f"There is no {lang_name(lang)} speech to mix yet.")
    for n, s in enumerate(segs):
        c.check()
        t = d["tr"][lang][s["id"]]
        path = timing.stretched(str(P.folder(c.pid) / t["audio"]["file"]), t["fit"]["rate"], cache)
        own = timing.level(path, 0, 1e4)
        clips.append({"path": path, "start": t["fit"]["start"], "gain": -21 - own + rel.get(s["id"], 0) * .6 + a["dialogue"] + t.get("volume", 0) + sp[s["speaker"]].get("volume", 0)})
        c.progress(.5 * (n + 1) / len(segs))
    raw = c.work / f"raw-{lang}.wav"
    timing.mix(clips, str(back) if back else None, orig if a["original"] > -60 else None, raw, total_length(d, lang), a, c.sub(.5, .8))
    m = media.loudness(raw)
    tgt = a["loudness"]
    af = f"loudnorm=I={tgt}:TP=-1.5:LRA=11"
    if m and float(m["input_i"]) > -70:
        af += f":measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true"
    for old in c.work.glob(f"mix-{lang}-*.wav"):
        old.unlink(missing_ok=True)
    media.to_file(["-i", raw, "-af", af, "-ar", 48000, "-c:a", "pcm_s16le"], out, check=c.check)
    raw.unlink(missing_ok=True)

    def save(x):
        x["done"][f"mix:{lang}"] = out.name
    c.edit(save)
    c.langs_done.append(lang)


# ---- lip sync ----------------------------------------------------------------------
def st_lipsync(c: Ctx, lang):
    from . import lipsync
    if c.cfg["lipsync"]["enabled"] and c.doc["media"].get("video") and not c.params.get("audio_only"):
        lipsync.run(c, lang)


# ---- shorts ---------------------------------------------------------------------------
def st_shorts(c: Ctx):
    want = c.params.get("length", [20, 60])
    segs = c.doc["segments"]
    if c.doc["clips"] and not c.params.get("again"):
        return
    # Candidates start on a fresh thought and end on a finished one, so no conversation is cut in half.
    ends = lambda s: bool(re.search(r"[.!?؟。！？…][\"'”»]?$", s["text"].strip()))  # noqa: E731
    cands = []
    for i, s in enumerate(segs):
        if i and not ends(segs[i - 1]) and s["start"] - segs[i - 1]["end"] < 1.2:
            continue
        best = None
        for j in range(i, len(segs)):
            d = segs[j]["end"] - s["start"]
            if d > want[1]:
                break
            if d >= want[0] and ends(segs[j]):
                answered = "?" in segs[j]["text"][-2:] or "؟" in segs[j]["text"][-2:]
                gap = segs[j + 1]["start"] - segs[j]["end"] if j + 1 < len(segs) else 2
                q = (2 if "?" in s["text"] or "؟" in s["text"] else 0) + min(gap, 1.5) - 2 * answered + len({x["speaker"] for x in segs[i:j + 1]}) * .4
                if best is None or q > best[0]:
                    best = (q, j)
        if best:
            q, j = best
            text = " ".join(x["text"] for x in segs[i:j + 1])
            pace = len(text) / max(1, segs[j]["end"] - s["start"])
            cands.append({"start": s["start"], "end": segs[j]["end"], "text": text, "pre": q + min(pace / 15, 1.2) - .5 * sum("unclear" in x.get("flags", []) for x in segs[i:j + 1])})
    if not cands:
        raise RuntimeError("This recording has no complete moment of the length you asked for. Try a shorter clip length.")
    limit = min(24, max(6, int(c.doc["media"]["duration"] / 60 * 1.5)))
    cands = _spread(sorted(cands, key=lambda x: -x["pre"]), limit, .5)
    out = []
    for n, k in enumerate(cands):
        c.check()
        out += translate.rank_clips([k], c.cfg["translation"], c.doc["lang"])
        c.progress((n + 1) / len(cands))
    for k in out:
        k["score"] = round((k["hook"] * .4 + k["complete"] * .3 + k["interest"] * .3) * 10)
    out = _spread(sorted(out, key=lambda x: -x["score"]), c.params.get("count", 10), .3)
    c.edit(lambda d: d.update(clips=[{"id": uid("c"), "start": round(max(0, k["start"] - .15), 2), "end": round(k["end"] + .25, 2), "title": k["title"], "reason": k["reason"],
                                      "score": k["score"], "aspect": "9:16", "track": True} for k in out]))


def _spread(items, limit, allowed):
    out = []
    for k in items:
        if all((min(k["end"], x["end"]) - max(k["start"], x["start"])) / min(k["end"] - k["start"], x["end"] - x["start"]) < allowed for x in out):
            out.append(k)
        if len(out) >= limit:
            break
    return out


# ---- export -------------------------------------------------------------------------------
ASPECTS = {"9:16": (9, 16), "1:1": (1, 1), "16:9": (16, 9), "4:5": (4, 5)}
RES = {"720": 720, "1080": 1080, "1440": 1440, "2160": 2160}


def export_folder(c) -> Path:
    base = c.params.get("folder") or c.cfg["export"]["folder"]
    p = Path(base) if base else P.folder(c.pid) / "exports"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _name(c, lang, tail, ext):
    n = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", P.row(c.pid)["name"]).strip(" .")[:80] or "Video"
    clip = _clip(c)
    if clip:
        n = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", clip["title"]).strip(" .")[:80] or n
    base = f"{n} ({lang_name(lang)}{tail})"
    f, i = export_folder(c) / f"{base}.{ext}", 2
    while f.exists():
        f, i = export_folder(c) / f"{base} {i}.{ext}", i + 1
    return f


def _clip(c):
    return next((x for x in c.doc["clips"] if x["id"] == c.params.get("clip")), None)


ACODEC = {"mp3": ["-c:a", "libmp3lame", "-q:a", 2], "wav": ["-c:a", "pcm_s16le"], "m4a": ["-c:a", "aac", "-b:a", "256k"], "flac": ["-c:a", "flac"], "opus": ["-c:a", "libopus", "-b:a", "128k"]}


def st_render(c: Ctx, lang):
    """params.what: video | audio | subtitles. lang equal to the source means: keep the original speech."""
    e, st = {**c.cfg["export"], **c.params.get("export", {})}, c.cfg["subtitles"]
    what, original = c.params.get("what", "video"), lang == c.doc["lang"] and c.kind != "voiceover"
    clip = _clip(c)
    a, b = (clip["start"], clip["end"]) if clip else (0.0, total_length(c.doc, lang))
    dubbed = not original and not c.params.get("subs_only")
    note = ["-metadata", "comment=Contains AI-generated speech made with DubStudio"] if dubbed and c.cfg["voice"]["disclosure"] else []
    made = []
    sub_lang = {"target": lang, "source": c.doc["lang"]}.get(st["lang"], st["lang"])
    cs = subtitles.cues(c.doc, sub_lang, st, dubbed and sub_lang == lang, a, b) if what == "subtitles" or st["burn"] else []
    if what == "subtitles":
        for ext in c.params.get("formats", ["srt", "vtt"]):
            f = _name(c, lang, " subtitles", ext)
            f.write_text(getattr(subtitles, ext)(cs, st, sub_lang), encoding="utf-8-sig" if ext == "srt" else "utf-8")
            made.append((f, ext))
    elif what == "audio" or not c.doc["media"].get("video"):
        f = _name(c, lang, "", e["audio_format"])
        src = mix_path(c, lang) if dubbed else _audio(c)
        media.to_file(["-ss", a, "-t", b - a, "-i", src, *ACODEC[e["audio_format"]], *note], f, progress=c.progress, duration=b - a, check=c.check)
        made.append((f, "audio"))
    else:
        f = _name(c, lang, "", e["container"])
        _video(c, lang, f, e, st, cs, sub_lang, a, b, dubbed, clip, note)
        made.append((f, "video"))
    for f, kind in made:
        c.edit(lambda d: d["outputs"].insert(0, {"id": uid("o"), "path": str(f), "kind": kind, "lang": lang, "size": f.stat().st_size, "at": time.time(), "clip": clip and clip["id"],
                                                 "duration": round(b - a, 1)}))
    if lang not in c.langs_done:
        c.langs_done.append(lang)


def _video(c, lang, out, e, st, cs, sub_lang, a, b, dubbed, clip, note):
    from . import lipsync
    m, t0 = c.doc["media"], (c.doc["trim"] or [0])[0]
    w, h = m["width"], m["height"]
    src, offset = P.source_path(c.pid, c.doc), t0 + a
    lip = lipsync.result(c, lang) if dubbed and c.cfg["lipsync"]["enabled"] else None
    if lip:
        src, offset = lip, a
    vf, base = [], 0.0
    aspect = clip["aspect"] if clip else e["aspect"]
    if aspect != "source":
        p, q = ASPECTS[aspect]
        cw, ch = (min(w, round(h * p / q)), h) if w * q > h * p else (w, min(h, round(w * q / p)))
        cw, ch = cw // 2 * 2, ch // 2 * 2
        if (cw, ch) != (w // 2 * 2, h // 2 * 2):
            track = clip.get("track", True) if clip else True
            base = .35
            vf.append(reframe.crop(c, a, b, cw, ch, c.sub(0, base)) if track else f"crop={cw}:{ch}")
        w, h = cw, ch
    if e["resolution"] != "source":
        s = RES[e["resolution"]]
        k = s / min(w, h)
        nw, nh = round(w * k / 2) * 2, round(h * k / 2) * 2
        if aspect != "source":  # rounding in the crop must not leak into the final size
            p, q = ASPECTS[aspect]
            nw, nh = round(s * p / min(p, q) / 2) * 2, round(s * q / min(p, q) / 2) * 2
        if (nw, nh) != (w, h):
            vf.append(f"scale={nw}:{nh}:flags=lanczos,setsar=1")
        w, h = nw, nh
    if cs and st["burn"]:
        f = c.work / f"sub-{uid()}.ass"
        f.write_text(subtitles.ass(cs, st, sub_lang, w, h), encoding="utf-8")
        vf.append(media.ass_filter(f))
    if e["fps"] != "source":
        vf.append(f"fps={e['fps']}")
    copy = not vf and not offset and abs(b - m["duration"]) < .1 and m["vcodec"] == e["codec"] and e["container"] == "mp4" and e["quality"] in ("high", "max") and not lip
    audio = ["-ss", a, "-i", mix_path(c, lang)] if dubbed else ["-ss", offset, "-i", P.source_path(c.pid, c.doc)]
    v = ["-c:v", "copy"] if copy else [*(["-vf", ",".join(vf)] if vf else []), *media.video_args(e["codec"], e["quality"], c.perf["accel"])]
    if e["codec"] == "hevc":
        v += ["-tag:v", "hvc1"]
    ac = ["-c:a", "libopus", "-b:a", "192k"] if e["container"] == "mkv" and e["codec"] == "av1" else ["-c:a", "aac", "-b:a", "256k"]
    media.to_file([*(["-ss", offset] if offset else []), "-i", src, *audio, "-map", "0:v:0", "-map", "1:a:0", "-t", b - a, *v, *ac, *note, "-movflags", "+faststart"], out,
                  progress=c.sub(base, 1), duration=b - a, check=c.check)


STAGES = {k[3:]: v for k, v in globals().items() if k.startswith("st_")}
