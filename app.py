from __future__ import annotations

import csv
import importlib.util
import json
import os
import subprocess
import threading
import time
from datetime import datetime
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, urlparse
from urllib.request import Request, urlopen

import pandas as pd


ROOT = Path(__file__).resolve().parent
WEB_DIR = ROOT / "web"
OUTPUT_DIR = ROOT / "outputs" / "tongji_summary"
DEMO_PATH = ROOT / "tongji_demo.xlsx"
TARGET_PATH = ROOT / "tongji_target.xlsx"
SUMMARY_SCRIPT = OUTPUT_DIR / "build_summary.py"
WORKBOOK_SCRIPT = OUTPUT_DIR / "build_workbook.mjs"
NODE_BIN = Path("/Users/kityhello/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node")
UPLOAD_METADATA_PATH = OUTPUT_DIR / "upload_metadata.json"
STATE_DIR = ROOT / "state"
SYNC_QUEUE_PATH = STATE_DIR / "sync_queue.json"
REPORT_SCRIPT = ROOT / "reports" / "build_daily_report_images.py"
REPORT_EXPORT_SCRIPT = ROOT / "reports" / "export_daily_report_images.mjs"
REPORT_DIR = ROOT / "reports" / "daily_progress"
REPORT_FILES = {
    "overall": REPORT_DIR / "overall_progress.png",
    "primary": REPORT_DIR / "primary_daily_progress.png",
    "middle": REPORT_DIR / "middle_daily_progress.png",
    "high": REPORT_DIR / "high_daily_progress.png",
    "zipin": REPORT_DIR / "zipin_daily_progress.png",
    "lec1": REPORT_DIR / "lec1_share.png",
}
STATIC_REPORT_URLS = {
    "overall": "/reports/overall_progress.png",
    "primary": "/reports/primary_daily_progress.png",
    "middle": "/reports/middle_daily_progress.png",
    "high": "/reports/high_daily_progress.png",
    "zipin": "/reports/zipin_daily_progress.png",
    "lec1": "/reports/lec1_share.png",
}
SERVER_DISABLED_PATH = ROOT / ".dashboard-server-disabled"
SERVER_STARTED_AT = datetime.now().astimezone().isoformat(timespec="seconds")
SERVER_CAPABILITIES = ["health", "reload-demo", "reload-target", "online-sync", "retry-sync"]
_upload_metadata_lock = threading.Lock()
_sync_queue_lock = threading.Lock()


def online_endpoint_label(url):
    parsed = urlparse(url)
    return f"{parsed.netloc}{parsed.path}" if parsed.netloc else url


def open_online_request(request, timeout, label, attempts=5, delay=2):
    last_error = None
    for attempt in range(1, attempts + 1):
        try:
            return urlopen(request, timeout=timeout)
        except HTTPError:
            raise
        except URLError as exc:
            last_error = exc
            if attempt == attempts:
                break
            time.sleep(delay)
    raise RuntimeError(f"{label}连接失败：{last_error}") from last_error


def load_local_env():
    for path in (ROOT / ".env", ROOT / ".env.local"):
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_local_env()
DEFAULT_REPORT_IMAGE_UPLOAD_URL = "https://kityhello.dpdns.org/.netlify/functions/report-image"
REPORT_IMAGE_UPLOAD_URL = os.environ.get("REPORT_IMAGE_UPLOAD_URL", DEFAULT_REPORT_IMAGE_UPLOAD_URL)
REPORT_UPLOAD_TOKEN = os.environ.get("REPORT_UPLOAD_TOKEN", "")
DASHBOARD_SYNC_TOKEN = os.environ.get("DASHBOARD_SYNC_TOKEN", REPORT_UPLOAD_TOKEN)
DASHBOARD_STATE_UPLOAD_URL = os.environ.get(
    "DASHBOARD_STATE_UPLOAD_URL",
    "https://kityhello.dpdns.org/api/state",
)
DASHBOARD_WORKBOOK_UPLOAD_URL = os.environ.get(
    "DASHBOARD_WORKBOOK_UPLOAD_URL",
    "https://kityhello.dpdns.org/download/workbook",
)


