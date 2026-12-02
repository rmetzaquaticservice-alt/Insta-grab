"""Insta Grab web server. One page, no Instagram login, no stored credentials."""

from __future__ import annotations

import logging
import os
import tempfile
import threading
import time
import zipfile
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from flask import Flask, Response, request

from insta_grab.extract import Post, get_post, host_ok
from insta_grab.messages import (
    FILE_MISSING,
    RATE_LIMIT,
    TOO_LARGE,
    GrabError,
    InvalidLink,
)
from insta_grab.page import render_page

log = logging.getLogger("insta_grab")
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

app = Flask(__name__, static_folder="static", static_url_path="/static")

_MAX_TOTAL_BYTES = 250 * 1024 * 1024
_CDN_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"
    ),
    "Referer": "https://www.instagram.com/",
    "Accept": "*/*",
}
_hits: dict[str, list[float]] = {}
_hits_lock = threading.Lock()


@app.after_request
def _headers(response: Response) -> Response:
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'none'; object-src 'none'; "
        "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    )
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/health")
def health() -> Response:
    return Response("ok\n", mimetype="text/plain")


@app.get("/")
def home() -> Response:
    return Response(render_page(), mimetype="text/html; charset=utf-8")


@app.post("/")
def fetch() -> Response:
    if not _same_origin():
        return _fail("Open Insta Grab and paste the link on this page.", 403)
    if _limited("fetch", 8):
        return _fail(RATE_LIMIT, 429)
    raw = request.form.get("url", "")
    try:
        post = get_post(raw)
    except InvalidLink as exc:
        return _fail(exc.message, 400, pasted=raw)
    except GrabError as exc:
        return _fail(exc.message, 502, pasted=raw)
    except Exception:
        log.exception("unexpected fetch error")
        return _fail(
            "Something went wrong reading this post. Try again. "
            "If it keeps happening, Instagram may be blocking the request. "
            "Ask the owner for the file.",
            500,
            pasted=raw,
        )
    return _ok(post, pasted=raw)


@app.get("/download")
def download() -> Response:
    if _limited("download", 40):
        return _fail(RATE_LIMIT, 429)
    try:
        post, item = _item_from_request()
    except (InvalidLink, GrabError) as exc:
        return _fail(exc.message, 400, pasted=request.args.get("post", ""))
    try:
        remote, length = _open_cdn(item.source_url)
    except GrabError as exc:
        return _fail(exc.message, 502, pasted=post.page_url)

    def generate():
        try:
            while True:
                chunk = remote.read(64 * 1024)
                if not chunk:
                    break
                yield chunk
        finally:
            remote.close()

    headers = {
        "Content-Disposition": f'attachment; filename="{item.filename}"',
    }
    if length is not None:
        headers["Content-Length"] = str(length)
    return Response(generate(), mimetype=item.content_type, headers=headers)


@app.get("/download-all")
def download_all() -> Response:
    if _limited("zip", 6):
        return _fail(RATE_LIMIT, 429)
    try:
        post = get_post(request.args.get("post", ""))
    except InvalidLink as exc:
        return _fail(exc.message, 400)
    except GrabError as exc:
        return _fail(exc.message, 502)

    temp_path = None
    try:
        temp_path = _build_zip(post)
    except GrabError as exc:
        return _fail(exc.message, 502, pasted=post.page_url)

    filename = f"instagram-{post.shortcode}.zip"
    size = os.path.getsize(temp_path)

    def generate():
        try:
            with open(temp_path, "rb") as handle:
                while True:
                    chunk = handle.read(64 * 1024)
                    if not chunk:
                        break
                    yield chunk
        finally:
            if temp_path:
                try:
                    os.remove(temp_path)
                except OSError:
                    pass

    return Response(
        generate(),
        mimetype="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Content-Length": str(size),
        },
    )


