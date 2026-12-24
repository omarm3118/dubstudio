"""Local HTTP API. Listens on the loopback address only and needs the token created at launch."""
from __future__ import annotations
import asyncio, json, mimetypes, os, queue as pyqueue, re, secrets, shutil, subprocess, sys, threading, time
from pathlib import Path
import psutil
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, StreamingResponse
from starlette.concurrency import run_in_threadpool
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles
from . import __version__, config, hw, media, models, pipeline, projects as P, subtitles, timing, translate
from . import settings as S
from .config import DATA, FONTS, LANGS, LOGS, PACKS, POPEN_FLAGS, PROJECTS, TMP, VOICES, digest, now, read_json, uid
from .db import db, search
from .host import host
from .jobs import jobs, tonight

# Windows lets other programs change these in the registry, which can stop the interface from loading.
for _t, _e in (("text/javascript", ".js"), ("text/css", ".css"), ("image/webp", ".webp"), ("font/ttf", ".ttf"), ("audio/wav", ".wav"), ("video/mp4", ".mp4"),
               ("video/webm", ".webm"), ("video/x-matroska", ".mkv"), ("image/jpeg", ".jpg"), ("image/png", ".png"), ("application/json", ".json")):
    mimetypes.add_type(_t, _e)

TOKEN = os.environ.get("DUBSTUDIO_TOKEN") or secrets.token_urlsafe(24)
ROUTES: list = []
VIDEO = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".mpg", ".mpeg", ".wmv", ".flv", ".ts", ".3gp"}
AUDIO = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".wma"}


def api(path, method="POST"):
    """Register a handler that takes the JSON body as keyword arguments."""
    def deco(fn):
        async def handler(req: Request):
            try:
                args = dict(req.path_params)
                if method in ("POST", "PATCH", "DELETE") and (body := await req.body()):
                    args.update(json.loads(body))
                elif method == "GET":
                    args.update({k: v for k, v in req.query_params.items() if k != "t"})
                r = await run_in_threadpool(fn, **args)
                return r if hasattr(r, "status_code") else JSONResponse({"ok": True} if r is None else r)
            except (KeyError, StopIteration) as e:
                return JSONResponse({"error": str(e).strip("'\"") or "Not found."}, 404)
            except (ValueError, RuntimeError, OSError, TypeError) as e:
                return JSONResponse({"error": str(e)}, 400)
        ROUTES.append(Route("/api" + path, handler, methods=[method]))
        return fn
    return deco


# ---- start-up -------------------------------------------------------------------
@api("/boot", "GET")
def boot():
    h = hw.hardware()
    return {"version": __version__, "langs": {k: {"name": v[0], "native": v[1], "rtl": v[2], "clone": k in config.CLONE_LANGS, "narrate": k in config.NARRATOR_LANGS or k in ("no", "ms")} for k, v in LANGS.items()},
            "settings": S.global_settings(), "defaults": S.DEFAULTS, "hardware": h, "models": models.listing(), "recommended": models.recommended(h["ram"], h["vram"]),
            "tones": list(translate.TONES), "fonts": fonts(), "onboarded": db.get("onboarded", False), "data": str(DATA), "disk_free": shutil.disk_usage(DATA).free, "stages": pipeline.LABELS}


def fonts():
    m = read_json(FONTS / "fonts.json", [])
    return m


@api("/onboarded")
def onboarded():
    db.set("onboarded", True)


@api("/settings")
def set_settings(patch):
    s = S.update_global(patch)
    if patch.keys() & {"performance", "translation"}:
        host.unload()
    return s


@api("/settings/reset")
def reset_settings(section=None):
    cur = db.get("settings", {})
    db.set("settings", {} if section is None else {k: v for k, v in cur.items() if k != section})
    return S.global_settings()


@api("/system", "GET")
def system():
    return {**hw.live(), "loaded": host.loaded(), "ollama": translate.ollama_models()}


# ---- projects ---------------------------------------------------------------------
LIST = "SELECT id,name,kind,folder,favorite,created,updated,deleted,status,thumb,duration FROM projects"


@api("/projects", "GET")
def list_projects():
    rows = db.q(LIST + " ORDER BY updated DESC")
    mem: dict = {}
    for m in db.q("SELECT * FROM members"):
        mem.setdefault(m["project"], []).append(m["grp"])
    for r in rows:
        d = db.one("SELECT json_extract(doc,'$.targets') t, json_extract(doc,'$.lang') l, json_array_length(doc,'$.outputs') o, json_array_length(doc,'$.clips') c FROM projects WHERE id=?", r["id"])
        r.update(targets=json.loads(d["t"] or "[]"), lang=d["l"], outputs=d["o"], clips=d["c"], collections=mem.get(r["id"], []))
    return {"projects": rows, "groups": db.q("SELECT * FROM groups ORDER BY name")}