def load_summary_module():
    spec = importlib.util.spec_from_file_location("build_summary", SUMMARY_SCRIPT)
    module = importlib.util.module_from_spec(spec)
    if spec.loader is None:
        raise RuntimeError("Cannot load summary module")
    spec.loader.exec_module(module)
    return module


summary_module = load_summary_module()


def json_safe(value):
    if pd.isna(value):
        return None
    if isinstance(value, (pd.Timestamp, datetime)):
        return value.strftime("%Y-%m-%d")
    return value


def rows_from_payload(table_payload):
    headers = table_payload["headers"]
    return [
        {headers[index]: json_safe(value) for index, value in enumerate(row)}
        for row in table_payload["rows"]
    ]


def rebuild_outputs():
    summary, payload = summary_module.rebuild(DEMO_PATH, TARGET_PATH, OUTPUT_DIR)
    if NODE_BIN.exists():
        subprocess.run([str(NODE_BIN), str(WORKBOOK_SCRIPT)], cwd=OUTPUT_DIR, check=True)
    ensure_daily_report_images()
    return summary, payload


def ensure_daily_report_images():
    subprocess.run(
        [
            "/Users/kityhello/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3",
            str(REPORT_SCRIPT),
        ],
        cwd=ROOT,
        check=True,
    )
    if NODE_BIN.exists():
        subprocess.run([str(NODE_BIN), str(REPORT_EXPORT_SCRIPT)], cwd=ROOT, check=True)


def ensure_report_image_current(image_path):
    source_paths = (
        DEMO_PATH,
        TARGET_PATH,
        OUTPUT_DIR / "tongji_summary_current.xlsx",
        REPORT_SCRIPT,
        REPORT_EXPORT_SCRIPT,
    )
    latest_source_mtime = max(path.stat().st_mtime for path in source_paths)
    needs_refresh = (
        not image_path.exists()
        or image_path.stat().st_mtime < latest_source_mtime
        or datetime.fromtimestamp(image_path.stat().st_mtime).date() < datetime.now().date()
    )
    if needs_refresh:
        ensure_daily_report_images()


def ensure_payload():
    payload_path = OUTPUT_DIR / "summary_payload.json"
    if not payload_path.exists():
        rebuild_outputs()
    return json.loads(payload_path.read_text(encoding="utf-8"))


def upload_report_image(dept, image_path):
    if not REPORT_IMAGE_UPLOAD_URL or not REPORT_UPLOAD_TOKEN:
        raise ValueError("缺少 REPORT_IMAGE_UPLOAD_URL 或 REPORT_UPLOAD_TOKEN，无法上传播报图。")
    separator = "&" if "?" in REPORT_IMAGE_UPLOAD_URL else "?"
    request = Request(
        f"{REPORT_IMAGE_UPLOAD_URL}{separator}dept={quote(dept)}",
        data=image_path.read_bytes(),
        headers={
            "Authorization": f"Bearer {REPORT_UPLOAD_TOKEN}",
            "Content-Type": "image/png",
        },
        method="POST",
    )
    label = f"播报图同步（{online_endpoint_label(REPORT_IMAGE_UPLOAD_URL)}）"
    try:
        with open_online_request(request, timeout=30, label=label) as response:
            result = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"{label}失败（HTTP {exc.code}）：{detail}") from exc
    image_url = result.get("url")
    if not image_url:
        raise RuntimeError("图片存储服务未返回公开地址。")
    return image_url


def post_online_bytes(url, data, content_type):
    label = f"线上同步（{online_endpoint_label(url)}）"
    request = Request(
        url,
        data=data,
        headers={
            "Authorization": f"Bearer {DASHBOARD_SYNC_TOKEN}",
            "Content-Type": content_type,
        },
        method="POST",
    )
    try:
        with open_online_request(request, timeout=30, label=label) as response:
            text = response.read().decode("utf-8")
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"{label}失败（HTTP {exc.code}）：{detail}") from exc
    try:
        return json.loads(text) if text else {}
    except json.JSONDecodeError:
        return {"raw": text}


