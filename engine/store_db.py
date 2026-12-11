"""Running Lab's local database: one SQLite file on this Mac (engine/data/runninglab.db).

Every device that opens Running Lab from this Mac reads and writes here; browsers keep no copy.
Videos stay as files in engine/data/videos (a database is the wrong place for gigabytes of video);
the analyses table records which video belongs to which analysis.

Tables
  runs              one row per logged session (distance stored in km; the page shows miles)
  form_results      the latest form-check result (id 'gait')
  processing_stats  one row per video analysis: upload/processing speed, video info, metrics
  live_sessions     one row per live cadence session (time, steps, cadence, bounce, lean, speed)
  settings          profile: height, cadence target, live camera view
  analyses          saved analyses: summary, frames (gzip JSON), video file name
  meta              'rev', bumped on every change so open pages know to refresh
"""
import gzip, json, os, sqlite3, threading, time, uuid

LOCK = threading.Lock()
DB_PATH = None
VID_DIR = None
VIDEO_EXTS = ("mp4", "mov", "m4v", "webm")

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, date TEXT, type TEXT, km REAL, minutes REAL,
  hr INTEGER, rpe INTEGER, incline REAL, note TEXT, saved TEXT, extra TEXT);
CREATE TABLE IF NOT EXISTS form_results(id TEXT PRIMARY KEY, saved_at TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS processing_stats(id TEXT PRIMARY KEY, at TEXT, file TEXT, engine TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS live_sessions(id TEXT PRIMARY KEY, at TEXT, seconds INTEGER, steps INTEGER, avg_cadence REAL,
  target INTEGER, on_target_pct INTEGER, bounce_cm REAL, lean_deg REAL, kmh REAL, data TEXT);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS live_replays(id TEXT PRIMARY KEY, frames BLOB, video TEXT);
CREATE TABLE IF NOT EXISTS analyses(aid TEXT PRIMARY KEY, saved TEXT, name TEXT, meta TEXT, frames BLOB, video TEXT);
CREATE INDEX IF NOT EXISTS runs_date ON runs(date);
CREATE INDEX IF NOT EXISTS live_at ON live_sessions(at);
CREATE INDEX IF NOT EXISTS stats_at ON processing_stats(at);
"""
RUN_COLS = ("id", "date", "type", "km", "min", "hr", "rpe", "inc", "note", "saved")


def _con():
    c = sqlite3.connect(DB_PATH, timeout=10)
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA foreign_keys=ON")
    return c


def init(data_dir):
    """Create the database if needed and move any older JSON files into it (once)."""
    global DB_PATH, VID_DIR
    os.makedirs(data_dir, exist_ok=True)
    DB_PATH = os.path.join(data_dir, "runninglab.db")
    VID_DIR = os.path.join(data_dir, "videos")
    os.makedirs(VID_DIR, exist_ok=True)
    with LOCK, _con() as c:
        c.executescript(SCHEMA)
        c.execute("INSERT OR IGNORE INTO meta VALUES('rev','0')")
        if "world" not in [r[1] for r in c.execute("PRAGMA table_info(live_replays)")]:  # 3D body points of a re-tracked replay
            c.execute("ALTER TABLE live_replays ADD COLUMN world BLOB")
    _migrate_files(data_dir)


def _bump(c):
    c.execute("UPDATE meta SET value = CAST(value AS INTEGER) + 1 WHERE key = 'rev'")
    return int(c.execute("SELECT value FROM meta WHERE key = 'rev'").fetchone()[0])


def rev():
    with _con() as c:
        return int(c.execute("SELECT value FROM meta WHERE key = 'rev'").fetchone()[0])


# ---------- documents (the page's view of the data) ----------
SIDE_KEYS = ("strike", "lean", "kmh", "belt", "calibrated", "camErrPct", "gct", "flight", "landings", "directPct")
RUN_KEYS = ("durS", "runS", "avg", "onPct", "target", "steps", "first", "last", "min", "max", "bounce")


def _merge_live(old, new):
    """One session from linked cameras: each device saves its part under the same id; this combines them.
    Each camera's own summary is kept in `cams`; the session's cadence, steps and time come from the camera that
    tracked longest, lean/speed/contact from the side camera, left/right balance from the front or back camera."""
    cams = {x.get("dev"): x for x in (old.get("cams") or []) + (new.get("cams") or []) if isinstance(x, dict)}
    reps = {x.get("dev"): x for x in (old.get("replays") or []) + (new.get("replays") or []) if isinstance(x, dict)}
    out = dict(old)
    out.update({k: v for k, v in new.items() if v is not None})
    C = list(cams.values())
    if C:
        base = max(C, key=lambda x: x.get("runS") or 0)
        for k in RUN_KEYS:
            if base.get(k) is not None:
                out[k] = base[k]
        side = next((x for x in C if x.get("view") == "side"), None)
        other = next((x for x in C if x.get("view") in ("front", "back")), None)
        for k in SIDE_KEYS:
            v = (side or {}).get(k)
            if v is None:
                v = next((x.get(k) for x in C if x.get(k) is not None), None)
            out[k] = v
        bal = (other or {}).get("balL")
        out["balL"] = bal if bal is not None else next((x.get("balL") for x in C if x.get("balL") is not None), None)
        cues = {}
        for x in C:
            for k, v in (x.get("cues") or {}).items():
                cues[k] = max(cues.get(k, 0), v)
        out["cues"] = cues or None
    out["cams"], out["replays"] = C, list(reps.values()) or None
    out["replay"] = bool(reps) or bool(old.get("replay")) or bool(new.get("replay"))
    return out


def _put(c, key, doc):
    kind = doc.get("kind")
    if kind == "live" and doc.get("cams"):  # a part from one of several linked cameras: merge with what is saved
        r = c.execute("SELECT data FROM live_sessions WHERE id = ?", (key,)).fetchone()
        if r and r[0]:
            doc = _merge_live(json.loads(r[0]), doc)
    if kind == "gait":
        c.execute("INSERT OR REPLACE INTO form_results VALUES(?,?,?)", (key, doc.get("savedAt"), json.dumps(doc)))
    elif kind == "stat":
        c.execute("INSERT OR REPLACE INTO processing_stats VALUES(?,?,?,?,?)",
                  (key, doc.get("when"), doc.get("name"), doc.get("engine"), json.dumps(doc)))
    elif kind == "live":
        c.execute("INSERT OR REPLACE INTO live_sessions VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                  (key, doc.get("when"), doc.get("durS"), doc.get("steps"), doc.get("avg"), doc.get("target"), doc.get("onPct"),
                   doc.get("bounce"), doc.get("lean"), doc.get("kmh"), json.dumps(doc)))
    elif kind == "profile":
        c.execute("INSERT OR REPLACE INTO settings VALUES('profile', ?)", (json.dumps(doc),))
    elif doc.get("date"):
        extra = {k: v for k, v in doc.items() if k not in RUN_COLS}
        c.execute("INSERT OR REPLACE INTO runs VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                  (key, doc.get("date"), doc.get("type"), doc.get("km"), doc.get("min"), doc.get("hr"), doc.get("rpe"),
                   doc.get("inc"), doc.get("note"), doc.get("saved"), json.dumps(extra) if extra else None))


def _delete(c, key):
    for t, col in (("runs", "id"), ("form_results", "id"), ("processing_stats", "id"), ("live_sessions", "id")):
        c.execute(f"DELETE FROM {t} WHERE {col} = ?", (key,))
    if key == "profile":
        c.execute("DELETE FROM settings WHERE key = 'profile'")
    if key.startswith("live:"):  # a deleted live session takes its replay and video with it
        p = live_video_path(key)
        if p:
            os.remove(p)
        c.execute("DELETE FROM live_replays WHERE id = ?", (key,))
        for (rid,) in c.execute("SELECT id FROM live_replays WHERE id LIKE ?", (key + "__%",)).fetchall():  # each camera's
            p = live_video_path(rid)
            if p:
                os.remove(p)
            c.execute("DELETE FROM live_replays WHERE id = ?", (rid,))


def write(put, delete):
    with LOCK, _con() as c:
        for k, v in (put or {}).items():
            if isinstance(v, dict):
                _put(c, k, v)
        for k in delete or []:
            _delete(c, k)
        return _bump(c)


def read_all():
    docs = {}
    with _con() as c:
        for row in c.execute("SELECT id,date,type,km,minutes,hr,rpe,incline,note,saved,extra FROM runs"):
            d = dict(zip(RUN_COLS, row[:10]))
            d = {k: v for k, v in d.items() if v is not None or k in ("hr", "rpe")}
            if row[10]:
                d.update(json.loads(row[10]))
            docs[row[0]] = d
        for t in ("form_results", "processing_stats", "live_sessions"):
            for k, data in c.execute(f"SELECT id, data FROM {t}"):
                docs[k] = json.loads(data)
        row = c.execute("SELECT value FROM settings WHERE key = 'profile'").fetchone()
        if row:
            docs["profile"] = json.loads(row[0])
        r = int(c.execute("SELECT value FROM meta WHERE key = 'rev'").fetchone()[0])
    return {"rev": r, "docs": docs}


# ---------- saved analyses ----------
def video_path(aid):
    for ext in VIDEO_EXTS:
        p = os.path.join(VID_DIR, f"{aid}.{ext}")
        if os.path.exists(p):
            return p
    return None


def analyses():
    out = []
    with _con() as c:
        for aid, meta in c.execute("SELECT aid, meta FROM analyses ORDER BY saved DESC"):
            m = json.loads(meta)
            m["hasVideo"] = bool(video_path(aid))
            out.append(m)
    return out


def analysis_frames(aid):
    """The stored analysis as gzip-compressed JSON bytes, or None."""
    with _con() as c:
        row = c.execute("SELECT frames FROM analyses WHERE aid = ?", (aid,)).fetchone()
    return row[0] if row else None


def analysis_add(meta, win, segs):
    aid = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    meta = dict(meta or {}, aid=aid, saved=time.strftime("%Y-%m-%dT%H:%M:%S"))
    blob = gzip.compress(json.dumps({"meta": meta, "win": win, "segs": segs}).encode())
    with LOCK, _con() as c:
        c.execute("INSERT INTO analyses VALUES(?,?,?,?,?,NULL)", (aid, meta["saved"], meta.get("name"), json.dumps(meta), blob))
        _bump(c)
    return aid


def analysis_rescore(aid, gait, issues):
    """New scores for a saved analysis (same frames, e.g. re-scored as slow motion). The plan's form result is
    updated too when it came from this analysis."""
    with LOCK, _con() as c:
        row = c.execute("SELECT meta, frames FROM analyses WHERE aid = ?", (aid,)).fetchone()
        if not row:
            return False
        meta, D = json.loads(row[0]), json.loads(gzip.decompress(row[1]))
        old = (meta.get("gait") or {}).get("savedAt")
        for m in (meta, D["meta"]):
            m["gait"], m["issues"] = gait, issues
        c.execute("UPDATE analyses SET meta = ?, frames = ? WHERE aid = ?", (json.dumps(meta), gzip.compress(json.dumps(D).encode()), aid))
        r = c.execute("SELECT saved_at FROM form_results WHERE id = 'gait'").fetchone()
        if r and old and r[0] == old:
            _put(c, "gait", dict(gait, kind="gait"))
        _bump(c)
    return True


def analysis_exists(aid):
    with _con() as c:
        return c.execute("SELECT 1 FROM analyses WHERE aid = ?", (aid,)).fetchone() is not None


def analysis_set_video(aid, path):
    with LOCK, _con() as c:
        c.execute("UPDATE analyses SET video = ? WHERE aid = ?", (os.path.basename(path), aid))
        _bump(c)


def analysis_delete(aid):
    with LOCK, _con() as c:
        p = video_path(aid)
        if p:
            os.remove(p)
        c.execute("DELETE FROM analyses WHERE aid = ?", (aid,))
        _bump(c)


def prune_videos(keep):
    """Keep only the newest `keep` videos; older analyses keep their results without the video."""
    with LOCK, _con() as c:
        rows = [r[0] for r in c.execute("SELECT aid FROM analyses ORDER BY saved DESC")]
        with_vid = [a for a in rows if video_path(a)]
        for a in with_vid[keep:]:
            os.remove(video_path(a))
            c.execute("UPDATE analyses SET video = NULL WHERE aid = ?", (a,))


# ---------- live session replays: pose track and readings (gzip JSON) here, camera video as a file ----------
def _live_file(sid):
    return "live-" + "".join(ch if ch.isalnum() or ch in "-_." else "-" for ch in sid.removeprefix("live:"))


def live_video_path(sid):
    for ext in VIDEO_EXTS:
        p = os.path.join(VID_DIR, f"{_live_file(sid)}.{ext}")
        if os.path.exists(p):
            return p
    return None


def live_video_dest(sid, ext):
    return os.path.join(VID_DIR, f"{_live_file(sid)}.{ext if ext in VIDEO_EXTS else 'mp4'}")


def replay_put(sid, gz):
    with LOCK, _con() as c:
        c.execute("INSERT INTO live_replays(id, frames) VALUES(?, ?) ON CONFLICT(id) DO UPDATE SET frames = excluded.frames",
                  (sid, gz))


def replay_get(sid):
    with _con() as c:
        r = c.execute("SELECT frames FROM live_replays WHERE id = ?", (sid,)).fetchone()
    return bytes(r[0]) if r and r[0] else None


def replay_world_put(sid, gz):
    with LOCK, _con() as c:
        c.execute("UPDATE live_replays SET world = ? WHERE id = ?", (gz, sid))


def replay_world_get(sid):
    with _con() as c:
        r = c.execute("SELECT world FROM live_replays WHERE id = ?", (sid,)).fetchone()
    return bytes(r[0]) if r and r[0] else None


def replay_set_video(sid, path):
    with LOCK, _con() as c:
        c.execute("INSERT INTO live_replays(id, video) VALUES(?, ?) ON CONFLICT(id) DO UPDATE SET video = excluded.video",
                  (sid, os.path.basename(path)))


def prune_live_videos(keep):
    """Keep the newest `keep` live-session videos; older replays keep their skeleton and readings."""
    with LOCK, _con() as c:
        ids = [r[0] for r in c.execute("SELECT id FROM live_replays ORDER BY id DESC")]
        with_vid = [s for s in ids if live_video_path(s)]
        for s in with_vid[keep:]:
            os.remove(live_video_path(s))
            c.execute("UPDATE live_replays SET video = NULL WHERE id = ?", (s,))


# ---------- one-time move from the older JSON files ----------
def _migrate_files(data_dir):
    store_f = os.path.join(data_dir, "store.json")
    if os.path.exists(store_f):
        try:
            with open(store_f) as f:
                st = json.load(f)
            write(st.get("docs") or {}, [])
            os.replace(store_f, store_f + ".moved-to-db")
            print("  Moved store.json into the database")
        except Exception as e:
            print("  Could not move store.json:", e)
    idx_f, an_dir = os.path.join(data_dir, "analyses.json"), os.path.join(data_dir, "analyses")
    if os.path.exists(idx_f):
        try:
            with open(idx_f) as f:
                idx = json.load(f)
            with LOCK, _con() as c:
                for m in idx:
                    p = os.path.join(an_dir, m["aid"] + ".json.gz")
                    if not os.path.exists(p):
                        continue
                    with open(p, "rb") as f:
                        blob = f.read()
                    vp = video_path(m["aid"])
                    c.execute("INSERT OR REPLACE INTO analyses VALUES(?,?,?,?,?,?)",
                              (m["aid"], m.get("saved"), m.get("name"), json.dumps(m), blob, os.path.basename(vp) if vp else None))
                _bump(c)
            os.replace(idx_f, idx_f + ".moved-to-db")
            if os.path.isdir(an_dir):
                os.replace(an_dir, an_dir + ".moved-to-db")
            print(f"  Moved {len(idx)} saved analyses into the database")
        except Exception as e:
            print("  Could not move saved analyses:", e)