def _setup(kind, targets, settings, consent=None):
    doc = P.new_doc(targets=targets or [], settings=settings or {})
    if consent and consent.get("voice"):
        P.op_consent(doc, "voice", True, consent.get("who", ""))
    return doc


@api("/inspect")
def inspect(path=None, url=None):
    """Look at a file or link before importing it."""
    if path:
        p = Path(path)
        if p.suffix.lower() == ".dubstudio":
            return {"package": True, "path": str(p), "title": p.stem}
        info = media.probe(p)
        if not info["audio"]:
            raise ValueError(f"{p.name} has no sound.")
        return {**info, "path": str(p), "title": p.stem}
    if not re.match(r"https?://", url or ""):
        raise ValueError("Paste a full link, starting with https://")
    import yt_dlp
    opts = {"quiet": True, "no_warnings": True, "extract_flat": "in_playlist", "skip_download": True, "playlistend": 100}
    if os.environ.get("DUBSTUDIO_NODE"):
        opts["js_runtimes"] = {"node": {"path": os.environ["DUBSTUDIO_NODE"]}}
    try:
        with yt_dlp.YoutubeDL(opts) as y:
            i = y.extract_info(url, download=False)
    except yt_dlp.utils.DownloadError as e:
        m = re.sub(r"\x1b\[[0-9;]*m|^ERROR:\s*", "", str(e)).split(". ")[0]
        raise ValueError(f"This link could not be opened. {m[:200]}") from e
    if i.get("_type") == "playlist":
        return {"playlist": True, "title": i.get("title"), "items": [{"url": e.get("url"), "title": e.get("title"), "duration": e.get("duration")} for e in i["entries"] if e]}
    return {"url": i.get("webpage_url") or url, "title": i.get("title"), "duration": i.get("duration"), "channel": i.get("uploader"), "thumb": i.get("thumbnail"),
            "width": i.get("width"), "height": i.get("height"), "video": True, "audio": True}


@api("/projects")
def create_projects(items, kind="dub", targets=None, settings=None, start=True, at=None, consent=None, folder=None, params=None):
    """Create one project per item (batch import) and queue them."""
    out = []
    if not items or not all(it.get("path") or it.get("url") for it in items):
        raise ValueError("Choose a file or paste a link first.")
    for it in items:
        doc = _setup(kind, targets, settings, consent)
        doc["source"] = {"path": it.get("path"), "url": it.get("url"), "title": it.get("title")}
        if it.get("trim"):
            doc["trim"] = [round(float(x), 2) for x in it["trim"]]
        if it.get("path"):
            doc["media"] = media.probe(it["path"])
        elif it.get("duration"):
            doc["media"] = {}
        pid = P.create(it.get("title") or "YouTube video", kind, doc)
        if folder:
            P.meta(pid, folder=folder)
        if it.get("path"):
            threading.Thread(target=pipeline.ready, args=(pid, Path(it["path"]), doc["media"]), daemon=True).start()
        if start:
            jobs.add(pid, kind, params, at=tonight(S.global_settings()["schedule"]["night_start"]) if at == "tonight" else at)
        out.append(pid)
    return {"ids": out}


@api("/voiceover")
def create_voiceover(name="", script="", lang="en", targets=None, voice=None):
    doc = P.new_doc(lang=lang, targets=list(dict.fromkeys([lang, *(targets or [])])))
    P.op_speaker_add(doc, "Narrator")
    doc["speakers"][0]["voice"] = voice or {"mode": "narrator", "narrator": S.global_settings()["voice"]["narrator"]}
    _script(doc, script)
    pid = P.create(name or (script.strip().split("\n")[0][:50] or "New voiceover"), "voiceover", doc)
    P.index(pid)
    return {"id": pid}


def _script(doc, text):
    """Sentences become lines, blank lines become longer pauses, and "Name:" starts a new speaker."""
    names = {s["name"].lower(): s["id"] for s in doc["speakers"]}
    who = doc["speakers"][0]["id"]
    for para in re.split(r"\n\s*\n", text.strip()):
        for ln in para.split("\n"):
            m = re.match(r"^\s*([^\s:：][^:：\n]{0,24})[:：]\s+(.+)$", ln)
            if m and len(m.group(1).split()) <= 3:
                k = m.group(1).strip()
                if k.lower() not in names:
                    names[k.lower()] = P.op_speaker_add(doc, k)
                    doc["speakers"][-1]["voice"] = {"mode": "narrator"}
                who, ln = names[k.lower()], m.group(2)
            for s in re.split(r"(?<=[.!?؟。！？…])\s+", ln.strip()):
                if s.strip():
                    P.op_add(doc, None, s.strip(), who)
        if doc["segments"]:
            doc["segments"][-1]["pause"] = .9
    used = {s["speaker"] for s in doc["segments"]}
    doc["speakers"] = [s for s in doc["speakers"] if s["id"] in used] or doc["speakers"][:1]


