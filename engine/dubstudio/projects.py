"""Project documents: loading, atomic edits, versions, search index, portable packages."""
from __future__ import annotations
import copy, json, re, shutil, threading, zipfile
from pathlib import Path
from .config import PROJECTS, VOICES, digest, now, uid
from .db import db, fold
from . import settings as S

_lock = threading.RLock()
COLORS = ["#FF5A36", "#3D6BFF", "#FFBE1A", "#1FC98B", "#FF8FC4", "#9B7BFF", "#39C6E8", "#F4EFE4"]
listeners: list = []


def notify(kind, **data):
    for fn in list(listeners):
        fn({"type": kind, **data})


def folder(pid) -> Path:
    return PROJECTS / pid


def work(pid) -> Path:
    p = folder(pid) / "work"
    p.mkdir(parents=True, exist_ok=True)
    return p


def new_doc(**kw) -> dict:
    return {"source": None, "media": {}, "trim": None, "lang": None, "topic": "", "content": None, "quality": None, "speakers": [], "segments": [],
            "tr": {}, "targets": [], "settings": {}, "clips": [], "outputs": [], "consent": {}, "done": {}, **kw}


def create(name, kind, doc) -> str:
    pid = uid("p_")
    folder(pid).mkdir(parents=True, exist_ok=True)
    t = now()
    db.insert("projects", {"id": pid, "name": name, "kind": kind, "folder": None, "favorite": 0, "created": t, "updated": t, "deleted": None,
                           "status": "new", "thumb": None, "duration": doc["media"].get("duration", 0), "doc": json.dumps(doc, ensure_ascii=False), "rev": 1})
    notify("projects")
    return pid


def row(pid) -> dict:
    r = db.one("SELECT * FROM projects WHERE id=?", pid)
    if not r:
        raise KeyError("This project no longer exists.")
    return r


def load(pid) -> dict:
    return json.loads(row(pid)["doc"])


def mutate(pid, fn, quiet=False):
    """The only way a document changes: read, edit and save under one lock."""
    with _lock:
        doc = load(pid)
        result = fn(doc)
        db.x("UPDATE projects SET doc=?, updated=?, duration=?, rev=rev+1 WHERE id=?", json.dumps(doc, ensure_ascii=False), now(),
             doc["media"].get("duration", 0), pid)
    if not quiet:
        notify("project", id=pid)
    return result


def meta(pid, **kw):
    db.x(f"UPDATE projects SET {','.join(k + '=?' for k in kw)} WHERE id=?", *kw.values(), pid)
    notify("projects")
    notify("project", id=pid)


def index(pid):
    """Rebuild the search rows of one project: spoken words and every translation."""
    doc = load(pid)
    rows = [(pid, s["id"], doc.get("lang") or "", s["start"], s["text"], fold(s["text"])) for s in doc["segments"]]
    seg = {s["id"]: s for s in doc["segments"]}
    for lang, t in doc["tr"].items():
        rows += [(pid, i, lang, seg[i]["start"], x["text"], fold(x["text"])) for i, x in t.items() if i in seg]
    rows.append((pid, "", "", 0, row(pid)["name"], fold(row(pid)["name"])))
    with db.lock:
        db.c.execute("DELETE FROM search WHERE project=?", (pid,))
        db.c.executemany("INSERT INTO search VALUES(?,?,?,?,?,?)", rows)
        db.c.commit()


# ---- versions -------------------------------------------------------------
def snapshot(pid, label, auto=True):
    last = db.one("SELECT created, auto, doc FROM versions WHERE project=? ORDER BY created DESC LIMIT 1", pid)
    doc = row(pid)["doc"]
    if last and last["doc"] == doc:
        return
    db.insert("versions", {"id": uid("v_"), "project": pid, "created": now(), "label": label, "auto": int(auto), "doc": doc})
    db.x("DELETE FROM versions WHERE auto=1 AND project=? AND id NOT IN (SELECT id FROM versions WHERE project=? AND auto=1 ORDER BY created DESC LIMIT 40)", pid, pid)


def autosnap(pid, label):
    """At most one automatic version every five minutes while someone is editing."""
    last = db.one("SELECT created FROM versions WHERE project=? ORDER BY created DESC LIMIT 1", pid)
    if not last or now() - last["created"] > 300:
        snapshot(pid, label)


