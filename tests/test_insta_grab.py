"""Unit tests that do not call Instagram."""

from __future__ import annotations

import base64
import json
import unittest
from urllib.parse import urlencode

from app import app
from insta_grab.extract import Post, duration_words, host_ok, post_from_info, summarize
from insta_grab.links import parse_post_url
from insta_grab.messages import PERMISSION_NOTE, InvalidLink
from insta_grab.page import render_page, render_results


def _efg(payload: dict) -> str:
    raw = base64.b64encode(json.dumps(payload).encode()).decode()
    return urlencode({"efg": raw})


def _cdn(path: str, query: str = "") -> str:
    url = f"https://scontent.cdninstagram.com{path}"
    if query:
        url += "?" + query
    return url


class LinkTests(unittest.TestCase):
    def test_post_and_reel_links(self):
        self.assertEqual(
            parse_post_url("https://www.instagram.com/p/DgGch51EllN/"),
            "https://www.instagram.com/p/DgGch51EllN/",
        )
        self.assertEqual(
            parse_post_url("instagram.com/reel/AbC_123-x/?igsh=tracking"),
            "https://www.instagram.com/reel/AbC_123-x/",
        )
        self.assertEqual(
            parse_post_url("https://www.instagram.com/SomeName/reels/AbC/"),
            "https://www.instagram.com/reel/AbC/",
        )
        self.assertEqual(
            parse_post_url("https://m.instagram.com/tv/AbC/"),
            "https://www.instagram.com/tv/AbC/",
        )

    def test_rejects_other_sites_and_profiles(self):
        with self.assertRaises(InvalidLink):
            parse_post_url("")
        with self.assertRaises(InvalidLink):
            parse_post_url("https://example.com/p/AbC/")
        with self.assertRaises(InvalidLink):
            parse_post_url("https://instagram.com.evil.com/p/AbC/")
        with self.assertRaises(InvalidLink):
            parse_post_url("https://www.instagram.com/someuser/")
        with self.assertRaises(InvalidLink):
            parse_post_url("https://www.instagram.com/share/p/AbC/")


class MediaTests(unittest.TestCase):
    def test_duration_words(self):
        self.assertEqual(duration_words(1), "1 second")
        self.assertEqual(duration_words(24), "24 seconds")
        self.assertEqual(duration_words(60), "1 minute")
        self.assertEqual(duration_words(61), "1 minute 1 second")
        self.assertEqual(duration_words(125), "2 minutes 5 seconds")

    def test_host_allowlist(self):
        self.assertTrue(host_ok("https://scontent.cdninstagram.com/v/a.jpg"))
        self.assertTrue(host_ok("https://video.fbcdn.net/v/a.mp4"))
        self.assertFalse(host_ok("http://scontent.cdninstagram.com/v/a.jpg"))
        self.assertFalse(host_ok("https://evilcdninstagram.com/a.jpg"))
        self.assertFalse(host_ok("https://cdninstagram.com.evil.com/a.jpg"))
        self.assertFalse(host_ok("https://user:pass@scontent.cdninstagram.com/a.jpg"))
        self.assertFalse(host_ok("https://169.254.169.254/latest/meta-data"))

    def test_carousel_labels_photos_and_silent_video(self):
        video = _cdn("/o1/v/clip.mp4", _efg({"duration_s": 24}))
        original = _cdn("/v/full.jpg", "stp=dst-jpegr_e35_tt6")
        small = _cdn("/v/full.jpg", "stp=dst-jpegr_e35_s640x640_tt6")
        cropped = _cdn("/v/full.jpg", "stp=c10.0.100.100a_dst-jpegr_e35_tt6")
        info = {
            "_type": "playlist",
            "description": "Hello & welcome",
            "channel": "sandiegocenterfortheblind",
            "entries": [
                {"thumbnails": [{"url": small}, {"url": cropped}, {"url": original}]},
                {"thumbnails": [{"url": original}]},
                {
                    "formats": [
                        {
                            "url": _cdn("/dash.mp4", _efg({"duration_s": 99})),
                            "format_id": "dash-1",
                            "format_note": "DASH video",
                            "acodec": "none",
                            "height": 1080,
                            "tbr": 2000,
                        },
                        {"url": video, "format_id": "0", "acodec": "none", "height": 720, "tbr": 100},
                    ]
                },
            ],
        }
        post = post_from_info("https://www.instagram.com/p/AbC/", info)
        self.assertEqual(
            [item.label for item in post.items],
            [
                "Photo 1 of 2",
                "Photo 2 of 2",
                "Video 1 of 1, 24 seconds, no audio track",
            ],
        )
        self.assertEqual(post.items[0].source_url, original)
        self.assertEqual(post.items[2].source_url, video)
        self.assertEqual(post.caption, "Hello & welcome")
        self.assertEqual(post.author, "sandiegocenterfortheblind")
        self.assertEqual(post.summary, "Found 3 items: 2 photos and 1 video.")

    def test_video_with_audio_is_preferred(self):
        loud = _cdn("/loud.mp4", _efg({"duration_s": 7}))
        info = {
            "description": "",
            "channel": "not a valid author!",
            "formats": [
                {
                    "url": _cdn("/silent.mp4"),
                    "format_id": "dash-9",
                    "format_note": "DASH video",
                    "acodec": "none",
                    "height": 1440,
                    "tbr": 3000,
                },
                {"url": loud, "format_id": "1", "acodec": "mp4a.40.2", "height": 720, "tbr": 50},
            ],
        }
        post = post_from_info("https://www.instagram.com/reel/Zz9/", info)
        self.assertEqual(post.items[0].label, "Video 1 of 1, 7 seconds")
        self.assertEqual(post.items[0].source_url, loud)
        self.assertEqual(post.author, "")
        self.assertEqual(post.caption, "")
        self.assertEqual(summarize(post.items), "Found 1 item: 1 video.")

    def test_rejects_non_cdn_addresses(self):
        info = {"thumbnails": [{"url": "https://example.com/secret.jpg"}]}
        with self.assertRaises(Exception):
            post_from_info("https://www.instagram.com/p/AbC/", info)