@api("/projects/{id}/script")
def set_script(id, script):
    def f(d):
        old = {s["text"]: s for s in d["segments"]}
        d["segments"] = []
        _script(d, script)
        for s in d["segments"]:  # unchanged sentences keep their audio
            if s["text"] in old:
                s["id"] = old.pop(s["text"])["id"]
        keep = {s["id"] for s in d["segments"]}
        for t in d["tr"].values():
            for i in [i for i in t if i not in keep]:
                t.pop(i)
    P.autosnap(id, "Before edits")
    P.mutate(id, f)
    P.index(id)


@api("/projects/{id}", "GET")
def get_project(id):
    r = P.row(id)
    doc = json.loads(r.pop("doc"))
    stale = {}
    for lang in doc["targets"]:
        t = doc["tr"].get(lang, {})
        stale[lang] = {"text": [s["id"] for s in pipeline.stale(doc, lang)], "audio": [i for i, x in t.items() if x["text"] and not x.get("audio")]}
        if doc["speakers"] and t and any(x.get("fit") for x in t.values()):
            c = pipeline.Ctx(id, {}, None, None)
            stale[lang]["mix"] = not pipeline.mix_path(c, lang).exists()
            stale[lang]["mix_file"] = f"work/{pipeline.mix_path(c, lang).name}"
    c = pipeline.Ctx(id, {}, None, None)
    r["audio_file"] = f"work/{pipeline._audio(c).name}" if doc.get("source") and doc["source"].get("path") and _exists(id, doc) and pipeline._audio(c).exists() else None
    return {**r, "doc": doc, "stale": stale, "settings": S.effective(doc), "source_ok": not doc.get("source") or _exists(id, doc),
            "jobs": [j for j in jobs.listing() if j["project"] == id and j["status"] not in ("done", "cancelled")][:3]}


def _exists(pid, doc):
    if doc["source"].get("url") and not doc["source"].get("path"):
        return True
    try:
        return bool(P.source_path(pid, doc))
    except (OSError, TypeError):
        return False


@api("/projects/{id}/op")
def project_op(id, op, args=None):
    if op not in P.OPS:
        raise ValueError("Unknown edit")
    r = P.apply(id, op, args or {})
    if op in ("translation", "speaker", "merge", "delete", "split", "segment", "settings"):
        doc = P.load(id)
        c = pipeline.Ctx(id, {}, None, None)
        for lang, t in doc["tr"].items():
            if any(x.get("audio") for x in t.values()):
                pipeline.fit(c, lang)
        if op == "speaker" and set(args or {}) & {"voice", "expression", "steadiness"}:
            P.mutate(id, lambda d: P._clear_audio(d, [s["id"] for s in d["segments"] if s["speaker"] == args["id"]]))
    return {"result": r}


@api("/projects/{id}/undo")
def undo(id, back=True):
    if db.one("SELECT 1 x FROM jobs WHERE project=? AND status='running'", id):
        raise ValueError("Wait for the current job to finish, then undo.")
    return {"changed": P.step(id, back)}


@api("/projects/{id}/proxy")
def proxy(id):
    """A small playable copy for formats the preview cannot decode."""
    doc = P.load(id)
    src = P.source_path(id, doc)
    out = P.work(id) / f"peaks-proxy-{digest(config.file_sig(src))}.mp4"
    if not out.exists():
        media.to_file(["-i", src, "-vf", "scale=-2:'min(540,ih)'", "-c:v", "libx264", "-preset", "veryfast", "-crf", 26, "-pix_fmt", "yuv420p", "-an", "-movflags", "+faststart"], out)
    return {"url": f"/files/{id}/work/{out.name}"}


@api("/projects/{id}/meta")
def project_meta(id, **kw):
    P.meta(id, **{k: v for k, v in kw.items() if k in ("name", "folder", "favorite")})
    if "name" in kw:
        P.index(id)


@api("/projects/{id}/delete")
def project_delete(id, forever=False):
    for j in db.q("SELECT id FROM jobs WHERE project=? AND status NOT IN ('done','cancelled','failed')", id):
        jobs.cancel(j["id"])
    if forever:
        for _ in range(40):
            if jobs.current is None or db.one("SELECT project FROM jobs WHERE id=?", jobs.current)["project"] != id:
                break
            time.sleep(.25)
        P.purge(id)
    else:
        P.meta(id, deleted=now())


@api("/projects/{id}/recover")
def project_recover(id):
    P.meta(id, deleted=None)


