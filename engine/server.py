"""Running Lab local server.

Serves the app folder and, when MediaPipe is installed in engine/.venv, offers an optional
"Mac engine": the page uploads the video to THIS Mac (never to the internet) and the pose
tracking runs on all CPU cores with native code, which is much faster than in the browser.

Endpoints
  GET  /api/health   -> {"ok": true, "cores": n}
  POST /api/upload   body = the video file  -> {"id": "...", "w": .., "h": .., "fps": .., "dur": ..}
  POST /api/analyse  {"id", "segs": [[a, b], ...], "crop": {x,y,w,h} | null}
                     -> streamed lines of JSON: {"done": s, "total": s} ... then {"segs": [[{t, lm}, ...], ...]}
"""
import base64, gzip, urllib.parse, ipaddress, json, os, shutil, ssl, subprocess, sys, threading, time, uuid
from concurrent.futures import ProcessPoolExecutor, as_completed
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import multiprocessing as mp

ROOT = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(os.path.dirname(ROOT), "app")
CACHE = os.path.join(ROOT, "cache")
MODEL = os.path.join(ROOT, "pose_landmarker_full.task")
MAX_UPLOAD = 6 * 1024 ** 3  # 6 GB
# Shared data, so the phone and the Mac see the same log, results and saved analyses
DATA = os.path.join(ROOT, "data")
VID_DIR = os.path.join(DATA, "videos")
try:
    with open(os.path.join(os.path.dirname(ROOT), "VERSION")) as _f:
        VERSION = _f.read().strip()
except OSError:
    VERSION = "unknown"
KEEP_LIVE_VIDEOS = int(os.environ.get("KEEP_LIVE_VIDEOS") or 20)  # live-session replay videos kept
AUTO_RETRACK = os.environ.get("AUTO_RETRACK", "1") != "0"  # exact skeleton after each live session (AUTO_RETRACK=0 to turn off)
KEEP_VIDEOS = int(os.environ.get("KEEP_VIDEOS") or 5)  # videos take space: keep the newest few
sys.path.insert(0, ROOT)
import store_db  # noqa: E402  SQLite database in engine/data/runninglab.db
LOCK = threading.Lock()


HTTPS_PORT = int(os.environ.get("HTTPS_PORT") or 8767)
HTTPS_ON, LAN_IPS = False, []
LIVE_GROUP = {}  # linked cameras: {"id", "startAt" (ms), "stop", "by", "_at"}; memory only
LIVE_FRAMES = {}  # device id -> (jpeg bytes, time): newest camera frame only, memory only, never saved
LIVE_NOW = {}  # device id -> latest live readings from a page running live cadence (kept in memory only)
LIVE_LOCK = threading.Lock()


def _lan_ips():
    ips = set()
    for ifc in ("en0", "en1", "en2"):
        try:
            ip = subprocess.run(["ipconfig", "getifaddr", ifc], capture_output=True, text=True, timeout=2).stdout.strip()
            if ip:
                ips.add(ip)
        except Exception:
            pass
    return sorted(ips)


def _tls_context():
    """A self-made certificate for this Mac's addresses, so phones can use the camera (browsers only allow it
    on https). Made with openssl the first time, and again when the Mac's Wi-Fi address changes. Phones show a
    one-time warning because no public authority signed it."""
    d = os.path.join(DATA, "tls")
    os.makedirs(d, exist_ok=True)
    crt, key, ipf = (os.path.join(d, n) for n in ("cert.pem", "key.pem", "ips.txt"))
    ips = _lan_ips()
    want = ",".join(ips)
    have = open(ipf).read().strip() if os.path.exists(ipf) else None
    if not (os.path.exists(crt) and os.path.exists(key)) or have != want:
        san = ",".join(["DNS:localhost", "IP:127.0.0.1"] + [f"IP:{i}" for i in ips])
        for exe in (shutil.which("openssl"), "/usr/bin/openssl"):
            if not exe:
                continue
            r = subprocess.run([exe, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "825", "-keyout", key,
                                "-out", crt, "-subj", "/CN=Running Lab on this Mac", "-addext", f"subjectAltName={san}",
                                "-addext", "extendedKeyUsage=serverAuth"], capture_output=True, text=True)
            if r.returncode == 0:
                break
        else:
            return None, ips
        os.chmod(key, 0o600)
        with open(ipf, "w") as f:
            f.write(want)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(crt, key)
    return ctx, ips


def _clean_id(s):
    return "".join(ch for ch in str(s or "") if ch.isalnum() or ch in "-_:.")[:80]


GRID = 1 / 30

# ---------------------------------------------------------------- worker processes
_opts = None
_img_opts = None
_gpu = True