def restore(pid, vid):
    v = db.one("SELECT doc FROM versions WHERE id=? AND project=?", vid, pid)
    if not v:
        raise KeyError("That version no longer exists.")
    snapshot(pid, "Before restoring")
    forget_undo(pid)
    db.x("UPDATE projects SET doc=?, updated=?, rev=rev+1 WHERE id=?", v["doc"], now(), pid)
    index(pid)
    notify("project", id=pid)


# ---- editing operations ----------------------------------------------------
def src_hash(seg) -> str:
    return digest(seg["text"])


def _seg(doc, i):
    for n, s in enumerate(doc["segments"]):
        if s["id"] == i:
            return n, s
    raise KeyError("That phrase no longer exists.")


def _clear_audio(doc, ids, langs=None):
    for lang, t in doc["tr"].items():
        if langs is None or lang in langs:
            for i in ids:
                if i in t:
                    t[i].pop("audio", None)
                    t[i].pop("pace", None)


def op_segment(doc, id, **patch):
    _, s = _seg(doc, id)
    if "text" in patch and patch["text"].strip() != s["text"]:
        s["text"], s["edited"] = patch["text"].strip(), True
        s["flags"] = [f for f in s.get("flags", []) if f != "unclear"]
        s["words"] = _respread(s)
    if "speaker" in patch and patch["speaker"] != s["speaker"]:
        s["speaker"], s["spk_conf"] = patch["speaker"], 1.0
        s["flags"] = [f for f in s.get("flags", []) if f != "speaker"]
        _clear_audio(doc, [id])
    if "start" in patch or "end" in patch:
        a, b = float(patch.get("start", s["start"])), float(patch.get("end", s["end"]))
        if b - a < 0.2 or a < 0:
            raise ValueError("A phrase must last at least 0.2 seconds.")
        s["start"], s["end"] = round(a, 3), round(b, 3)
        s["words"] = _respread(s)
        doc["segments"].sort(key=lambda x: x["start"])
    if "reviewed" in patch:
        s["reviewed"] = bool(patch["reviewed"])


def _respread(s):
    """Spread word timings over the phrase after an edit, by word length."""
    ws = s["text"].split()
    total = sum(len(w) + 1 for w in ws) or 1
    t, out = s["start"], []
    for w in ws:
        d = (s["end"] - s["start"]) * (len(w) + 1) / total
        out.append({"s": round(t, 3), "e": round(t + d, 3), "w": " " + w, "p": 1.0})
        t += d
    return out


def op_split(doc, id, word):
    n, s = _seg(doc, id)
    ws = s["words"]
    if not 0 < word < len(ws):
        raise ValueError("Place the cursor between two words to split a phrase.")
    a, b = ws[:word], ws[word:]
    new = {**copy.deepcopy(s), "id": uid("s"), "start": b[0]["s"], "words": b, "text": "".join(w["w"] for w in b).strip()}
    s.update(end=a[-1]["e"], words=a, text="".join(w["w"] for w in a).strip())
    doc["segments"].insert(n + 1, new)
    for t in doc["tr"].values():
        t.pop(id, None)
    return new["id"]


def op_merge(doc, id):
    n, s = _seg(doc, id)
    if n + 1 >= len(doc["segments"]):
        raise ValueError("There is no next phrase to merge with.")
    b = doc["segments"].pop(n + 1)
    s.update(end=max(s["end"], b["end"]), words=s["words"] + b["words"], text=f"{s['text']} {b['text']}".strip(),
             flags=sorted(set(s.get("flags", [])) | set(b.get("flags", []))))
    for t in doc["tr"].values():
        x, y = t.get(id), t.pop(b["id"], None)
        if x and y:
            x.update(text=f"{x['text']} {y['text']}", src=src_hash(s))
            x.pop("audio", None)
        else:
            t.pop(id, None)


def op_delete(doc, id):
    n, _ = _seg(doc, id)
    doc["segments"].pop(n)
    for t in doc["tr"].values():
        t.pop(id, None)