@api("/projects/{id}/duplicate")
def project_duplicate(id):
    return {"id": P.duplicate(id)}


@api("/projects/{id}/relink")
def project_relink(id, path):
    info = media.probe(path)

    def f(d):
        if d["media"].get("duration") and abs(info["duration"] - d["media"]["duration"]) > 1:
            raise ValueError("This looks like a different video: its length does not match.")
        d["source"]["path"] = path
    P.mutate(id, f)


@api("/projects/{id}/versions", "GET")
def versions(id):
    return db.q("SELECT id, created, label, auto FROM versions WHERE project=? ORDER BY created DESC", id)


@api("/projects/{id}/version")
def version(id, action="save", version=None, label=""):
    if action == "restore":
        P.restore(id, version)
    elif action == "delete":
        db.x("DELETE FROM versions WHERE id=? AND project=?", version, id)
    else:
        P.snapshot(id, label or "Saved by you", auto=False)


@api("/projects/{id}/pack")
def pack(id, path):
    P.pack(id, Path(path))


@api("/unpack")
def unpack(path):
    return {"id": P.unpack(Path(path))}


@api("/projects/{id}/tip")
def apply_tip(id, index):
    d = P.load(id)
    t = d["tips"][index]
    P.apply(id, "settings", {"patch": t["patch"]})
    P.mutate(id, lambda x: x["tips"].pop(index))
    if "speakers" in t["patch"]:
        jobs.add(id, "dub")


@api("/groups")
def group(id=None, name=None, kind="folder", color="#007AFF", delete=False):
    if delete:
        db.x("DELETE FROM groups WHERE id=?", id)
        db.x("DELETE FROM members WHERE grp=?", id)
        db.x("UPDATE projects SET folder=NULL WHERE folder=?", id)
    elif id:
        db.x("UPDATE groups SET name=?, color=? WHERE id=?", name, color, id)
    else:
        db.insert("groups", {"id": uid("g_"), "kind": kind, "name": name, "color": color, "created": now()})
    P.notify("projects")


@api("/groups/member")
def member(group, project, on=True):
    db.x("INSERT OR IGNORE INTO members VALUES(?,?)" if on else "DELETE FROM members WHERE grp=? AND project=?", group, project)
    P.notify("projects")


@api("/search", "GET")
def do_search(q=""):
    return search(q)


# ---- processing ----------------------------------------------------------------------
@api("/projects/{id}/run")
def run(id, type, params=None, priority=0, at=None, title=""):
    return {"job": jobs.add(id, type, params, priority, tonight(S.global_settings()["schedule"]["night_start"]) if at == "tonight" else at, title)}


@api("/projects/{id}/estimate")
def estimate(id=None, kind="dub", duration=60, targets=1, narrated=False):
    return {**hw.estimate(float(duration), [s for s in pipeline.PLANS[kind] if s != "review"], int(targets), narrated), "free": shutil.disk_usage(DATA).free}


@api("/jobs", "GET")
def list_jobs():
    return jobs.listing()


@api("/jobs/{id}/{action}")
def job_action(id, action, value=None):
    f = {"pause": jobs.pause, "resume": jobs.resume, "retry": jobs.resume, "cancel": jobs.cancel, "remove": jobs.remove}
    if action == "approve":
        jobs.resume(id, reviewed=True)
    elif action == "priority":
        jobs.priority(id, value)
    elif action == "schedule":
        jobs.schedule(id, tonight(S.global_settings()["schedule"]["night_start"]) if value == "tonight" else float(value))
    else:
        f[action](id)


@api("/queue")
def queue_action(action, ids=None):
    if action == "reorder":
        jobs.reorder(ids)
    elif action == "clear":
        jobs.clear()
    else:
        for j in jobs.listing():
            if action == "pause" and j["status"] in ("running", "queued"):
                jobs.pause(j["id"])
            elif action == "resume" and j["status"] == "paused":
                jobs.resume(j["id"])


@api("/stats", "GET")
def stats():
    rows = db.q("SELECT j.id, j.type, j.finished, j.stats, p.name FROM jobs j LEFT JOIN projects p ON p.id=j.project WHERE j.status='done' ORDER BY j.finished DESC LIMIT 60")
    return {"jobs": [{**r, "stats": json.loads(r["stats"] or "{}")} for r in rows],
            "rates": {s: {"rate": round(hw.rate(s), 3), "runs": db.one("SELECT COUNT(*) n FROM timings WHERE stage=?", s)["n"]} for s in hw.BASE}}


# ---- voices --------------------------------------------------------------------------------
@api("/voices", "GET")
def voices():
    return [{**v, "consent": json.loads(v["consent"] or "{}"), "settings": json.loads(v["settings"] or "{}")} for v in db.q("SELECT * FROM voices ORDER BY created DESC")]