def _init(counter=None, gpu_procs=3, gpu_ok=None, ready=None):
    """The first gpu_procs worker processes use the GPU (Metal), the rest the CPU: more than 3 processes
    on the GPU slows it down, but extra CPU processes add throughput alongside it."""
    global _opts, _img_opts, _gpu
    from mediapipe.tasks.python import BaseOptions, vision
    import numpy as np, mediapipe as mpipe
    idx = 0
    if counter is not None:
        with counter.get_lock():
            idx = counter.value
            counter.value += 1
    order = (BaseOptions.Delegate.GPU, BaseOptions.Delegate.CPU) if idx < gpu_procs else (BaseOptions.Delegate.CPU,)
    for dele in order:
        try:
            o = vision.PoseLandmarkerOptions(base_options=BaseOptions(model_asset_path=MODEL, delegate=dele),
                                             running_mode=vision.RunningMode.VIDEO, num_poses=1)
            lm = vision.PoseLandmarker.create_from_options(o)
            _gpu = dele == BaseOptions.Delegate.GPU
            fmt = mpipe.ImageFormat.SRGBA if _gpu else mpipe.ImageFormat.SRGB
            lm.detect_for_video(mpipe.Image(image_format=fmt, data=np.zeros((64, 64, 4 if _gpu else 3), np.uint8)), 0)
            lm.close()
            _opts = o
            _img_opts = vision.PoseLandmarkerOptions(base_options=o.base_options, running_mode=vision.RunningMode.IMAGE, num_poses=1)
            for v, inc in ((gpu_ok, _gpu), (ready, True)):
                if v is not None and inc:
                    with v.get_lock():
                        v.value += 1
            return
        except Exception:
            continue
    raise RuntimeError("pose model failed to start")


def _delegate(_=0):
    time.sleep(0.3)  # hold each worker briefly so every process in the pool gets started and reports
    return "GPU" if _gpu else "CPU"


def _open(path):
    """Open a video upright. Phones store portrait video sideways with a rotation flag; this OpenCV build
    does not apply that flag by default, which put every landmark 90 degrees off. Returns (cap, W, H)
    with W x H the upright size, matching what the browser shows and how the page sends the crop."""
    import cv2
    cap = cv2.VideoCapture(path)
    cap.set(cv2.CAP_PROP_ORIENTATION_AUTO, 1)
    W, H = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))  # upright once auto is on
    return cap, W, H


def _job(path, a, b, crop, q=None, adaptive=True, every=False):
    """Decode [a, b) of the video and find the pose on one frame per 1/30 s, or with every=True on every frame
    the video has (60 fps phone video included), so the skeleton drawn in slow playback is always the pose
    found on the very frame on screen, never one filled in between.
    Each frame is detected on its own (IMAGE mode), like the browser does. VIDEO mode is faster but smooths
    landmarks over time, which lags the fast foot movement at landing and shifts foot-strike and overstride."""
    import cv2, mediapipe as mpipe
    from mediapipe.tasks.python import vision
    lmk = vision.PoseLandmarker.create_from_options(_img_opts)
    fmt, conv = (mpipe.ImageFormat.SRGBA, cv2.COLOR_BGR2RGBA) if _gpu else (mpipe.ImageFormat.SRGB, cv2.COLOR_BGR2RGB)
    cap, W, H = _open(path)
    cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, a - 0.2) * 1000)
    c = crop or {"x": 0, "y": 0, "w": W, "h": H}
    x0, y0 = max(0, int(c["x"])), max(0, int(c["y"]))
    x1, y1 = min(W, int(c["x"] + c["w"])), min(H, int(c["y"] + c["h"]))
    cw, ch = x1 - x0, y1 - y0
    sc = min(1.0, (640 if crop else 960) / max(cw, ch))
    out, last_slot, last_t = [], -1, -1.0
    # adaptive sampling (as in the browser): detect every 2nd frame, but every frame while a foot is
    # moving down near where it last touched the ground, so landings are always measured on real frames.
    # The page fills the skipped frames in between.
    dense, ground, prev_y, asp = True, ([], []), [None, None], W / max(1, H)
    while True:
        ok = cap.grab()
        if not ok:
            break
        t = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
        if t >= b:
            break
        if t < a - 1e-4:
            continue
        slot = round((t - a) / GRID)
        if every:
            pass
        elif slot <= last_slot:
            if t - last_t >= GRID * .75:
                slot = last_slot + 1
            else:
                continue
        last_slot, last_t = slot, t
        if not every and adaptive and slot % 2 == 1 and not dense:
            continue
        ok, fr = cap.retrieve()
        if not ok:
            continue
        fr = fr[y0:y1, x0:x1]
        if sc < 1:
            fr = cv2.resize(fr, (round(cw * sc), round(ch * sc)), interpolation=cv2.INTER_AREA)
        img = mpipe.Image(image_format=fmt, data=cv2.cvtColor(fr, conv))
        r = lmk.detect(img)
        lm = wl = None
        if r.pose_landmarks:
            lm = [[round((x0 + p.x * cw) / W, 5), round((y0 + p.y * ch) / H, 5), round(p.z, 5), round(p.visibility, 3)]
                  for p in r.pose_landmarks[0]]
        if r.pose_world_landmarks:  # body points in metres around the hips, for the 3D view
            wl = [[round(p.x, 3), round(p.y, 3), round(p.z, 3)] for p in r.pose_world_landmarks[0]]
        out.append({"t": round(t, 4), "lm": lm, "w": wl})
        if lm:
            dense = False
            for i, (hp, an) in enumerate(((23, 27), (24, 28))):
                leg = ((lm[hp][0] - lm[an][0]) * asp) ** 2 + (lm[hp][1] - lm[an][1]) ** 2
                leg = leg ** .5
                y, g = lm[an][1], ground[i]
                g.append(y)
                if len(g) > 45:
                    g.pop(0)
                vy = 1 if prev_y[i] is None else y - prev_y[i]
                prev_y[i] = y
                if vy >= 0 and y > max(g) - .2 * leg:
                    dense = True
        else:
            dense = True
        if q is not None and len(out) % 15 == 0:
            q.put((a, t - a))  # how far this piece has got, for the progress bar
    cap.release()
    lmk.close()
    return out