def op_add(doc, after=None, text="", speaker=None):
    """Add a line to a voiceover script."""
    n = _seg(doc, after)[0] + 1 if after else len(doc["segments"])
    s = {"id": uid("s"), "start": 0, "end": 0, "speaker": speaker or doc["speakers"][0]["id"], "text": text, "words": [], "flags": []}
    doc["segments"].insert(n, s)
    return s["id"]


def op_translation(doc, lang, id, **patch):
    _, s = _seg(doc, id)
    t = doc["tr"].setdefault(lang, {}).setdefault(id, {"text": "", "src": src_hash(s), "flags": []})
    if "text" in patch and patch["text"].strip() != t["text"]:
        t.update(text=patch["text"].strip(), manual=True, src=src_hash(s), flags=[])
        t.pop("audio", None)
        t.pop("pace", None)
    if "offset" in patch:
        t["offset"] = round(float(patch["offset"]), 3)
    if "speed" in patch:
        t["speed"] = float(patch["speed"]) or None
    if "volume" in patch:
        t["volume"] = float(patch["volume"])
    if "reviewed" in patch:
        t["reviewed"] = bool(patch["reviewed"])


def op_retry(doc, lang, ids, what="audio"):
    """Ask for a fresh take (audio) or a fresh translation of specific lines."""
    t = doc["tr"].setdefault(lang, {})
    for i in ids:
        if what == "text":
            t.pop(i, None)
        elif i in t:
            t[i]["seed"] = t[i].get("seed", 0) + 1
            t[i].pop("pace", None)
            t[i].pop("audio", None)


def op_speaker(doc, id, **patch):
    sp = next(s for s in doc["speakers"] if s["id"] == id)
    patch.pop("ref", None)
    sp.update(patch)


def op_speaker_add(doc, name=""):
    n = len(doc["speakers"])
    sp = {"id": uid("k"), "name": name or f"Speaker {n + 1}", "color": COLORS[n % len(COLORS)], "voice": {"mode": "default"}}
    doc["speakers"].append(sp)
    return sp["id"]


def op_speaker_merge(doc, id, into):
    for s in doc["segments"]:
        if s["speaker"] == id:
            s["speaker"] = into
    doc["speakers"] = [s for s in doc["speakers"] if s["id"] != id]


def op_settings(doc, patch):
    doc["settings"] = S.merge(doc["settings"], patch)


def op_targets(doc, targets):
    doc["targets"] = list(dict.fromkeys(targets))


def op_trim(doc, trim):
    if doc["segments"]:
        raise ValueError("Trim before processing. Duplicate the project to work on a different part.")
    doc["trim"] = trim


def op_clip(doc, id, **patch):
    c = next(c for c in doc["clips"] if c["id"] == id)
    c.update(patch)
    if c["end"] - c["start"] < 3:
        raise ValueError("A clip must last at least 3 seconds.")


def op_clip_delete(doc, id):
    doc["clips"] = [c for c in doc["clips"] if c["id"] != id]


def op_consent(doc, kind, granted, who=""):
    """Voice cloning and facial animation are authorised separately."""
    if kind not in ("voice", "face"):
        raise ValueError("Unknown permission")
    doc["consent"][kind] = {"granted": bool(granted), "who": who, "at": now()} if granted else None


def op_replace(doc, find, replace, lang=None):
    n, rx = 0, re.compile(re.escape(find), re.I)
    for s in doc["segments"]:
        if lang:
            t = doc["tr"].get(lang, {}).get(s["id"])
            if t and rx.search(t["text"]):
                op_translation(doc, lang, s["id"], text=rx.sub(lambda _: replace, t["text"]))
                n += 1
        elif rx.search(s["text"]):
            op_segment(doc, s["id"], text=rx.sub(lambda _: replace, s["text"]))
            n += 1
    return n


OPS = {k[3:]: v for k, v in globals().items() if k.startswith("op_")}


_undo: dict[str, list] = {}
_redo: dict[str, list] = {}


def apply(pid, name, args):
    autosnap(pid, "Before edits")
    with _lock:
        before = row(pid)["doc"]
        r = mutate(pid, lambda d: OPS[name](d, **args))
        _undo[pid] = _undo.get(pid, [])[-49:] + [before]
        _redo.pop(pid, None)
    if name in ("segment", "split", "merge", "delete", "translation", "replace", "add"):
        index(pid)
    return r