@api("/voices")
def add_voice(name, path=None, project=None, speaker=None, who="", authorized=False, lang=""):
    """A library voice needs a clean sample and a statement that its owner agreed."""
    if not authorized:
        raise ValueError("Confirm that you have permission to clone this voice.")
    vid = uid("v_")
    out = VOICES / f"{vid}.wav"
    text = ""
    if project:
        sp = next(s for s in P.load(project)["speakers"] if s["id"] == speaker)
        if not sp.get("ref"):
            raise ValueError("This speaker has no voice sample yet. Process the video first.")
        shutil.copyfile(P.folder(project) / sp["ref"]["file"], out)
        text = sp["ref"].get("text", "")
    else:
        d = media.probe(path)["duration"]
        if d < 3:
            raise ValueError("The recording is too short. Use at least 5 seconds of clear speech.")
        raw = TMP / f"{vid}.wav"
        media.to_file(["-i", path, "-vn", "-ac", 1, "-ar", 24000, "-t", 180, "-c:a", "pcm_s16le"], raw)
        n = min(d, 180)
        spans = [[i, min(n, i + 6), 1, 0] for i in range(0, int(n), 6)]
        emb = models.for_role("speakers")
        r = host.call("audio", "reference", dict(path=str(raw), spans=spans, out=str(out), emb_model=str(models.path(emb) / "embedding.onnx") if emb else None))
        raw.unlink(missing_ok=True)
        if not r:
            raise ValueError("No clear speech was found in this recording.")
    db.insert("voices", {"id": vid, "name": name, "kind": "clone", "lang": lang, "path": out.name, "ref_text": text, "color": P.COLORS[db.one("SELECT COUNT(*) n FROM voices")["n"] % 8],
                         "consent": json.dumps({"who": who, "at": now()}), "settings": "{}", "created": now()})
    return {"id": vid}


@api("/voices/{id}/edit")
def edit_voice(id, name=None, color=None, delete=False):
    v = db.one("SELECT * FROM voices WHERE id=?", id)
    if delete:
        db.x("DELETE FROM voices WHERE id=?", id)
        (VOICES / v["path"]).unlink(missing_ok=True)
    else:
        db.x("UPDATE voices SET name=?, color=? WHERE id=?", name or v["name"], color or v["color"], id)


SAMPLE = {"en": "Hello. This is how I sound when I tell your story.", "ar": "مرحبا. هكذا يبدو صوتي عندما أروي قصتك.", "es": "Hola. Así sueno cuando cuento tu historia.", "fr": "Bonjour. Voici ma voix quand je raconte votre histoire.",
          "de": "Hallo. So klinge ich, wenn ich deine Geschichte erzähle.", "it": "Ciao. Ecco come suono quando racconto la tua storia.", "pt": "Olá. É assim que eu soo quando conto a sua história."}


@api("/preview/voice")
def preview_voice(lang="en", narrator=None, voice_id=None, project=None, speaker=None, text=None):
    """A short spoken sample of any voice, cached."""
    text = text or SAMPLE.get(lang) or SAMPLE["en"]
    lang = lang if text != SAMPLE["en"] else "en"
    pid = project or "previews"
    (PROJECTS / pid).mkdir(exist_ok=True)

    class C(pipeline.Ctx):
        def __init__(self):  # previews outside a project have no document
            self.pid, self.work, self.check = pid, P.work(pid), lambda: None
            self.cfg = S.global_settings()
            self.doc = P.new_doc()
            self.perf = {"accel": self.cfg["performance"]["accel"], "threads": self.cfg["performance"]["threads"]}
            if project:
                self.refresh()
    c = C()
    sp = next((s for s in c.doc["speakers"] if s["id"] == speaker), None) or {"id": "x", "voice": {"mode": "library", "voice_id": voice_id} if voice_id else {"mode": "narrator", "narrator": narrator or "F1"}}
    if project and speaker:
        c.progress = lambda *a: None
        if not sp.get("ref"):
            pipeline.st_voices(c)
            sp = next(s for s in c.doc["speakers"] if s["id"] == speaker)
    v = pipeline.voice_for(c, sp, lang)
    r = pipeline.speak_lines(c, [(text, 0)], lang, v)[0]
    f = timing.stretched(str(P.folder(pid) / r["file"]), v["speed"], c.work / "tts")
    return {"url": f"/files/{pid}/work/tts/{Path(f).name}", "engine": v["engine"]}