def load_sync_queue():
    if not SYNC_QUEUE_PATH.exists():
        return {"pending": False}
    try:
        return json.loads(SYNC_QUEUE_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {
            "pending": True,
            "status": "pending",
            "lastError": "同步队列文件损坏，已按待同步处理。",
            "attempts": 0,
        }


def write_sync_queue(queue):
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    temporary_path = SYNC_QUEUE_PATH.with_suffix(".tmp")
    temporary_path.write_text(
        json.dumps(queue, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temporary_path.replace(SYNC_QUEUE_PATH)


def clear_sync_queue(synced_at):
    with _sync_queue_lock:
        write_sync_queue(
            {
                "pending": False,
                "status": "synced",
                "syncedAt": synced_at,
                "updatedAt": datetime.now().astimezone().isoformat(timespec="seconds"),
            }
        )


def mark_sync_pending(reason):
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    with _sync_queue_lock:
        existing = load_sync_queue()
        write_sync_queue(
            {
                "pending": True,
                "status": "pending",
                "reason": reason,
                "queuedAt": existing.get("queuedAt") or now,
                "updatedAt": now,
                "attempts": int(existing.get("attempts") or 0),
                "lastError": existing.get("lastError"),
            }
        )


def record_sync_failure(message):
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    with _sync_queue_lock:
        existing = load_sync_queue()
        write_sync_queue(
            {
                "pending": True,
                "status": "failed",
                "reason": existing.get("reason") or "online-sync",
                "queuedAt": existing.get("queuedAt") or now,
                "updatedAt": now,
                "attempts": int(existing.get("attempts") or 0) + 1,
                "lastError": message,
            }
        )


def sync_queue_status():
    queue = load_sync_queue()
    return {
        "pending": bool(queue.get("pending")),
        "status": queue.get("status") or ("pending" if queue.get("pending") else "idle"),
        "queuedAt": queue.get("queuedAt"),
        "updatedAt": queue.get("updatedAt"),
        "syncedAt": queue.get("syncedAt"),
        "attempts": int(queue.get("attempts") or 0),
        "lastError": queue.get("lastError"),
    }


def synced_queue_status(synced_at):
    return {
        "pending": False,
        "status": "synced",
        "queuedAt": None,
        "updatedAt": synced_at,
        "syncedAt": synced_at,
        "attempts": 0,
        "lastError": None,
    }


def perform_online_sync(state):
    if not DASHBOARD_SYNC_TOKEN:
        raise ValueError("缺少 DASHBOARD_SYNC_TOKEN 或 REPORT_UPLOAD_TOKEN。")
    if not DASHBOARD_STATE_UPLOAD_URL or not DASHBOARD_WORKBOOK_UPLOAD_URL:
        raise ValueError("缺少线上同步地址。")

    report_urls = {}
    for dept, image_path in REPORT_FILES.items():
        report_urls[dept] = upload_report_image(dept, image_path)

    online_state = dict(state)
    online_state["reportUrls"] = report_urls
    online_state["syncedAt"] = datetime.now().astimezone().isoformat(timespec="seconds")
    online_state["sync"] = synced_queue_status(online_state["syncedAt"])

    post_online_bytes(
        DASHBOARD_WORKBOOK_UPLOAD_URL,
        (OUTPUT_DIR / "tongji_summary_current.xlsx").read_bytes(),
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    result = post_online_bytes(
        DASHBOARD_STATE_UPLOAD_URL,
        json.dumps(online_state, ensure_ascii=False, allow_nan=False).encode("utf-8"),
        "application/json; charset=utf-8",
    )
    return {"ok": True, "state": result, "syncedAt": online_state["syncedAt"]}


def sync_online_state(state, reason="online-sync"):
    mark_sync_pending(reason)
    try:
        result = perform_online_sync(state)
        clear_sync_queue(result["syncedAt"])
        result["queue"] = sync_queue_status()
        return result
    except (OSError, URLError, RuntimeError, ValueError) as exc:
        record_sync_failure(str(exc))
        queue = sync_queue_status()
        return {
            "ok": False,
            "queued": True,
            "message": f"已保存到本地同步队列，稍后自动重试：{exc}",
            "queue": queue,
        }


def retry_pending_sync_once():
    queue = load_sync_queue()
    if not queue.get("pending"):
        return {"ok": True, "skipped": True, "message": "没有待补偿同步。", "queue": sync_queue_status()}
    return sync_online_state(state_payload(), reason=queue.get("reason") or "retry")


def retry_pending_sync_async():
    if not load_sync_queue().get("pending"):
        return

    def worker():
        retry_pending_sync_once()

    threading.Thread(target=worker, daemon=True).start()


def load_upload_metadata():
    if not UPLOAD_METADATA_PATH.exists():
        return {}
    try:
        return json.loads(UPLOAD_METADATA_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def record_upload_time(kinds):
    uploaded_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with _upload_metadata_lock:
        metadata = load_upload_metadata()
        for kind in kinds:
            metadata[kind] = uploaded_at
        UPLOAD_METADATA_PATH.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = UPLOAD_METADATA_PATH.with_suffix(".tmp")
        temporary_path.write_text(
            json.dumps(metadata, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        temporary_path.replace(UPLOAD_METADATA_PATH)


def file_info(path, kind):
    if not path.exists():
        return None
    stat = path.stat()
    return {
        "name": path.name,
        "uploaded_at": load_upload_metadata().get(kind),
        "size": stat.st_size,
    }


def state_payload():
    payload = ensure_payload()
    return {
        "summary": rows_from_payload(payload["summary"]),
        "latestSummary": rows_from_payload(payload["latest_summary"]),
        "detailLatestSummary": rows_from_payload(
            payload.get("detail_latest_summary", payload["latest_summary"])
        ),
        "dailySummary": rows_from_payload(payload.get("daily_summary", {"headers": [], "rows": []})),
        "latestDailySummary": rows_from_payload(
            payload.get("latest_daily_summary", {"headers": [], "rows": []})
        ),
        "metrics": payload["metrics"],
        "files": {
            "demo": file_info(DEMO_PATH, "demo"),
            "target": file_info(TARGET_PATH, "target"),
        },
        "reportUrls": STATIC_REPORT_URLS,
        "sync": sync_queue_status(),
    }


def write_csv_response(handler, filename, rows):
    handler.send_response(200)
    handler.send_header("Content-Type", "text/csv; charset=utf-8")
    handler.send_header("Content-Disposition", f'attachment; filename="{filename}"')
    handler.end_headers()
    if not rows:
        handler.wfile.write("\ufeff".encode("utf-8"))
        return
    headers = list(rows[0].keys())
    text_rows = []
    sink = TextSink(text_rows)
    writer = csv.DictWriter(sink, fieldnames=headers)
    writer.writeheader()
    writer.writerows(rows)
    handler.wfile.write(("\ufeff" + "".join(text_rows)).encode("utf-8"))


def parse_multipart_files(headers, body):
    message = BytesParser(policy=policy.default).parsebytes(
        b"Content-Type: "
        + headers.get("Content-Type", "").encode("utf-8")
        + b"\r\nMIME-Version: 1.0\r\n\r\n"
        + body
    )
    files = {}
    for part in message.iter_parts():
        disposition = part.get_params(header="content-disposition", failobj=[])
        params = {key: value for key, value in disposition}
        name = params.get("name")
        filename = params.get("filename")
        if name and filename:
            files[name] = part.get_payload(decode=True) or b""
    return files


class TextSink:
    def __init__(self, rows):
        self.rows = rows

    def write(self, text):
        self.rows.append(text)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        return

    def send_json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path, content_type):
        if not path.exists():
            self.send_error(404, "File not found")
            return
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path

        try:
            if path == "/":
                self.send_file(WEB_DIR / "index.html", "text/html; charset=utf-8")
            elif path in ("/static/styles.css", "/styles.css"):
                self.send_file(WEB_DIR / "styles.css", "text/css; charset=utf-8")
            elif path in ("/static/app.js", "/app.js"):
                self.send_file(WEB_DIR / "app.js", "application/javascript; charset=utf-8")
            elif path == "/outputs/tongji_summary/summary_payload.json":
                self.send_file(OUTPUT_DIR / "summary_payload.json", "application/json; charset=utf-8")
            elif path == "/api/state":
                self.send_json(state_payload())
            elif path == "/api/health":
                self.send_json(
                    {
                        "ok": True,
                        "pid": os.getpid(),
                        "started_at": SERVER_STARTED_AT,
                        "capabilities": SERVER_CAPABILITIES,
                        "sync": sync_queue_status(),
                    }
                )
            elif path == "/favicon.ico":
                self.send_file(WEB_DIR / "favicon.ico", "image/x-icon")
            elif path == "/favicon.png":
                self.send_file(WEB_DIR / "favicon.png", "image/png")
            elif path == "/download/summary":
                query = parse_qs(parsed.query)
                scope = query.get("scope", ["latest"])[0]
                state = state_payload()
                rows = state["summary"] if scope == "all" else state["latestSummary"]
                write_csv_response(self, f"summary_{scope}.csv", rows)
            elif path == "/download/workbook":
                self.send_file(OUTPUT_DIR / "tongji_summary_current.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            elif path == "/download/report":
                query = parse_qs(parsed.query)
                dept = query.get("dept", [""])[0]
                report_path = REPORT_FILES.get(dept)
                if report_path is None:
                    self.send_error(404, "Unknown report")
                    return
                ensure_report_image_current(report_path)
                self.send_file(report_path, "image/png")
            else:
                self.send_error(404)
        except Exception as exc:
            self.send_json({"error": str(exc)}, status=500)

    def do_HEAD(self):
        parsed = urlparse(self.path)
        try:
            if parsed.path != "/download/report":
                self.send_error(404)
                return
            dept = parse_qs(parsed.query).get("dept", [""])[0]
            report_path = REPORT_FILES.get(dept)
            if report_path is None:
                self.send_error(404, "Unknown report")
                return
            ensure_report_image_current(report_path)
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(report_path.stat().st_size))
            self.end_headers()
        except Exception as exc:
            self.send_json({"error": str(exc)}, status=500)

    def do_POST(self):
        parsed = urlparse(self.path)
        try:
            if parsed.path == "/api/upload":
                self.handle_upload()
            elif parsed.path in {"/api/reload-demo", "/api/reload-target"}:
                kind = parsed.path.removeprefix("/api/reload-")
                fixed_path = DEMO_PATH if kind == "demo" else TARGET_PATH
                if not fixed_path.exists():
                    raise FileNotFoundError(f"固定 {kind} 文件不存在：{fixed_path}")
                rebuild_outputs()
                record_upload_time([kind])
                state = state_payload()
                sync = sync_online_state(state, reason=f"reload-{kind}")
                self.send_json({"ok": True, "changed": [kind], "state": state, "sync": sync})
            elif parsed.path == "/api/retry-sync":
                sync = retry_pending_sync_once()
                self.send_json({"ok": True, "state": state_payload(), "sync": sync})
            else:
                self.send_error(404)
        except Exception as exc:
            self.send_json({"error": str(exc)}, status=400)

    def handle_upload(self):
        content_length = int(self.headers.get("Content-Length", "0"))
        files = parse_multipart_files(self.headers, self.rfile.read(content_length))

        changed = []
        for field, target_path in [("demo", DEMO_PATH), ("target", TARGET_PATH)]:
            data = files.get(field)
            if data:
                with target_path.open("wb") as f:
                    f.write(data)
                changed.append(field)

        if not changed:
            raise ValueError("请至少上传 demo 或 target 文件。")

        rebuild_outputs()
        record_upload_time(changed)
        state = state_payload()
        sync = sync_online_state(state)
        self.send_json({"ok": True, "changed": changed, "state": state, "sync": sync})


def main():
    if SERVER_DISABLED_PATH.exists():
        print(f"Progress dashboard disabled by {SERVER_DISABLED_PATH}")
        return

    ensure_payload()
    retry_pending_sync_async()
    server = ThreadingHTTPServer(("0.0.0.0", 8766), Handler)
    print("Progress dashboard: http://0.0.0.0:8766")
    server.serve_forever()


if __name__ == "__main__":
    main()
