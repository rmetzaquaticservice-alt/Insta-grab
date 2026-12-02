"""Read a public Instagram post with yt-dlp and describe each file."""

from __future__ import annotations

import base64
import json
import logging
import re
import threading
import time
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse, urlsplit

from insta_grab.links import parse_post_url
from insta_grab.messages import EMPTY_MEDIA, GrabError, public_fetch_error

log = logging.getLogger("insta_grab")

# Media bytes are fetched only from Instagram's CDNs, never from an arbitrary host.
_CDN_SUFFIXES = ("cdninstagram.com", "fbcdn.net")
_CACHE_SECONDS = 10 * 60
_MAX_ITEMS = 40
_cache: dict[str, tuple[float, "Post"]] = {}
_cache_lock = threading.Lock()


@dataclass(frozen=True)
class MediaItem:
    kind: str
    label: str
    filename: str
    source_url: str
    content_type: str


@dataclass(frozen=True)
class Post:
    page_url: str
    shortcode: str
    caption: str
    author: str
    items: tuple[MediaItem, ...]

    @property
    def summary(self) -> str:
        return summarize(self.items)


def host_ok(url: str) -> bool:
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    if parts.scheme.lower() != "https" or parts.username or parts.password:
        return False
    host = (parts.hostname or "").lower().rstrip(".")
    if not host or ":" in host:
        return False
    return any(host == suffix or host.endswith("." + suffix) for suffix in _CDN_SUFFIXES)


def duration_words(seconds: int) -> str:
    seconds = max(0, int(seconds))
    if seconds < 60:
        unit = "second" if seconds == 1 else "seconds"
        return f"{seconds} {unit}"
    minutes, secs = divmod(seconds, 60)
    minute_unit = "minute" if minutes == 1 else "minutes"
    if secs == 0:
        return f"{minutes} {minute_unit}"
    second_unit = "second" if secs == 1 else "seconds"
    return f"{minutes} {minute_unit} {secs} {second_unit}"


def summarize(items: tuple[MediaItem, ...] | list[MediaItem]) -> str:
    photos = sum(1 for item in items if item.kind == "photo")
    videos = sum(1 for item in items if item.kind == "video")
    total = photos + videos
    noun = "item" if total == 1 else "items"
    parts: list[str] = []
    if photos:
        parts.append("1 photo" if photos == 1 else f"{photos} photos")
    if videos:
        parts.append("1 video" if videos == 1 else f"{videos} videos")
    if not parts:
        return f"Found {total} {noun}."
    if len(parts) == 1:
        detail = parts[0]
    else:
        detail = f"{parts[0]} and {parts[1]}"
    return f"Found {total} {noun}: {detail}."


def _duration_seconds(url: str) -> int | None:
    """Instagram stores duration_s inside the base64 efg query value."""
    efg = parse_qs(urlparse(url).query).get("efg", [""])[0]
    if not efg:
        return None
    padded = efg + "=" * ((4 - len(efg) % 4) % 4)
    try:
        meta = json.loads(base64.b64decode(padded))
    except (ValueError, json.JSONDecodeError):
        return None
    raw = meta.get("duration_s") if isinstance(meta, dict) else None
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    if raw < 0:
        return None
    return int(round(raw))


def _image_rank(url: str) -> tuple[int, int, int]:
    stp = parse_qs(urlparse(url).query).get("stp", [""])[0]
    cropped = 0 if re.search(r"(^|[_,])c\d", stp) else 1
    sized = re.search(r"s(\d+)x(\d+)", stp)
    if sized:
        return (cropped, 0, int(sized.group(1)) * int(sized.group(2)))
    # No sWIDTHxHEIGHT cap: this is the original file.
    return (cropped, 1, 10**12)


def _video_rank(fmt: dict) -> tuple[int, int, int, float]:
    format_id = str(fmt.get("format_id") or "")
    note = str(fmt.get("format_note") or "")
    is_dash = format_id.startswith("dash") or "DASH" in note
    has_audio = fmt.get("acodec") not in (None, "none")
    height = int(fmt.get("height") or 0)
    tbr = float(fmt.get("tbr") or 0)
    # A file with audio is the one to keep. Otherwise prefer a progressive
    # file (usually H.264, which plays on iPad and Windows) over DASH video.
    return (1 if has_audio else 0, 0 if is_dash else 1, height, tbr)


def _extension(url: str, default: str) -> str:
    path = urlparse(url).path.lower()
    for ext in (".jpg", ".jpeg", ".png", ".webp", ".mp4", ".mov"):
        if path.endswith(ext):
            return ".jpg" if ext == ".jpeg" else ext
    return default


def _author(info: dict) -> str:
    raw = info.get("channel") or info.get("uploader_id") or ""
    if not isinstance(raw, str):
        return ""
    raw = raw.strip().lstrip("@")
    if re.fullmatch(r"[A-Za-z0-9._]{1,64}", raw):
        return raw
    return ""