def _item_from_request(post: Post | None = None):
    raw = request.args.get("post", "")
    post = post or get_post(raw)
    try:
        index = int(request.args.get("item", ""))
    except ValueError as exc:
        raise GrabError("That download link is not valid. Press Get media again.") from exc
    if index < 0 or index >= len(post.items):
        raise GrabError("That download link is not valid. Press Get media again.")
    return post, post.items[index]


def _open_cdn(url: str):
    if not host_ok(url):
        raise GrabError(FILE_MISSING)
    req = Request(url, headers=_CDN_HEADERS)
    try:
        remote = urlopen(req, timeout=60)
    except HTTPError as exc:
        log.info("cdn http %s", exc.code)
        raise GrabError(FILE_MISSING) from exc
    except URLError as exc:
        log.info("cdn url error %s", exc)
        raise GrabError(FILE_MISSING) from exc
    final = remote.geturl()
    if not host_ok(final):
        remote.close()
        raise GrabError(FILE_MISSING)
    content_type = (remote.headers.get("Content-Type") or "").split(";")[0].strip().lower()
    if content_type.startswith("text/") or content_type in {"application/json"}:
        remote.close()
        raise GrabError(FILE_MISSING)
    length_header = remote.headers.get("Content-Length")
    length = int(length_header) if length_header and length_header.isdigit() else None
    return remote, length


def _build_zip(post: Post) -> str:
    handle = tempfile.NamedTemporaryFile(prefix="insta-grab-", suffix=".zip", delete=False)
    path = handle.name
    handle.close()
    total = 0
    try:
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_STORED) as archive:
            for item in post.items:
                remote, _length = _open_cdn(item.source_url)
                chunks: list[bytes] = []
                try:
                    while True:
                        block = remote.read(64 * 1024)
                        if not block:
                            break
                        total += len(block)
                        if total > _MAX_TOTAL_BYTES:
                            raise GrabError(TOO_LARGE)
                        chunks.append(block)
                finally:
                    remote.close()
                archive.writestr(item.filename, b"".join(chunks))
    except Exception:
        try:
            os.remove(path)
        except OSError:
            pass
        raise
    return path


def _same_origin() -> bool:
    origin = request.headers.get("Origin")
    if not origin:
        return True
    return urlsplit(origin).netloc == request.host


def _client_ip() -> str:
    forwarded = request.headers.get("X-Forwarded-For", "")
    if forwarded:
        return forwarded.split(",")[0].strip() or "unknown"
    return request.remote_addr or "unknown"


def _limited(bucket: str, limit: int, window: float = 60.0) -> bool:
    now = time.time()
    key = f"{bucket}:{_client_ip()}"
    with _hits_lock:
        recent = [stamp for stamp in _hits.get(key, []) if now - stamp < window]
        if len(recent) >= limit:
            _hits[key] = recent
            return True
        recent.append(now)
        _hits[key] = recent
        return False


def _wants_json() -> bool:
    accept = request.headers.get("Accept", "")
    return "application/json" in accept


def _fail(message: str, status: int, pasted: str = "") -> Response:
    if _wants_json():
        import json

        body = json.dumps({"ok": False, "error": message}, ensure_ascii=False)
        return Response(body, status=status, mimetype="application/json; charset=utf-8")
    page = render_page(error=message, pasted=pasted)
    return Response(page, status=status, mimetype="text/html; charset=utf-8")


def _ok(post: Post, pasted: str) -> Response:
    from insta_grab.page import render_results

    if _wants_json():
        import json

        body = json.dumps(
            {
                "ok": True,
                "summary": post.summary,
                "caption": post.caption,
                "results_html": render_results(post),
            },
            ensure_ascii=False,
        )
        return Response(body, mimetype="application/json; charset=utf-8")
    page = render_page(post=post, pasted=pasted)
    return Response(page, mimetype="text/html; charset=utf-8")


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    print(f"Insta Grab is running. On this computer, open http://127.0.0.1:{port}")
    app.run(host="0.0.0.0", port=port, threaded=True)