class PageTests(unittest.TestCase):
    def test_home_is_labeled_and_live(self):
        html = render_page()
        self.assertIn('lang="en"', html)
        self.assertIn('<label for="post-url">Instagram post or reel link</label>', html)
        self.assertIn('aria-live="polite"', html)
        self.assertIn(PERMISSION_NOTE, html)
        self.assertIn(">Get media</button>", html)
        self.assertNotIn("<img", html)

    def test_caption_is_escaped_and_copy_button_is_present(self):
        post = Post(
            page_url="https://www.instagram.com/p/AbC/",
            shortcode="AbC",
            caption='Hello <script>alert("x")</script> & friends',
            author="ray.metz",
            items=(),
        )
        # An empty item list is not produced by the extractor, but the renderer
        # must still escape caption text.
        html = render_results(post)
        self.assertIn("Hello &lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt; &amp; friends", html)
        self.assertNotIn("<script>alert", html)
        self.assertIn("Copy caption", html)
        self.assertIn("From ray.metz.", html)

    def test_json_and_html_results(self):
        client = app.test_client()
        sample = Post(
            page_url="https://www.instagram.com/p/AbC/",
            shortcode="AbC",
            caption="Day 3",
            author="example.user",
            items=tuple(),
        )

        from insta_grab import extract

        original = extract.get_post
        extract.get_post = lambda raw: sample
        # app imported get_post by name, so patch the app module too.
        import app as app_module

        app_module.get_post = lambda raw: sample
        try:
            html = client.post("/", data={"url": "https://www.instagram.com/p/AbC/"})
            self.assertEqual(html.status_code, 200)
            page = html.get_data(as_text=True)
            self.assertIn("Found 0 items.", page)
            self.assertIn("Day 3", page)
            self.assertIn('aria-live="polite"', page)

            js = client.post(
                "/",
                data={"url": "https://www.instagram.com/p/AbC/"},
                headers={"Accept": "application/json"},
            )
            data = js.get_json()
            self.assertTrue(data["ok"])
            self.assertEqual(data["summary"], "Found 0 items.")
            self.assertIn("Copy caption", data["results_html"])
        finally:
            extract.get_post = original
            app_module.get_post = original

    def test_bad_link_is_plain_text(self):
        client = app.test_client()
        response = client.post(
            "/",
            data={"url": "https://example.com/p/nope/"},
            headers={"Accept": "application/json"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("not an Instagram link", response.get_json()["error"])


if __name__ == "__main__":
    unittest.main()