@api("/projects/{id}/conversation")
def preview_conversation(id, lang):
    """A short exchange with one line from every speaker, using their current voices."""
    c = pipeline.Ctx(id, {}, lambda *a: None, lambda: None)
    pipeline.st_voices(c)
    clips, at, seen = [], .1, []
    for s in c.doc["segments"]:
        t = c.doc["tr"].get(lang, {}).get(s["id"], {}).get("text")
        if t and s["speaker"] not in seen and 12 < len(t) < 160:
            seen.append(s["speaker"])
            v = pipeline.voice_for(c, next(x for x in c.doc["speakers"] if x["id"] == s["speaker"]), lang)
            r = pipeline.speak_lines(c, [(t, 0)], lang, v)[0]
            f = timing.stretched(str(P.folder(id) / r["file"]), v["speed"], c.work / "tts")
            clips.append({"path": f, "start": at, "gain": -21 - timing.level(f, 0, 1e4) + v["volume"]})
            at += r["duration"] / v["speed"] + .35
    if not clips:
        raise ValueError("Translate the video first, then preview the conversation.")
    out = c.work / f"talk-{lang}.wav"
    timing.mix(clips, None, None, out, at, c.cfg["audio"])
    return {"url": f"/files/{id}/work/{out.name}?v={time.time():.0f}", "speakers": len(clips)}


# ---- previews ---------------------------------------------------------------------------------
@api("/projects/{id}/frame")
def subtitle_frame(id, lang, at, aspect="source"):
    """One real rendered frame, so the preview can never differ from the export."""
    c = pipeline.Ctx(id, {}, lambda *a: None, lambda: None)
    m, st = c.doc["media"], c.cfg["subtitles"]
    out = c.work / "frame.jpg"
    cs = subtitles.cues(c.doc, lang, st, bool(c.doc["tr"].get(lang)))
    f = c.work / "frame.ass"
    f.write_text(subtitles.ass([{**x, "s": x["s"] - at, "e": x["e"] - at, "words": [{**w, "s": w["s"] - at, "e": w["e"] - at} for w in x["words"]]} for x in cs if x["e"] > at], st, lang, m["width"], m["height"]), encoding="utf-8")
    media.to_file(["-ss", (c.doc["trim"] or [0])[0] + at, "-i", P.source_path(id, c.doc), "-frames:v", 1, "-vf", media.ass_filter(f) + ",scale=960:-2", "-q:v", 3], out)
    return {"url": f"/files/{id}/work/frame.jpg?v={time.time():.0f}"}


@api("/projects/{id}/lipsync-preview")
def lipsync_preview(id, lang, at=0, seconds=3):
    from . import lipsync
    c = pipeline.Ctx(id, {}, lambda *a: None, lambda: None)
    b = min(pipeline.total_length(c.doc, lang), at + seconds)
    v = lipsync.run(c, lang, (at, b))
    out = c.work / f"{v.stem}-p.mp4"
    media.to_file(["-i", v, "-ss", at, "-t", b - at, "-i", pipeline.mix_path(c, lang), "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-shortest"], out)
    return {"url": f"/files/{id}/work/{out.name}"}


@api("/projects/{id}/camera")
def camera(id, start, end, aspect="9:16"):
    """Where the vertical crop looks over time, as percentages, so a preview can follow the speaker like the export does."""
    from . import reframe
    c = pipeline.Ctx(id, {}, lambda *a: None, lambda: None)
    p, q = (int(x) for x in aspect.split(":"))
    w, h, fps = c.doc["media"]["width"], c.doc["media"]["height"], 5
    cw, ch = min(w, h * p / q), min(h, w * q / p)
    tr = reframe.faces(c, start, end, fps) if end - start <= 600 else []
    pts = reframe.path(reframe.active(tr, c.doc["segments"], start, end, fps), w, h, cw, ch) if tr else []
    return {"fps": fps, "at": [[round(100 * x / max(1, w - cw), 1), round(100 * y / max(1, h - ch), 1)] for x, y in pts]}


@api("/projects/{id}/cues", "GET")
def get_cues(id, lang):
    c = pipeline.Ctx(id, {}, None, None)
    st = c.cfg["subtitles"]
    return [{"s": x["s"], "e": x["e"], "text": subtitles.wrap(x["text"], st["max_chars"], st["lines"], lang)} for x in subtitles.cues(c.doc, lang, st, bool(c.doc["tr"].get(lang)))]


# ---- dictionaries and presets ----------------------------------------------------------------------
def _crud(table, fields):
    @api(f"/{table}", "GET")
    def ls():
        return db.q(f"SELECT * FROM {table}")

    @api(f"/{table}")
    def save(id=None, delete=False, **kw):
        if delete:
            return db.x(f"DELETE FROM {table} WHERE id=?", id)
        row = {k: kw.get(k, "") for k in fields}
        if not str(row[fields[0]]).strip():
            raise ValueError("Enter a word first.")
        db.insert(table, {"id": id or uid("d_"), **row})


_crud("glossary", ("source", "target", "lang", "note"))
_crud("pronunciations", ("word", "say", "lang"))


