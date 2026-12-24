#!/usr/bin/env python3
"""Web page for ad_tool: upload a video, mark the ads, clean them and download the result."""
import base64, hmac, json, mimetypes, os, re, shutil, signal, subprocess, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

ROOT = Path(os.environ.get("AD_DATA", "/workspace/videos"))
PAGE = Path(os.environ.get("AD_PAGE", "/opt/ad_marker.html"))
PASSWORD = os.environ.get("WEB_PASSWORD", "")
PORT = int(os.environ.get("WEB_PORT", "8080"))
BLOCK = 1 << 20
MAX_CHUNK = 64 << 20
SPARE = 2 << 30


class Problem(Exception):
    def __init__(self, status, text):
        super().__init__(text)
        self.status = status


class Job:
    """The one cleaning run that may be active at a time."""

    def __init__(self):
        self.lock = threading.Lock()
        self.process = self.video = None
        self.stopped = False

    def running(self):
        return self.process is not None and self.process.poll() is None

    def start(self, video):
        with self.lock:
            if self.running():
                raise Problem(409, "Another Video Is Being Cleaned")
            source = source_of(video)
            if not (video / "ads.txt").exists():
                raise Problem(400, "No Ads Are Marked")
            (video / "final.mp4").unlink(missing_ok=True)
            with open(video / "run.log", "wb") as log:
                self.process = subprocess.Popen(["ad_tool", "all", source.name], cwd=video, stdout=log,
                                                stderr=subprocess.STDOUT, start_new_session=True,
                                                env=dict(os.environ, PYTHONUNBUFFERED="1"))
            self.video, self.stopped = video, False

    def stop(self):
        with self.lock:
            if self.running():
                self.stopped = True
                os.killpg(self.process.pid, signal.SIGTERM)
                try:
                    self.process.wait(10)
                except subprocess.TimeoutExpired:
                    os.killpg(self.process.pid, signal.SIGKILL)

    def state(self):
        if self.process is None or not (self.video / "run.log").exists():
            return None
        code = self.process.poll()
        log = (self.video / "run.log").read_text(errors="replace").replace("\r", "\n")
        status = "running" if code is None else "stopped" if self.stopped else "failed" if code else "done"
        answer = {"id": self.video.name, "status": status, "percent": 100 if status == "done" else progress(log)}
        if status == "failed":
            lines = [line.strip() for line in log.splitlines() if line.strip()]
            answer["error"] = lines[-1][:300] if lines else ""
            # A failed ProPainter run ends in two tracebacks; the first one holds the reason.
            reasons = [line for line in lines if re.match(r"[\w.]*(Error|Exception)\b", line)]
            if reasons:
                answer["error"] = reasons[0][:300]
        return answer


def progress(log):
    totals = {name: int(count) for name, count in re.findall(r"^(ad_\d+): (\d+) frames,", log, re.M)}
    done = dict.fromkeys(totals, 0)
    for name in re.findall(r"^(ad_\d+): already cleaned", log, re.M):
        done[name] = totals.get(name, 0)
    started = re.findall(r"^(ad_\d+): frames (\d+)-\d+ of \d+", log, re.M)
    for i, (name, begin) in enumerate(started):
        done[name] = int(begin)
        if i and started[i - 1][0] != name:
            done[started[i - 1][0]] = totals.get(started[i - 1][0], 0)
    if "pasting" in log:
        return 95
    return round(95 * sum(done.values()) / max(sum(totals.values()), 1))


job = Job()
upload_lock = threading.Lock()


def folder_for(name, size):
    name = re.sub(r"[^\w.-]+", "_", Path(name).name).strip("._")[-100:]
    if not re.search(r"\.\w+$", name) or size < 1:
        raise Problem(400, "Not a Video File")
    return ROOT / f"{Path(name).stem}-{size}", "original" + Path(name).suffix.lower()


def video_for(identifier):
    if not re.fullmatch(r"[\w-][\w.-]*", identifier or "") or not (ROOT / identifier).is_dir():
        raise Problem(404, "Video Not Found")
    return ROOT / identifier


def source_of(video):
    for path in video.glob("original.*"):
        if path.suffix != ".part":
            return path
    raise Problem(409, "The Upload Is Not Finished")