def step(pid, back=True):
    """Undo or redo the last edit made in this session."""
    a, b = (_undo, _redo) if back else (_redo, _undo)
    with _lock:
        if not a.get(pid):
            return False
        b.setdefault(pid, []).append(row(pid)["doc"])
        db.x("UPDATE projects SET doc=?, updated=?, rev=rev+1 WHERE id=?", a[pid].pop(), now(), pid)
    index(pid)
    notify("project", id=pid)
    return True


def forget_undo(pid):
    """Processing rewrites the document, so older undo steps would throw its results away."""
    _undo.pop(pid, None)
    _redo.pop(pid, None)


# ---- whole-project actions --------------------------------------------------
def duplicate(pid, name=None) -> str:
    r = row(pid)
    doc = json.loads(r["doc"])
    new = create(name or f"{r['name']} copy", r["kind"], doc)
    shutil.copytree(folder(pid), folder(new), dirs_exist_ok=True, ignore=shutil.ignore_patterns("exports", "*.part*"))
    mutate(new, lambda d: d.update(outputs=[]))
    meta(new, status=r["status"], thumb="thumb.jpg" if (folder(new) / "thumb.jpg").exists() else None, folder=r["folder"])
    index(new)
    return new


def source_path(pid, doc) -> Path:
    p = Path(doc["source"]["path"])
    p = p if p.is_absolute() else folder(pid) / p
    if not p.exists():
        raise FileNotFoundError("The original video has moved or been deleted. Put it back, or import it again.")
    return p


def pack(pid, out: Path):
    """One portable file with the media, edits, voices and finished speech."""
    r = row(pid)
    doc = json.loads(r["doc"])
    used = {s["voice"].get("voice_id") for s in doc["speakers"] if s.get("voice")} - {None}
    voices = [v for v in db.q("SELECT * FROM voices") if v["id"] in used]
    tmp = out.with_suffix(".part")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED, allowZip64=True) as z:
        if doc.get("source"):
            src = source_path(pid, doc)
            z.write(src, "files/source" + src.suffix)
            doc["source"]["path"] = "source" + src.suffix
        for f in folder(pid).rglob("*"):
            rel = f.relative_to(folder(pid))
            if f.is_file() and rel.parts[0] != "exports" and ".part" not in f.name and f.name != "source" + f.suffix:
                z.write(f, "files/" + rel.as_posix())
        for v in voices:
            if v["path"]:
                z.write(VOICES / v["path"], "voices/" + v["path"])
        z.writestr("project.json", json.dumps({"format": 1, "name": r["name"], "kind": r["kind"], "status": r["status"], "doc": doc, "voices": voices}, ensure_ascii=False))
    from .config import replace
    replace(tmp, out)


def unpack(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        m = json.loads(z.read("project.json"))
        if m.get("format") != 1:
            raise ValueError("This project was made with a newer version of DubStudio.")
        m["doc"]["outputs"] = []
        pid = create(m["name"], m["kind"], m["doc"])
        for base, prefix in ((folder(pid), "files/"), (VOICES, "voices/")):
            for n in z.namelist():
                if n.startswith(prefix) and not n.endswith("/"):
                    dest = (base / n[len(prefix):]).resolve()
                    if not dest.is_relative_to(base.resolve()):  # never write outside the project
                        continue
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with z.open(n) as a, open(dest, "wb") as b:
                        shutil.copyfileobj(a, b)
        for v in m["voices"]:
            if not db.one("SELECT id FROM voices WHERE id=?", v["id"]):
                db.insert("voices", v)
    meta(pid, status=m["status"], thumb="thumb.jpg" if (folder(pid) / "thumb.jpg").exists() else None)
    index(pid)
    return pid


def purge(pid):
    for t, c in (("projects", "id"), ("versions", "project"), ("jobs", "project"), ("search", "project"), ("members", "project")):
        db.x(f"DELETE FROM {t} WHERE {c}=?", pid)
    shutil.rmtree(folder(pid), ignore_errors=True)
    notify("projects")