def _entries(info: dict) -> list[dict]:
    if info.get("_type") == "playlist":
        entries = info.get("entries") or []
        return [entry for entry in list(entries) if isinstance(entry, dict)]
    return [info]


def _choose_media(entry: dict) -> tuple[str, str, int | None, bool] | None:
    formats = [
        fmt
        for fmt in (entry.get("formats") or [])
        if isinstance(fmt, dict) and fmt.get("url") and host_ok(fmt["url"])
    ]
    if formats:
        best = max(formats, key=_video_rank)
        url = best["url"]
        has_audio = best.get("acodec") not in (None, "none")
        return ("video", url, _duration_seconds(url), has_audio)

    thumbs = [
        thumb
        for thumb in (entry.get("thumbnails") or [])
        if isinstance(thumb, dict) and thumb.get("url") and host_ok(thumb["url"])
    ]
    if thumbs:
        best = max(thumbs, key=lambda thumb: _image_rank(thumb["url"]))
        return ("photo", best["url"], None, False)
    return None


def post_from_info(page_url: str, info: dict) -> Post:
    """Build labels from a yt-dlp info dict.

    yt-dlp currently treats still photos as "no video formats" and drops them.
    The image addresses are already on each slide as thumbnails, so those are
    the photo downloads. Video slides keep their real video file.
    """
    if not isinstance(info, dict):
        raise GrabError(EMPTY_MEDIA)

    chosen: list[tuple[str, str, int | None, bool]] = []
    for entry in _entries(info):
        media = _choose_media(entry)
        if media:
            chosen.append(media)
        if len(chosen) >= _MAX_ITEMS:
            break
    if not chosen:
        raise GrabError(EMPTY_MEDIA)

    photo_total = sum(1 for kind, *_rest in chosen if kind == "photo")
    video_total = sum(1 for kind, *_rest in chosen if kind == "video")
    photo_n = 0
    video_n = 0
    items: list[MediaItem] = []
    for kind, url, duration, has_audio in chosen:
        if kind == "photo":
            photo_n += 1
            label = f"Photo {photo_n} of {photo_total}"
            ext = _extension(url, ".jpg")
            filename = f"photo-{photo_n}-of-{photo_total}{ext}"
            content_type = {
                ".png": "image/png",
                ".webp": "image/webp",
            }.get(ext, "image/jpeg")
        else:
            video_n += 1
            bits = [f"Video {video_n} of {video_total}"]
            if duration is not None:
                bits.append(duration_words(duration))
            if not has_audio:
                bits.append("no audio track")
            label = ", ".join(bits)
            ext = _extension(url, ".mp4")
            filename = f"video-{video_n}-of-{video_total}{ext}"
            content_type = "video/mp4" if ext == ".mp4" else "application/octet-stream"
        items.append(
            MediaItem(
                kind=kind,
                label=label,
                filename=filename,
                source_url=url,
                content_type=content_type,
            )
        )

    shortcode = page_url.rstrip("/").rsplit("/", 1)[-1]
    caption = info.get("description") or ""
    if not isinstance(caption, str):
        caption = ""
    caption = caption.replace("\r\n", "\n").replace("\r", "\n").strip()
    return Post(
        page_url=page_url,
        shortcode=shortcode,
        caption=caption,
        author=_author(info),
        items=tuple(items),
    )


def fetch_post(page_url: str) -> Post:
    """Download metadata for one public post. No Instagram login and no cookies."""
    import yt_dlp
    from yt_dlp.utils import DownloadError

    try:
        with yt_dlp.YoutubeDL(
            {
                "quiet": True,
                "no_warnings": True,
                "skip_download": True,
                "extract_flat": False,
                "noplaylist": False,
                "socket_timeout": 30,
                "retries": 1,
                "extractor_retries": 1,
                "ignoreerrors": False,
            }
        ) as ydl:
            info = ydl.extract_info(page_url, download=False, process=False)
    except DownloadError as exc:
        log.info("yt-dlp could not read %s: %s", page_url, exc)
        raise GrabError(public_fetch_error(exc)) from exc
    except Exception as exc:
        log.info("fetch failed for %s: %s", page_url, exc)
        raise GrabError(public_fetch_error(exc)) from exc

    if not info:
        raise GrabError(public_fetch_error(RuntimeError("empty media response")))
    return post_from_info(page_url, info)


def get_post(raw_url: str) -> Post:
    page_url = parse_post_url(raw_url)
    now = time.time()
    with _cache_lock:
        hit = _cache.get(page_url)
        if hit and now - hit[0] < _CACHE_SECONDS:
            return hit[1]
    post = fetch_post(page_url)
    with _cache_lock:
        _cache[page_url] = (time.time(), post)
        if len(_cache) > 100:
            oldest = sorted(_cache.items(), key=lambda item: item[1][0])[:50]
            for key, _value in oldest:
                _cache.pop(key, None)
    return post


def clear_cache() -> None:
    with _cache_lock:
        _cache.clear()