@api("/presets", "GET")
def presets():
    return [{**p, "settings": json.loads(p["settings"])} for p in db.q("SELECT * FROM presets ORDER BY created")]


@api("/presets")
def save_preset(name="", settings=None, id=None, delete=False):
    if delete:
        return db.x("DELETE FROM presets WHERE id=?", id)
    if not name.strip():
        raise ValueError("Give the preset a name.")
    db.insert("presets", {"id": id or uid("e_"), "name": name.strip(), "settings": json.dumps(settings or {}), "created": now()})


# ---- models, storage, maintenance ---------------------------------------------------------------------
@api("/models", "GET")
def list_models():
    return models.listing()


@api("/models/{id}/{action}")
def model_action(id, action, accept=False):
    if action == "download" and models.CATALOG[id].get("noncommercial") and not accept:
        raise ValueError("Accept the non-commercial licence first.")
    {"download": models.download, "pause": models.pause, "remove": models.remove, "repair": models.repair}[action](id)


@api("/models-setup")
def model_setup(ids):
    for i in ids:
        if not models.installed(i):
            models.download(i)


def _du(p: Path):
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.exists() else 0


@api("/storage", "GET")
def storage():
    names = {r["id"]: r["name"] for r in db.q("SELECT id,name FROM projects")}
    pr = sorted(({"id": d.name, "name": names.get(d.name, "Previews"), "size": _du(d), "cache": _du(d / "work")} for d in PROJECTS.iterdir() if d.is_dir()), key=lambda x: -x["size"])
    return {"models": _du(config.MODELS) + _du(PACKS), "projects": pr, "voices": _du(VOICES), "logs": _du(LOGS), **hw.live(), "path": str(DATA)}


@api("/storage/clean")
def clean(project=None):
    """Remove files that can be regenerated. Generated speech in use, voice samples and media are kept."""
    if jobs.current:
        raise ValueError("Wait for the current job to finish first.")
    freed = 0
    for d in [PROJECTS / project] if project else list(PROJECTS.iterdir()):
        r = db.one("SELECT doc FROM projects WHERE id=?", d.name)
        used = r["doc"] if r else ""
        for f in (d / "work").rglob("*"):
            if f.is_file() and (f.stem.split(".")[0] not in used) and not f.name.startswith(("asr-", "spk-", "peaks", "mix-")):
                freed += f.stat().st_size
                f.unlink(missing_ok=True)
    for f in TMP.iterdir():
        if f.is_file():
            f.unlink(missing_ok=True)
    return {"freed": freed}


@api("/verify")
def verify():
    """Installation check: every bundled tool and every installed model."""
    out = []

    def t(name, fn, fix=""):
        try:
            d = fn()
            out.append({"name": name, "ok": True, "detail": d or ""})
        except Exception as e:  # noqa: BLE001
            out.append({"name": name, "ok": False, "detail": str(e)[:200], "fix": fix})
    ver = lambda exe, a: subprocess.run([exe, a], capture_output=True, text=True, timeout=20, **POPEN_FLAGS)  # noqa: E731
    t("Video tools", lambda: ver(config.FFMPEG, "-version").stdout.split("\n")[0][:40])
    t("Language model runtime", lambda: (ver(config.LLAMA, "--version").stderr or "ready").split("\n")[0][:60])
    t("Video downloader", lambda: __import__("yt_dlp.version").version.__version__, "ytdlp")
    t("Database", lambda: "Healthy" if db.one("PRAGMA quick_check")["quick_check"] == "ok" else (_ for _ in ()).throw(RuntimeError("Damaged")))
    for k in ("asr", "audio", "tts", "vision"):
        t({"asr": "Speech recognition engine", "audio": "Audio engine", "tts": "Voice engine", "vision": "Video engine"}[k], lambda k=k: (host.busy[k] or host.call(k, "ping", {})) and "Ready")
    for m, c in models.CATALOG.items():
        if models.path(m).exists():
            t(c["name"], lambda m=m: "Complete" if models.installed(m) else (_ for _ in ()).throw(RuntimeError("Incomplete or damaged")), "model:" + m)
    host.unload()
    return out


@api("/update-downloader")
def update_downloader():
    """Video sites change often, so the downloader can be refreshed without updating the app."""
    r = subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-cache-dir", "--upgrade", "--target", str(PACKS / "ytdlp"), "yt-dlp[default]"],
                       capture_output=True, text=True, **POPEN_FLAGS)
    if r.returncode:
        raise RuntimeError("The update could not be installed. Check your connection and try again.")
    return {"restart": True}


@api("/unload")
def unload():
    host.unload()


