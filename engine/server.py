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
import base64, gzip, ipaddress, json, os, shutil, sys, threading, time, uuid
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
STORE_F = os.path.join(DATA, "store.json")
AN_DIR = os.path.join(DATA, "analyses")
VID_DIR = os.path.join(DATA, "videos")
AN_INDEX = os.path.join(DATA, "analyses.json")
KEEP_VIDEOS = int(os.environ.get("KEEP_VIDEOS") or 5)  # videos take space: keep the newest few
LOCK = threading.Lock()


def _read_json(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return default


def _write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f)
    os.replace(tmp, path)  # atomic: a crash never leaves a half-written file


def _clean_id(s):
    return "".join(ch for ch in str(s or "") if ch.isalnum() or ch in "-_:.")[:80]


def _video_path(aid):
    for ext in ("mp4", "mov", "m4v", "webm"):
        p = os.path.join(VID_DIR, f"{aid}.{ext}")
        if os.path.exists(p):
            return p
    return None


def _prune_videos():
    """Keep only the newest KEEP_VIDEOS videos; older analyses keep their results without the video."""
    idx = _read_json(AN_INDEX, [])
    with_vid = [m for m in sorted(idx, key=lambda m: m.get("saved", ""), reverse=True) if _video_path(m["aid"])]
    for m in with_vid[KEEP_VIDEOS:]:
        p = _video_path(m["aid"])
        if p:
            os.remove(p)
    for m in idx:
        m["hasVideo"] = bool(_video_path(m["aid"]))
    _write_json(AN_INDEX, idx)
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


def _job(path, a, b, crop, q=None, adaptive=True):
    """Decode [a, b) of the video and find the pose on one frame per 1/30 s.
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
        if slot <= last_slot:
            if t - last_t >= GRID * .75:
                slot = last_slot + 1
            else:
                continue
        last_slot, last_t = slot, t
        if adaptive and slot % 2 == 1 and not dense:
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
            return self._json({"ok": bool(ENGINE), "procs": NPROC, "delegate": ENGINE or None, "store": True})
        if self.path.startswith("/api/") and not self._private_ok():
            return self._json({"error": "forbidden"}, 403)
        if self.path.startswith("/api/store"):
            with LOCK:
                st = _read_json(STORE_F, {"rev": 0, "docs": {}})
            if self.path.startswith("/api/store/rev"):
                return self._json({"rev": st["rev"]})
            return self._json(st)
        if self.path.startswith("/api/analyses"):
            with LOCK:
                idx = _read_json(AN_INDEX, [])
            return self._json(sorted(idx, key=lambda m: m.get("saved", ""), reverse=True))
        if self.path.startswith("/api/analysis/"):
            aid = _clean_id(self.path.split("/")[3].split("?")[0])
            p = os.path.join(AN_DIR, aid + ".json.gz")
            if not aid or not os.path.exists(p):
                return self._json({"error": "not found"}, 404)
            with open(p, "rb") as f:
                body = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path.startswith("/api/video/"):
            aid = _clean_id(self.path.split("/")[3].split("?")[0])
            p = aid and _video_path(aid)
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
        with LOCK:
            st = _read_json(STORE_F, {"rev": 0, "docs": {}})
            for k, v in (req.get("put") or {}).items():
                st["docs"][_clean_id(k)] = v
            for k in req.get("del") or []:
                st["docs"].pop(_clean_id(k), None)
            st["rev"] += 1
            _write_json(STORE_F, st)
        self._json({"rev": st["rev"]})

    def _analysis_write(self):
        parts = self.path.split("?")[0].strip("/").split("/")  # api/analysis[/aid/(video|delete)]
        if len(parts) == 2:  # save a new analysis: frames + meta, and link the video if it is already here
            req = json.loads(self._body() or b"{}")
            aid = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
            meta = dict(req.get("meta") or {}, aid=aid, saved=time.strftime("%Y-%m-%dT%H:%M:%S"))
            os.makedirs(AN_DIR, exist_ok=True)
            os.makedirs(VID_DIR, exist_ok=True)
            with gzip.open(os.path.join(AN_DIR, aid + ".json.gz"), "wt") as f:
                json.dump({"meta": meta, "win": req.get("win"), "segs": req.get("segs")}, f)
            up = _clean_id(req.get("video_id"))
            src = up and os.path.join(CACHE, up + ".mp4")
            if src and os.path.exists(src):
                ext = (meta.get("ext") or "mp4").lower()
                dst = os.path.join(VID_DIR, f"{aid}.{ext if ext in ('mp4', 'mov', 'm4v', 'webm') else 'mp4'}")
                try:
                    os.link(src, dst)  # same file, no extra disk space
                except OSError:
                    shutil.copyfile(src, dst)
            with LOCK:
                idx = _read_json(AN_INDEX, [])
                idx.append(meta)
                _write_json(AN_INDEX, idx)
                _prune_videos()
                has = bool(_video_path(aid))
            return self._json({"aid": aid, "hasVideo": has})
        aid = _clean_id(parts[2]) if len(parts) > 2 else ""
        if not aid or not os.path.exists(os.path.join(AN_DIR, aid + ".json.gz")):
            return self._json({"error": "not found"}, 404)
        if len(parts) == 4 and parts[3] == "video":  # the page sends the video when the Mac does not have it yet
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0 or n > MAX_UPLOAD:
                return self._json({"error": "bad size"}, 413)
            ext = _clean_id(self.headers.get("X-Ext") or "mp4").lower()
            dst = os.path.join(VID_DIR, f"{aid}.{ext if ext in ('mp4', 'mov', 'm4v', 'webm') else 'mp4'}")
            with open(dst + ".part", "wb") as f:
                left = n
                while left > 0:
                    chunk = self.rfile.read(min(left, 4 << 20))
                    if not chunk:
                        break
                    f.write(chunk)
                    left -= len(chunk)
            os.replace(dst + ".part", dst)
            with LOCK:
                _prune_videos()
            return self._json({"aid": aid, "hasVideo": bool(_video_path(aid))})
        if len(parts) == 4 and parts[3] == "delete":
            with LOCK:
                p = _video_path(aid)
                if p:
                    os.remove(p)
                os.remove(os.path.join(AN_DIR, aid + ".json.gz"))
                _write_json(AN_INDEX, [m for m in _read_json(AN_INDEX, []) if m.get("aid") != aid])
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
        adaptive = bool(req.get("adaptive", True))
        futs = {POOL.submit(_job, path, a, b, crop, q, adaptive): (si, a, b) for si, a, b in jobs}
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


def main():
    global POOL, ENGINE, MANAGER
    port = int(os.environ.get("PORT", "8766"))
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
