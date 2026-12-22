"""SQLite persistence. One connection guarded by a lock; WAL keeps readers fast."""
from __future__ import annotations
import json, re, sqlite3, threading, unicodedata
from .config import DATA, now, uid

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY, name TEXT, kind TEXT, folder TEXT, favorite INT DEFAULT 0,
  created REAL, updated REAL, deleted REAL, status TEXT, thumb TEXT, duration REAL, doc TEXT, rev INT DEFAULT 0);
CREATE TABLE IF NOT EXISTS groups(id TEXT PRIMARY KEY, kind TEXT, name TEXT, color TEXT, created REAL);
CREATE TABLE IF NOT EXISTS members(grp TEXT, project TEXT, PRIMARY KEY(grp, project));
CREATE TABLE IF NOT EXISTS versions(id TEXT PRIMARY KEY, project TEXT, created REAL, label TEXT, auto INT, doc TEXT);
CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, project TEXT, type TEXT, title TEXT, params TEXT, status TEXT,
  stages TEXT, progress REAL DEFAULT 0, eta REAL, detail TEXT, error TEXT, priority INT DEFAULT 0, position REAL,
  scheduled REAL, created REAL, started REAL, finished REAL, active REAL DEFAULT 0, stats TEXT);
CREATE TABLE IF NOT EXISTS voices(id TEXT PRIMARY KEY, name TEXT, kind TEXT, lang TEXT, path TEXT, ref_text TEXT,
  color TEXT, consent TEXT, settings TEXT, created REAL);
CREATE TABLE IF NOT EXISTS glossary(id TEXT PRIMARY KEY, source TEXT, target TEXT, lang TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS pronunciations(id TEXT PRIMARY KEY, word TEXT, say TEXT, lang TEXT);
CREATE TABLE IF NOT EXISTS presets(id TEXT PRIMARY KEY, name TEXT, settings TEXT, created REAL);
CREATE TABLE IF NOT EXISTS timings(id INTEGER PRIMARY KEY, stage TEXT, model TEXT, units REAL, seconds REAL, at REAL);
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5(project UNINDEXED, seg UNINDEXED, lang UNINDEXED, t UNINDEXED, raw UNINDEXED, text);
"""


class DB:
    def __init__(self, path=None):
        self.lock = threading.RLock()
        self.c = sqlite3.connect(str(path or DATA / "studio.db"), check_same_thread=False)
        self.c.row_factory = sqlite3.Row
        self.c.execute("PRAGMA journal_mode=WAL")
        self.c.execute("PRAGMA synchronous=NORMAL")
        self.c.executescript(SCHEMA)
        self.c.commit()

    def q(self, sql, *a) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.c.execute(sql, a).fetchall()]

    def one(self, sql, *a) -> dict | None:
        r = self.q(sql, *a)
        return r[0] if r else None

    def x(self, sql, *a):
        with self.lock:
            self.c.execute(sql, a)
            self.c.commit()

    def insert(self, table, row: dict):
        cols = ",".join(row)
        self.x(f"INSERT OR REPLACE INTO {table}({cols}) VALUES({','.join('?' * len(row))})", *row.values())
        return row

    def get(self, k, default=None):
        r = self.one("SELECT v FROM kv WHERE k=?", k)
        return json.loads(r["v"]) if r else default

    def set(self, k, v):
        self.x("INSERT OR REPLACE INTO kv VALUES(?,?)", k, json.dumps(v, ensure_ascii=False))


db = DB()

_AR = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي", "ـ": None})


def fold(text: str) -> str:
    """Search form: no accents, no Arabic diacritics, unified alef/ya/ta marbuta."""
    t = unicodedata.normalize("NFKD", (text or "").translate(_AR))
    return "".join(ch for ch in t if not unicodedata.combining(ch)).lower().translate(_AR)


def search(query: str, limit=60) -> list[dict]:
    words = re.findall(r"\w+", fold(query))
    if not words:
        return []
    match = " ".join(f'"{w}"*' for w in words)
    return db.q("SELECT s.project, s.seg, s.lang, s.t, s.raw AS text, p.name, p.thumb, p.kind FROM search s "
                "JOIN projects p ON p.id=s.project WHERE search MATCH ? AND p.deleted IS NULL ORDER BY rank LIMIT ?",
                match, limit)