# ---- files and live events ------------------------------------------------------------------------------
async def files(req: Request):
    pid, rel = req.path_params["pid"], req.path_params["path"]
    if rel == "source":
        p = P.source_path(pid, P.load(pid))
    elif pid == "voices":
        p = (VOICES / rel).resolve()
        if not p.is_relative_to(VOICES):
            return JSONResponse({"error": "Not found"}, 404)
    else:
        p = (P.folder(pid) / rel).resolve()
        if not p.is_relative_to(PROJECTS):
            return JSONResponse({"error": "Not found"}, 404)
    return FileResponse(p) if p.is_file() else JSONResponse({"error": "Not found"}, 404)


async def events(req: Request):
    q: pyqueue.Queue = pyqueue.Queue(500)

    def push(m):
        try:
            q.put_nowait(m)
        except pyqueue.Full:
            pass
    P.listeners.append(push)

    async def gen():
        try:
            yield ": hello\n\n"
            quiet = 0
            while not await req.is_disconnected():
                batch = {}
                while not q.empty():
                    m = q.get_nowait()
                    batch[(m["type"], m.get("id"))] = m  # only the newest of each kind matters
                for m in batch.values():
                    yield f"data: {json.dumps(m, ensure_ascii=False)}\n\n"
                quiet = 0 if batch else quiet + 1
                if quiet > 60:
                    quiet = 0
                    yield ": ping\n\n"
                await asyncio.sleep(.25)
        finally:
            P.listeners.remove(push)
    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


class Guard:
    """Only our own window may talk to the engine: loopback host names and the launch token."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            r = Request(scope)
            host_ok = (r.headers.get("host") or "").split(":")[0] in ("127.0.0.1", "localhost")
            open_path = not r.url.path.startswith(("/api", "/files", "/events"))
            sent = r.headers.get("x-token") or r.query_params.get("t") or r.cookies.get("dub") or ""
            if not host_ok or not (open_path or secrets.compare_digest(sent, TOKEN)):
                return await JSONResponse({"error": "Not allowed"}, 403)(scope, receive, send)
        await self.app(scope, receive, send)


def build(ui: str | None):
    r = [*ROUTES, Route("/files/{pid}/{path:path}", files), Route("/events", events), Mount("/fonts", StaticFiles(directory=FONTS, check_dir=False))]
    if ui and Path(ui).is_dir():
        r.append(Mount("/", StaticFiles(directory=ui, html=True)))
    return Starlette(routes=r, middleware=[Middleware(Guard)])


def tie_children():
    """Helper processes end with the engine, however it ends."""
    if config.IS_WIN:
        import ctypes
        from ctypes import wintypes as w

        class Basic(ctypes.Structure):
            _fields_ = [("a", w.LARGE_INTEGER), ("b", w.LARGE_INTEGER), ("flags", w.DWORD), ("c", ctypes.c_size_t), ("d", ctypes.c_size_t), ("e", w.DWORD), ("f", ctypes.c_size_t), ("g", w.DWORD), ("h", w.DWORD)]

        class Ext(ctypes.Structure):
            _fields_ = [("basic", Basic), ("io", ctypes.c_ulonglong * 6), ("mem", ctypes.c_size_t * 4)]
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateJobObjectW.restype = k.GetCurrentProcess.restype = w.HANDLE
        k.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
        k.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
        job, info = k.CreateJobObjectW(None, None), Ext()
        info.basic.flags = 0x2000  # kill on close; the handle stays open for the life of this process
        k.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
        k.AssignProcessToJobObject(job, k.GetCurrentProcess())
    else:
        import signal

        def stop(*_):
            host.unload(force=True)
            os._exit(0)
        signal.signal(signal.SIGTERM, stop)


def main():
    import socket
    import uvicorn
    tie_children()
    if os.environ.get("DUBSTUDIO_NODE"):
        os.environ["ELECTRON_RUN_AS_NODE"] = "1"  # lets the desktop shell serve as the downloader's script runtime
    psutil.cpu_percent()
    s = socket.socket()
    s.bind(("127.0.0.1", int(os.environ.get("DUBSTUDIO_PORT") or 0)))
    s.listen(128)  # connections queue from this moment, so the window can load as soon as it knows the port
    port = s.getsockname()[1]
    parent = os.environ.get("DUBSTUDIO_PARENT")

    def watch():  # leave with the app, even if it was killed
        while True:
            time.sleep(2)
            if parent and not psutil.pid_exists(int(parent)):
                host.unload(force=True)
                os._exit(0)
    threading.Thread(target=watch, daemon=True).start()
    jobs.start()
    print(json.dumps({"port": port, "token": TOKEN}), flush=True)
    try:
        uvicorn.Server(uvicorn.Config(build(os.environ.get("DUBSTUDIO_UI")), log_level="warning")).run(sockets=[s])
    finally:
        host.unload(force=True)