def _scan_job(path, times, q=None):
    """One pose per sample time, for finding where the steady running is.
    Samples are a second or more apart, so each is detected on its own (IMAGE mode), not tracked."""
    import cv2, mediapipe as mpipe
    from mediapipe.tasks.python import vision
    lmk = vision.PoseLandmarker.create_from_options(_img_opts)
    fmt, conv = (mpipe.ImageFormat.SRGBA, cv2.COLOR_BGR2RGBA) if _gpu else (mpipe.ImageFormat.SRGB, cv2.COLOR_BGR2RGB)
    cap, _, _ = _open(path)
    out = []
    for t in times:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, fr = cap.read()
        lm = None
        if ok:
            h, w = fr.shape[:2]
            sc = min(1.0, 640 / max(w, h))
            if sc < 1:
                fr = cv2.resize(fr, (round(w * sc), round(h * sc)), interpolation=cv2.INTER_AREA)
            r = lmk.detect(mpipe.Image(image_format=fmt, data=cv2.cvtColor(fr, conv)))
            if r.pose_landmarks:
                lm = [[round(p.x, 4), round(p.y, 4), 0, round(p.visibility, 3)] for p in r.pose_landmarks[0]]
        out.append({"t": t, "lm": lm})
        if q is not None:
            q.put(1)
    cap.release()
    lmk.close()
    return out


# ---------------------------------------------------------------- server
POOL = None
MANAGER = None
GPU_PROCS = int(os.environ.get("ENGINE_GPU_PROCS") or 3)
CPU_PROCS = int(os.environ.get("ENGINE_CPU_PROCS") or 2)
NPROC = GPU_PROCS + CPU_PROCS
ENGINE = False


def _ensure_model():
    if os.path.exists(MODEL):
        return
    with open(os.path.join(APP, "mp", "pose_model_full.txt")) as f:
        data = base64.b64decode(f.read().strip())
    with open(MODEL, "wb") as f:
        f.write(data)