def videos():
    found = []
    for video in sorted(ROOT.iterdir(), key=lambda path: path.stat().st_mtime, reverse=True):
        try:
            source = source_of(video)
        except Problem:
            continue
        found.append({"id": video.name, "name": video.name.rpartition("-")[0] + source.suffix,
                      "size": source.stat().st_size, "result": (video / "final.mp4").exists()})
    return found


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 120

    def log_message(self, *args):
        pass

    def allowed(self):
        kind, _, value = self.headers.get("Authorization", "").partition(" ")
        try:
            given = base64.b64decode(value).partition(b":")[2] if kind.lower() == "basic" else b""
        except ValueError:
            given = b""
        return hmac.compare_digest(given, PASSWORD.encode())

    def send(self, status, body=b"", kind="text/plain; charset=utf-8", **headers):
        body = body.encode() if isinstance(body, str) else body
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        for name, value in headers.items():
            self.send_header(name.replace("_", "-"), value)
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, data):
        self.send(200, json.dumps(data), "application/json")

    def handle_request(self):
        # Until the body of a request is read, the connection cannot be reused.
        self.unread = int(self.headers.get("Content-Length") or 0)
        try:
            if not self.allowed():
                self.close_connection = True
                if self.headers.get("Authorization"):
                    time.sleep(1)
                return self.send(401, "Password Needed", WWW_Authenticate='Basic realm="Ad Marker"')
            url = urlsplit(self.path)
            query = {key: values[0] for key, values in parse_qs(url.query).items()}
            # Other sites cannot send this header, so they cannot act with a remembered password.
            if self.command != "GET" and self.headers.get("X-Ad-Marker") != "1":
                raise Problem(403, "Not Allowed")
            route = getattr(self, f"{self.command.lower()}_{url.path.strip('/').replace('/', '_') or 'page'}", None)
            if route is None:
                raise Problem(404, "Not Found")
            route(query)
        except Problem as problem:
            self.close_connection = self.close_connection or self.unread > 0
            self.send(problem.status, str(problem))
        except (ConnectionError, TimeoutError):
            self.close_connection = True
        except Exception as error:
            print(f"ERROR  web    {self.command} {urlsplit(self.path).path}: {error!r}", flush=True)
            self.close_connection = True
            self.send(500, "Something Went Wrong on the Pod")

    do_GET = do_PUT = do_POST = handle_request

    def read_body(self, limit):
        if self.unread > limit:
            raise Problem(413, "Too Large")
        while self.unread:
            data = self.rfile.read(min(BLOCK, self.unread))
            if not data:
                raise ConnectionError
            self.unread -= len(data)
            yield data

    def get_page(self, query):
        self.send(200, PAGE.read_bytes(), "text/html; charset=utf-8")

    def get_api_state(self, query):
        self.send_json({"videos": videos(), "job": job.state()})

    def get_api_ads(self, query):
        path = video_for(query.get("id")) / "ads.txt"
        self.send(200, path.read_bytes() if path.exists() else b"")

    def put_api_ads(self, query):
        text = b"".join(self.read_body(BLOCK)).decode("utf-8", "replace")
        video = video_for(query.get("id"))
        if job.running() and job.video == video:
            raise Problem(409, "This Video Is Being Cleaned")
        (video / "ads.txt").write_text(text)
        self.send_json({})

    def get_api_upload(self, query):
        """How much of a file is already here, so that an upload can go on where it stopped."""
        size = self.number(query, "size")
        folder, name = folder_for(query.get("name", ""), size)
        part = folder / (name + ".part")
        offset = size if (folder / name).exists() else part.stat().st_size if part.exists() else 0
        self.send_json({"id": folder.name, "offset": offset})

    def put_api_upload(self, query):
        size, offset = self.number(query, "size"), self.number(query, "offset")
        folder, name = folder_for(query.get("name", ""), size)
        part = folder / (name + ".part")
        with upload_lock:
            if (folder / name).exists():
                raise Problem(409, "Already Uploaded")
            if (part.stat().st_size if part.exists() else 0) != offset or offset + self.unread > size:
                raise Problem(409, "Upload Out of Step")
            if shutil.disk_usage(ROOT).free < size - offset + SPARE:
                raise Problem(507, "Not Enough Disk Space on the Pod")
            data = b"".join(self.read_body(MAX_CHUNK))
            folder.mkdir(exist_ok=True)
            with open(part, "ab") as file:
                file.write(data)
            if part.stat().st_size == size:
                part.rename(folder / name)
        self.send_json({"id": folder.name, "offset": offset + len(data)})

    def post_api_start(self, query):
        job.start(video_for(query.get("id")))
        self.send_json(job.state())

    def post_api_stop(self, query):
        job.stop()
        self.send_json(job.state())

    def get_media_original(self, query):
        self.send_file(source_of(video_for(query.get("id"))))

    def get_media_final(self, query):
        video = video_for(query.get("id"))
        name = f"{video.name.rpartition('-')[0]}-clean.mp4" if "download" in query else None
        self.send_file(video / "final.mp4", name)

    @staticmethod
    def number(query, key):
        if not re.fullmatch(r"\d{1,15}", query.get(key, "")):
            raise Problem(400, f"Bad {key}")
        return int(query[key])

    def send_file(self, path, download=None):
        if not path.exists():
            raise Problem(404, "Not Found")
        with open(path, "rb") as file:
            size = os.fstat(file.fileno()).st_size
            first, last, status = 0, size - 1, 200
            match = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
            if match and any(match.groups()):
                begin, end = match.groups()
                first = int(begin) if begin else max(size - int(end), 0)
                last = min(int(end), size - 1) if begin and end else size - 1
                if first > last:
                    return self.send(416, "", Content_Range=f"bytes */{size}")
                status = 206
            self.send_response(status)
            self.send_header("Content-Type", mimetypes.guess_type(path.name)[0] or "application/octet-stream")
            self.send_header("Content-Length", str(last - first + 1))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            if status == 206:
                self.send_header("Content-Range", f"bytes {first}-{last}/{size}")
            if download:
                self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{quote(download)}")
            self.end_headers()
            file.seek(first)
            left = last - first + 1
            while left:
                data = file.read(min(BLOCK, left))
                if not data:
                    raise ConnectionError
                self.wfile.write(data)
                left -= len(data)


def main():
    if not PASSWORD:
        sys.exit("ERROR  web    WEB_PASSWORD is not set, refusing to start without authentication")
    ROOT.mkdir(parents=True, exist_ok=True)
    print(f"READY  web    Ad Marker is up on port {PORT}", flush=True)
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit())
    try:
        server.serve_forever()
    finally:
        job.stop()


if __name__ == "__main__":
    main()
