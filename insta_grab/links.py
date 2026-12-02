"""Turn pasted text into a single public Instagram post or reel URL."""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from insta_grab.messages import InvalidLink

_HOSTS = {"instagram.com", "www.instagram.com", "m.instagram.com"}
_SHORT_HOSTS = {"ig.me", "www.ig.me"}
_POST_RE = re.compile(r"/(p|reel|reels|tv)/([A-Za-z0-9_-]+)", re.IGNORECASE)


def parse_post_url(raw: str) -> str:
    """Return a canonical https://www.instagram.com/... URL, or raise InvalidLink."""
    text = (raw or "").strip()
    if not text:
        raise InvalidLink("Paste an Instagram link first.")
    if len(text) > 500:
        raise InvalidLink("That link is too long. Paste only the Instagram post or reel link.")
    if text.lower().startswith("instagram.com") or text.lower().startswith("www.instagram.com"):
        text = "https://" + text
    elif text.lower().startswith("ig.me") or text.lower().startswith("www.ig.me"):
        text = "https://" + text
    if not re.match(r"https?://", text, re.IGNORECASE):
        text = "https://" + text

    parts = urlsplit(text)
    if parts.scheme.lower() not in {"http", "https"}:
        raise InvalidLink("That link is not an Instagram link. Paste a link from instagram.com.")
    host = (parts.hostname or "").lower().rstrip(".")
    if host in _SHORT_HOSTS or (host in _HOSTS and "/share" in (parts.path or "").lower()):
        raise InvalidLink(
            "That is a short Instagram share link. Open it, then copy the post link "
            "from the address bar. The post link contains /p/ or /reel/."
        )
    if host not in _HOSTS:
        raise InvalidLink("That link is not an Instagram link. Paste a link from instagram.com.")

    match = _POST_RE.search(parts.path or "")
    if not match:
        raise InvalidLink(
            "That Instagram link is not a post or reel. "
            "Paste a link that contains /p/ or /reel/."
        )
    kind = match.group(1).lower()
    if kind == "reels":
        kind = "reel"
    shortcode = match.group(2)
    return f"https://www.instagram.com/{kind}/{shortcode}/"