class Handler(SimpleHTTPRequestHandler):
    # HTTP/1.1 keep-alive and byte ranges: phone browsers (Safari in particular) will not play or seek
    # an MP4 unless the server answers "Range: bytes=..." requests with 206 Partial Content.
    protocol_version = "HTTP/1.1"

    def __init__(self, *a, **k):
        super().__init__(*a, directory=APP, **k)

    def send_head(self):
        rng = self.headers.get("Range")
        over = getattr(self, "_file_override", None)
        path = over or self.translate_path(self.path)
        if over and not (rng and rng.startswith("bytes=")):
            f = open(path, "rb")
            self.send_response(200)
            self.send_header("Content-Type", self.guess_type(path))
            self.send_header("Content-Length", str(os.path.getsize(path)))
            self.end_headers()
            return f
        if not rng or not rng.startswith("bytes=") or os.path.isdir(path) or not os.path.isfile(path):
            return super().send_head()
        size = os.path.getsize(path)
        try:
            first, _, last = rng[6:].split(",")[0].strip().partition("-")
            if first:
                start, end = int(first), (int(last) if last else size - 1)
            else:  # suffix range: the last N bytes
                start, end = max(0, size - int(last)), size - 1
        except ValueError:
            return super().send_head()
        if start >= size or start > end:
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{size}")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return None
        end = min(end, size - 1)
        f = open(path, "rb")
        f.seek(start)
        self.send_response(206)
        self.send_header("Content-Type", self.guess_type(path))
        self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Last-Modified", self.date_time_string(int(os.path.getmtime(path))))
        self.end_headers()
        self._range_left = end - start + 1
        return f

    def copyfile(self, source, outputfile):
        left = getattr(self, "_range_left", None)
        if left is None:
            return super().copyfile(source, outputfile)
        self._range_left = None
        while left > 0:
            buf = source.read(min(left, 1 << 20))
            if not buf:
                break
            outputfile.write(buf)
            left -= len(buf)

    def end_headers(self):
        if self.command in ("GET", "HEAD") and not self.path.startswith("/api/"):
            self.send_header("Accept-Ranges", "bytes")
            p = self.path.split("?")[0]
            if p.endswith((".html", ".js", ".mjs", ".css", "/")):
                # the page and its scripts: always check for a newer copy, so updates show on the next load
                self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def log_message(self, fmt, *args):
        if args and "/api/" in str(args[0]):
            sys.stderr.write("  " + (fmt % args) + "\n")

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _private_ok(self):
        """The data API answers only this Mac and devices on the home network, never the internet."""
        try:
            ip = ipaddress.ip_address(self.client_address[0])
            return ip.is_private or ip.is_loopback or ip.is_link_local
        except ValueError:
            return False

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b""
        if self.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
        return raw

    def do_GET(self):
        if self.path.startswith("/api/health"):
            return self._json({"ok": bool(ENGINE), "procs": NPROC, "delegate": ENGINE or None, "store": True, "version": VERSION,
                               "httpsPort": HTTPS_PORT if HTTPS_ON else None, "ips": LAN_IPS})
        if self.path.startswith("/api/") and not self._private_ok():
            return self._json({"error": "forbidden"}, 403)
        if self.path.startswith("/api/live/frame/"):
            dev = _clean_id(self.path.split("/api/live/frame/", 1)[1].split("?")[0])
            with LIVE_LOCK:
                fr = LIVE_FRAMES.get(dev)
            if not fr or time.time() - fr[1] > 8:
                self.send_response(204)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(fr[0])))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(fr[0])
            return
        if self.path.startswith("/api/live/group"):  # linked cameras: shared start/stop plus the other feeds
            now = time.time()
            with LIVE_LOCK:
                # a group lasts as long as the run (forgotten 2 min after its stop, or after 12 h if never stopped)
                if LIVE_GROUP and now - LIVE_GROUP["_at"] > (120 if LIVE_GROUP.get("stop") else 12 * 3600):
                    LIVE_GROUP.clear()
                feeds = [dict(v, age=round(now - v["_at"], 2)) for v in LIVE_NOW.values() if now - v["_at"] <= 8]
                grp = {k: v for k, v in LIVE_GROUP.items() if k != "_at"} or None
            return self._json({"now": int(now * 1000), "group": grp, "feeds": feeds})
        if self.path.startswith("/api/live/now"):
            now = time.time()
            with LIVE_LOCK:
                for k in [k for k, v in LIVE_NOW.items() if now - v["_at"] > 8]:
                    del LIVE_NOW[k]
                    LIVE_FRAMES.pop(k, None)
                feeds = [dict(v, age=round(now - v["_at"], 2)) for v in LIVE_NOW.values()]
            return self._json(feeds)
        if self.path.startswith("/api/store/rev"):
            return self._json({"rev": store_db.rev()})
        if self.path.startswith("/api/store"):
            return self._json(store_db.read_all())
        if self.path.startswith("/api/analyses"):
            return self._json(store_db.analyses())
        if self.path.startswith("/api/analysis/"):
            aid = _clean_id(self.path.split("/")[3].split("?")[0])
            body = aid and store_db.analysis_frames(aid)
            if not body:
                return self._json({"error": "not found"}, 404)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path.startswith("/api/live/replay/"):  # GET /api/live/replay/<session id>[/video]
            rest = urllib.parse.unquote(self.path.split("/api/live/replay/", 1)[1].split("?")[0])
            if rest.endswith("/world"):  # 3D body points of a re-tracked replay (gzip JSON)
                gz = store_db.replay_world_get(_clean_id(rest[:-6]))
                if not gz:
                    return self._json({"error": "not found"}, 404)
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Encoding", "gzip")
                self.send_header("Content-Length", str(len(gz)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(gz)
                return
            want_video = rest.endswith("/video")
            sid = _clean_id(rest[:-6] if want_video else rest)
            if want_video:
                p = sid and store_db.live_video_path(sid)
                if not p:
                    return self._json({"error": "not found"}, 404)
                self._file_override = p
                f = self.send_head()
                self._file_override = None
                if f:
                    try:
                        self.copyfile(f, self.wfile)
                    finally:
                        f.close()
                return
            gz = sid and store_db.replay_get(sid)
            if not gz:
                return self._json({"error": "not found"}, 404)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(gz)))
            self.send_header("X-Has-Video", "1" if store_db.live_video_path(sid) else "0")
            self.send_header("X-Has-3D", "1" if store_db.replay_world_get(sid) else "0")
            with RETRACK_LOCK:
                st = RETRACK.get(sid)
            if st and not ("ok" in st or "error" in st):
                self.send_header("X-Retracking", "%s/%s" % (st.get("done", 0), st.get("total", 0)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(gz)
            return
        if self.path.startswith("/api/video/"):
            aid = _clean_id(self.path.split("/")[3].split("?")[0])
            p = aid and store_db.video_path(aid)
            if not p:
                return self._json({"error": "not found"}, 404)
            self._file_override = p
            f = self.send_head()
            self._file_override = None
            if f:
                try:
                    self.copyfile(f, self.wfile)
                finally:
                    f.close()
            return
        return super().do_GET()

    def do_POST(self):
        if self.path.startswith("/api/") and not self._private_ok():
            return self._json({"error": "forbidden"}, 403)
        if self.path.startswith("/api/live/replay/"):  # POST replay data (JSON, may be gzip) or /video (raw bytes)
            rest = urllib.parse.unquote(self.path.split("/api/live/replay/", 1)[1].split("?")[0])
            if rest.endswith("/retrack"):
                return self._retrack(_clean_id(rest[:-8]))
            is_video = rest.endswith("/video")
            sid = _clean_id(rest[:-6] if is_video else rest)
            if not sid.startswith("live:"):
                return self._json({"error": "bad id"}, 400)
            if not is_video:
                raw = self._body()
                json.loads(raw)  # must be valid JSON
                store_db.replay_put(sid, gzip.compress(raw, 6))
                return self._json({"ok": True})
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0 or n > MAX_UPLOAD:
                return self._json({"error": "bad size"}, 413)
            ext = _clean_id(self.headers.get("X-Ext") or "mp4").lower()
            dst = store_db.live_video_dest(sid, ext)
            with open(dst + ".part", "wb") as f:
                left = n
                while left > 0:
                    chunk = self.rfile.read(min(left, 4 << 20))
                    if not chunk:
                        break
                    f.write(chunk)
                    left -= len(chunk)
            if left > 0:
                os.remove(dst + ".part")
                return self._json({"error": "incomplete"}, 400)
            os.replace(dst + ".part", dst)
            store_db.replay_set_video(sid, dst)
            store_db.prune_live_videos(KEEP_LIVE_VIDEOS)
            if POOL is not None and AUTO_RETRACK:
                retrack_start(sid, auto=True)  # exact skeleton straight after each live session, in the background
            return self._json({"ok": True, "retrack": POOL is not None and AUTO_RETRACK})
        if self.path.startswith("/api/live/frame/"):  # newest small camera frame from a page running live cadence
            dev = _clean_id(self.path.split("/api/live/frame/", 1)[1].split("?")[0])
            n = int(self.headers.get("Content-Length") or 0)
            if not dev or n <= 0 or n > 600_000:
                return self._json({"error": "bad frame"}, 400)
            data = self.rfile.read(n)
            with LIVE_LOCK:
                LIVE_FRAMES[dev] = (data, time.time())
            return self._json({"ok": True})
        if self.path.startswith("/api/live/group"):
            req = json.loads(self._body() or b"{}")
            act, gid = req.get("act"), _clean_id(req.get("id"))
            now = time.time()
            with LIVE_LOCK:
                if act == "start" and gid:
                    wait = min(max(float(req.get("wait") or 0), 2.0), 30.0)  # at least 2 s so every device can join
                    LIVE_GROUP.clear()
                    LIVE_GROUP.update(id=gid, startAt=int((now + wait) * 1000), stop=False, by=_clean_id(req.get("by")), _at=now)
                elif act == "cancel" and gid and LIVE_GROUP.get("id") == gid:
                    LIVE_GROUP.update(stop=True, cancel=True, _at=now)
                elif act == "stop":  # one camera stopping ends the run for every linked camera, even one that joined late
                    if LIVE_GROUP.get("id") != gid:
                        LIVE_GROUP.clear()
                        LIVE_GROUP.update(id=gid or "stop", startAt=0)
                    LIVE_GROUP.update(stop=True, cancel=False, stopAt=int(now * 1000), by=_clean_id(req.get("by")), _at=now)
                grp = {k: v for k, v in LIVE_GROUP.items() if k != "_at"} or None
            return self._json({"now": int(now * 1000), "group": grp})
        if self.path.startswith("/api/live/now"):  # a page running live cadence shares its readings
            req = json.loads(self._body() or b"{}")
            dev = _clean_id(req.get("id"))
            if dev:
                with LIVE_LOCK:
                    if req.get("end"):
                        LIVE_NOW.pop(dev, None)
                        LIVE_FRAMES.pop(dev, None)
                    else:
                        cur = LIVE_NOW.get(dev, {})
                        cur.update(req)
                        cur["_at"] = time.time()
                        LIVE_NOW[dev] = cur
            return self._json({"ok": True})
        if self.path.startswith("/api/store"):
            return self._store_write()
        if self.path.startswith("/api/analysis"):
            return self._analysis_write()
        if not ENGINE:
            return self._json({"error": "engine not installed"}, 503)
        if self.path.startswith("/api/upload"):
            return self._upload()
        if self.path.startswith("/api/analyse"):
            return self._analyse()
        if self.path.startswith("/api/scan"):
            return self._scan()
        self._json({"error": "not found"}, 404)

    def _store_write(self):
        """{put: {id: doc}, del: [id]} -> {rev}. Each change bumps rev so other devices notice it."""
        req = json.loads(self._body() or b"{}")
        put = {_clean_id(k): v for k, v in (req.get("put") or {}).items()}
        r = store_db.write(put, [_clean_id(k) for k in req.get("del") or []])
        self._json({"rev": r})

    def _analysis_write(self):
        parts = self.path.split("?")[0].strip("/").split("/")  # api/analysis[/aid/(video|delete)]
        if len(parts) == 2:  # save a new analysis: frames + meta, and link the video if it is already here
            req = json.loads(self._body() or b"{}")
            meta = req.get("meta") or {}
            aid = store_db.analysis_add(meta, req.get("win"), req.get("segs"))
            up = _clean_id(req.get("video_id"))
            src = up and os.path.join(CACHE, up + ".mp4")
            if src and os.path.exists(src):
                ext = (meta.get("ext") or "mp4").lower()
                dst = os.path.join(VID_DIR, f"{aid}.{ext if ext in store_db.VIDEO_EXTS else 'mp4'}")
                try:
                    os.link(src, dst)  # same file, no extra disk space
                except OSError:
                    shutil.copyfile(src, dst)
                store_db.analysis_set_video(aid, dst)
            store_db.prune_videos(KEEP_VIDEOS)
            return self._json({"aid": aid, "hasVideo": bool(store_db.video_path(aid))})
        aid = _clean_id(parts[2]) if len(parts) > 2 else ""
        if not aid or not store_db.analysis_exists(aid):
            return self._json({"error": "not found"}, 404)
        if len(parts) == 4 and parts[3] == "video":  # the page sends the video when the Mac does not have it yet
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0 or n > MAX_UPLOAD:
                return self._json({"error": "bad size"}, 413)
            ext = _clean_id(self.headers.get("X-Ext") or "mp4").lower()
            dst = os.path.join(VID_DIR, f"{aid}.{ext if ext in store_db.VIDEO_EXTS else 'mp4'}")
            with open(dst + ".part", "wb") as f:
                left = n
                while left > 0:
                    chunk = self.rfile.read(min(left, 4 << 20))
                    if not chunk:
                        break
                    f.write(chunk)
                    left -= len(chunk)
            os.replace(dst + ".part", dst)
            store_db.analysis_set_video(aid, dst)
            store_db.prune_videos(KEEP_VIDEOS)
            return self._json({"aid": aid, "hasVideo": bool(store_db.video_path(aid))})
        if len(parts) == 4 and parts[3] == "rescore":  # {gait, issues}: new scores from the same frames
            req = json.loads(self._body() or b"{}")
            if not isinstance(req.get("gait"), dict):
                return self._json({"error": "bad request"}, 400)
            store_db.analysis_rescore(aid, req["gait"], [str(k) for k in req.get("issues") or []])
            return self._json({"ok": True})
        if len(parts) == 4 and parts[3] == "delete":
            store_db.analysis_delete(aid)
            return self._json({"ok": True})
        return self._json({"error": "not found"}, 404)

    def _upload(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0 or n > MAX_UPLOAD:
            return self._json({"error": "bad size"}, 413)
        # keep only the newest upload on disk
        shutil.rmtree(CACHE, ignore_errors=True)
        os.makedirs(CACHE, exist_ok=True)
        vid = uuid.uuid4().hex
        path = os.path.join(CACHE, vid + ".mp4")
        with open(path, "wb") as f:
            left = n
            while left > 0:
                chunk = self.rfile.read(min(left, 4 << 20))
                if not chunk:
                    break
                f.write(chunk)
                left -= len(chunk)
        import cv2
        cap, W, H = _open(path)
        info = {"id": vid, "w": W, "h": H,
                "fps": cap.get(cv2.CAP_PROP_FPS), "frames": int(cap.get(cv2.CAP_PROP_FRAME_COUNT))}
        cap.release()
        self._json(info)

    def _scan(self):
        req = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        vid = "".join(ch for ch in str(req.get("id", "")) if ch.isalnum())
        path = os.path.join(CACHE, vid + ".mp4")
        if not vid or not os.path.exists(path):
            return self._json({"error": "upload missing"}, 404)
        times = [float(t) for t in req.get("times") or []][:2000]
        n = max(1, min(NPROC, len(times)))
        groups = [times[i * len(times) // n:(i + 1) * len(times) // n] for i in range(n)]
        self._stream_start()
        t0, q = time.time(), MANAGER.Queue()
        futs = [POOL.submit(_scan_job, path, g, q) for g in groups]
        done = 0
        try:
            while not all(f.done() for f in futs):
                done += self._drain(q)
                self._line({"done": done, "total": len(times)})
                time.sleep(0.25)
            res = [r for f in futs for r in f.result()]
            self._line({"pts": res, "secs": round(time.time() - t0, 2)})
        except (BrokenPipeError, ConnectionResetError):
            for f in futs:
                f.cancel()
        except Exception as e:
            self._line({"error": str(e)}, quiet=True)
        self.close_connection = True

    def _stream_start(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()

    def _line(self, obj, quiet=False):
        try:
            self.wfile.write((json.dumps(obj) + "\n").encode())
            self.wfile.flush()
        except Exception:
            if not quiet:
                raise

    @staticmethod
    def _drain(q, prog=None):
        n = 0
        while True:
            try:
                m = q.get_nowait()
            except Exception:
                return n
            if prog is None:
                n += m
            else:
                prog[m[0]] = max(prog.get(m[0], 0), m[1])

    def _analyse(self):
        req = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        vid = "".join(ch for ch in str(req.get("id", "")) if ch.isalnum())
        path = os.path.join(CACHE, vid + ".mp4")
        if not vid or not os.path.exists(path):
            return self._json({"error": "upload missing"}, 404)
        segs, crop = req.get("segs") or [], req.get("crop")
        total = sum(b - a for a, b in segs)
        piece = max(4.0, total / (NPROC * 3))
        jobs = []
        for si, (a, b) in enumerate(segs):
            n = max(1, round((b - a) / piece))
            for k in range(n):
                jobs.append((si, a + (b - a) * k / n, a + (b - a) * (k + 1) / n))
        self._stream_start()
        t0, out, q, prog = time.time(), [[] for _ in segs], MANAGER.Queue(), {}
        adaptive, every = bool(req.get("adaptive", True)), bool(req.get("every", False))
        futs = {POOL.submit(_job, path, a, b, crop, q, adaptive, every): (si, a, b) for si, a, b in jobs}
        try:
            while not all(f.done() for f in futs):
                self._drain(q, prog)
                for f, (si, a, b) in futs.items():
                    if f.done():
                        prog[a] = b - a
                self._line({"done": round(sum(prog.values()), 2), "total": round(total, 2)})
                time.sleep(0.25)
            for f, (si, a, b) in futs.items():
                out[si].extend(f.result())
            for o in out:
                o.sort(key=lambda r: r["t"])
            self._line({"done": round(total, 2), "total": round(total, 2)})
            self._line({"segs": out, "secs": round(time.time() - t0, 2)})
        except (BrokenPipeError, ConnectionResetError):
            for f in futs:
                f.cancel()
        except Exception as e:  # report instead of hanging the page
            self._line({"error": str(e)}, quiet=True)
        self.close_connection = True

    def _retrack(self, sid):
        """Exact skeleton on request: start the re-track (or join the one already running, such as the automatic
        one after a live session) and stream its progress as ndjson until it finishes."""
        if not (sid and store_db.replay_get(sid) and store_db.live_video_path(sid)):
            return self._json({"error": "no replay video"}, 404)
        if POOL is None:
            return self._json({"error": "Mac engine off"}, 503)
        retrack_start(sid)
        self._stream_start()
        try:
            while True:
                with RETRACK_LOCK:
                    st = dict(RETRACK.get(sid) or {"error": "stopped"})
                if "ok" in st or "error" in st:
                    self._line(st, quiet="error" in st)
                    break
                self._line({"done": st.get("done", 0), "total": st.get("total", 0)})
                time.sleep(0.5)
        except (BrokenPipeError, ConnectionResetError):
            pass  # the page went away; the re-track carries on and is saved
        self.close_connection = True

# ---------------------------------------------------------------- exact skeleton (re-track a live replay video)
RETRACK = {}  # session id -> {"done", "total", "waiting"} while running, then {"ok", ...} or {"error"}
RETRACK_LOCK = threading.Lock()
RETRACK_ONE = threading.Lock()  # one re-track at a time, so the Mac stays responsive


def retrack_start(sid, auto=False):
    """Start re-tracking a replay video in the background unless it is already running. Automatic runs wait
    while any page is running live cadence, so the re-track never slows a run in progress."""
    with RETRACK_LOCK:
        cur = RETRACK.get(sid)
        if cur and not ("ok" in cur or "error" in cur):
            return False
        RETRACK[sid] = {"done": 0, "total": 0, "waiting": True}
    threading.Thread(target=_retrack_run, args=(sid, auto), daemon=True).start()
    return True


def _live_running():
    now = time.time()
    with LIVE_LOCK:
        return any(now - v["_at"] < 8 for v in LIVE_NOW.values())


def _retrack_set(sid, **kw):
    with RETRACK_LOCK:
        RETRACK[sid] = kw


def _retrack_run(sid, auto):
    try:
        if auto:
            time.sleep(3)
            while _live_running():
                time.sleep(5)
        with RETRACK_ONE:
            res = _retrack_work(sid)
        _retrack_set(sid, ok=True, **res)
        print(f"  Exact skeleton {'(auto) ' if auto else ''}{sid}: pose on {res['poses']} of {res['frames']} frames, {res['secs']} s")
    except Exception as e:
        _retrack_set(sid, error=str(e) or "failed")
        print(f"  Exact skeleton {sid} failed: {e}")


def _retrack_work(sid):
    """Find the pose again on every frame of a saved live-session video, with the full model on the Mac,
    and replace the replay's skeleton (recorded live 15 times a second) with it, so the skeleton in the
    replay matches the video frame by frame, slow motion included. The live skeleton is kept as trackLive."""
    gz = store_db.replay_get(sid)
    path = gz and store_db.live_video_path(sid)
    if not path:
        raise RuntimeError("no replay video")
    if POOL is None:
        raise RuntimeError("Mac engine off")
    import cv2
    D = json.loads(gzip.decompress(gz))
    cap = cv2.VideoCapture(path)
    fps, n = cap.get(cv2.CAP_PROP_FPS) or 0, cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
    cap.release()
    dur = n / fps if fps > 0 and 0 < n < 1e7 else 0
    if not dur:  # recorded webm often has no length in its header: read it once
        cap = cv2.VideoCapture(path)
        while cap.grab():
            dur = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
        cap.release()
    dur = dur + 0.5
    piece = max(4.0, dur / (NPROC * 3))
    k = max(1, round(dur / piece))
    jobs = [(dur * i / k, dur * (i + 1) / k) for i in range(k)]
    t0, q, prog = time.time(), MANAGER.Queue(), {}
    futs = {POOL.submit(_job, path, a, b if i < k - 1 else 1e9, None, q, False, True): (a, b) for i, (a, b) in enumerate(jobs)}
    while not all(f.done() for f in futs):
        Handler._drain(q, prog)
        for f, (a, b) in futs.items():
            if f.done():
                prog[a] = b - a
        _retrack_set(sid, done=round(min(sum(prog.values()), dur), 2), total=round(dur, 2))
        time.sleep(0.25)
    rows = sorted((r for f in futs for r in f.result()), key=lambda r: r["t"])
    off, track, world, seen = float(D.get("recT0") or 0), [], [], set()
    for r in rows:
        if not r["lm"] or r["t"] in seen:
            continue
        seen.add(r["t"])
        row = [round(r["t"] + off, 4)]
        for p in r["lm"]:
            row += [round(p[0], 4), round(p[1], 4)]
        track.append(row)
        if r.get("w"):  # 3D body points in centimetres around the hips, for the 3D view of the replay
            world.append([row[0]] + [round(v * 100) for p in r["w"] for v in p])
    if not track:
        raise RuntimeError("no pose found in the video")
    if not store_db.replay_get(sid):
        raise RuntimeError("the session was deleted")
    if not D.get("retracked"):
        D["trackLive"] = D.get("track")
    D["track"] = track
    D["retracked"] = {"frames": len(rows), "poses": len(track), "at": int(time.time() * 1000)}
    store_db.replay_put(sid, gzip.compress(json.dumps(D, separators=(",", ":")).encode(), 6))
    if world:
        store_db.replay_world_put(sid, gzip.compress(json.dumps(world, separators=(",", ":")).encode(), 6))
    return {"frames": len(rows), "poses": len(track), "world": len(world), "secs": round(time.time() - t0, 1)}


def main():
    global POOL, ENGINE, MANAGER
    port = int(os.environ.get("PORT", "8766"))
    store_db.init(DATA)
    print("  Running Lab v" + VERSION)
    print("  Data: " + os.path.relpath(store_db.DB_PATH, os.path.dirname(ROOT)) + " (videos in engine/data/videos)")
    try:
        import mediapipe  # noqa: F401
        import cv2  # noqa: F401
        _ensure_model()
        MANAGER = mp.get_context("spawn").Manager()
        ctx = mp.get_context("spawn")
        gpu_ok, ready = ctx.Value("i", 0), ctx.Value("i", 0)
        POOL = ProcessPoolExecutor(NPROC, mp_context=ctx, initializer=_init, initargs=(ctx.Value("i", 0), GPU_PROCS, gpu_ok, ready))
        futs = [POOL.submit(_delegate) for _ in range(NPROC)]  # start every worker now so the first analysis is quick
        [f.result() for f in futs]
        t_end = time.time() + 60
        while ready.value < NPROC and time.time() < t_end:
            time.sleep(0.2)
        n_gpu = gpu_ok.value
        ENGINE = " + ".join(s for s in (f"{n_gpu} GPU" if n_gpu else "", f"{ready.value - n_gpu} CPU" if ready.value > n_gpu else "") if s)
    except Exception as e:
        print("  Mac engine off (" + str(e) + "); the page will analyse in the browser.")
    srv = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    srv.daemon_threads = True
    global HTTPS_ON, LAN_IPS
    try:  # second, secure address for phone cameras
        ctx, LAN_IPS = _tls_context()
        if ctx:
            ssrv = ThreadingHTTPServer(("0.0.0.0", HTTPS_PORT), Handler)
            ssrv.daemon_threads = True
            ssrv.handle_error = lambda *a: None  # phones that refuse the certificate just disconnect
            # handshake in each request's own thread, so a slow phone never holds up the others
            ssrv.socket = ctx.wrap_socket(ssrv.socket, server_side=True, do_handshake_on_connect=False)
            threading.Thread(target=ssrv.serve_forever, daemon=True).start()
            HTTPS_ON = True
            for ip in LAN_IPS:
                print(f"  Phone camera (live cadence): https://{ip}:{HTTPS_PORT}/#live   (accept the one-time warning)")
    except Exception as e:
        print("  Secure address off (" + str(e) + "); phone cameras need it.")
    print(f"  Serving on port {port}" + (f", Mac engine on ({NPROC} processes, {ENGINE})" if ENGINE else ""))
    sys.stdout.flush()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        shutil.rmtree(CACHE, ignore_errors=True)
        if POOL:
            POOL.shutdown(cancel_futures=True)


if __name__ == "__main__":
    main()
