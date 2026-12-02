"""Plain-language messages shown to the person using the app."""

BLOCKED = (
    "This post is private, or Instagram blocked the request. "
    "Insta Grab only works with public posts and does not log in. "
    "Ask the owner for the file."
)

GENERIC_FETCH = (
    "Instagram did not return this post. It may be private, or Instagram may have blocked the request. "
    "Insta Grab only works with public posts and does not log in. "
    "Ask the owner for the file."
)

EMPTY_MEDIA = (
    "Instagram did not include a photo or video for this post. "
    "Ask the owner for the file."
)

FILE_MISSING = (
    "Instagram did not return that file. Press Get media again. "
    "If it still fails, the post may be private or Instagram may have blocked the request. "
    "Ask the owner for the file."
)

TOO_LARGE = (
    "These files are too large to zip here. "
    "Download them one at a time, or ask the owner for the file."
)

RATE_LIMIT = "Too many requests. Wait a minute and try again."

PERMISSION_NOTE = "Use Insta Grab for posts you own or have permission to share."


class GrabError(Exception):
    """A problem we can explain in one plain sentence."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class InvalidLink(GrabError):
    """The pasted text is not a public post or reel link."""


def public_fetch_error(exc: BaseException) -> str:
    text = f"{type(exc).__name__}: {exc}".lower()
    markers = (
        "login",
        "private",
        "restricted",
        "rate-limit",
        "rate limit",
        "empty media",
        "not available",
        "blocked",
        "consent",
        "only available for registered",
        "requested content",
        "redirected to the login",
    )
    if any(marker in text for marker in markers):
        return BLOCKED
    return GENERIC_FETCH
