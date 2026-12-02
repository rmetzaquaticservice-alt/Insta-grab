"""The single Insta Grab page. Text carries every fact. Nothing depends on a picture."""

from __future__ import annotations

from html import escape
from urllib.parse import urlencode

from insta_grab.extract import Post
from insta_grab.messages import PERMISSION_NOTE


def _download_href(page_url: str, index: int) -> str:
    return "/download?" + urlencode({"post": page_url, "item": str(index)})


def _zip_href(page_url: str) -> str:
    return "/download-all?" + urlencode({"post": page_url})


def render_results(post: Post) -> str:
    chunks: list[str] = []
    if post.author:
        chunks.append(f"<p>From {escape(post.author)}.</p>")
    chunks.append("<h2>Caption</h2>")
    if post.caption:
        chunks.append(f'<p id="caption">{escape(post.caption)}</p>')
        chunks.append('<p><button type="button" id="copy-caption">Copy caption</button></p>')
    else:
        chunks.append("<p>This post has no caption.</p>")

    count = len(post.items)
    file_word = "file" if count == 1 else "files"
    chunks.append("<h2>Media in this post</h2>")
    chunks.append("<p>Items are in the same order as the post.</p>")
    chunks.append(
        f'<p><a class="button" href="{escape(_zip_href(post.page_url))}">'
        f"Download all {count} {file_word} as a zip</a></p>"
    )
    chunks.append("<ul>")
    for index, item in enumerate(post.items):
        label = escape(item.label)
        href = escape(_download_href(post.page_url, index))
        filename = escape(item.filename)
        chunks.append(
            "<li>"
            f"<p>{label}</p>"
            f'<p><a class="button" href="{href}" download="{filename}">Download {label.lower()}</a></p>'
            "</li>"
        )
    chunks.append("</ul>")
    return "\n".join(chunks)


def render_page(*, post: Post | None = None, error: str | None = None, pasted: str = "") -> str:
    if error:
        title = "Problem — Insta Grab"
        status = error
    elif post:
        title = f"{post.summary} — Insta Grab"
        status = post.summary
    else:
        title = "Insta Grab"
        status = ""

    results = render_results(post) if post else ""
    invalid = "true" if error else "false"
    described_by = "url-help status" if error else "url-help"
    value = escape(pasted, quote=True)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape(title)}</title>
  <meta name="description" content="Download photos and videos from a public Instagram post or reel you have permission to save.">
  <link rel="stylesheet" href="/static/app.css">
</head>
<body>
  <a class="skip" href="#main">Skip to content</a>
  <main id="main">
    <h1>Insta Grab</h1>
    <p class="notice">{escape(PERMISSION_NOTE)}</p>
    <p>Paste a public Instagram post or reel link, then press Get media. Insta Grab lists every photo and video with a text label and a download button. It does not log in to Instagram.</p>
    <form id="grab-form" method="post" action="/">
      <p>
        <label for="post-url">Instagram post or reel link</label>
        <input id="post-url" name="url" type="text" inputmode="url" autocapitalize="off" autocomplete="off" spellcheck="false" enterkeyhint="go" value="{value}" aria-invalid="{invalid}" aria-describedby="{described_by}">
      </p>
      <p id="url-help">Paste the whole link. It usually contains /p/ or /reel/.</p>
      <p><button type="submit">Get media</button></p>
    </form>
    <p id="status" role="status" aria-live="polite" aria-atomic="true">{escape(status)}</p>
    <div id="results">{results}</div>
  </main>
  <script src="/static/app.js"></script>
</body>
</html>
"""
