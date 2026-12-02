# Insta Grab

Insta Grab is a small web page for saving photos and videos from a **public** Instagram post or reel. Paste the link, press **Get media**, and the page lists each file in plain text. Example: “Video 1 of 3, 24 seconds”. Each file has its own download button, and there is a **Download all** zip. The caption is shown as text with a **Copy caption** button.

Use it for posts you own or have permission to share. Insta Grab does not log in to Instagram and it does not store a password.

It is built for a screen reader: one labeled text box, buttons that work from the keyboard, a visible focus ring, large text, high contrast, and a live region that announces the result.

## Open it

A public copy is at [https://fleet-draco-4kqw5w7.tmp.now](https://fleet-draco-4kqw5w7.tmp.now).

That address works in Safari on an iPad. It was deployed without a Vercel login, so it expires about one hour after 02:59 UTC on 2 December 2026 unless the deployment is claimed in Vercel. For an address that stays up, follow the numbered steps under “Put it on the internet”.

## Run it on this computer

One command, from this folder:

```sh
sh start.sh
```

Then open [http://127.0.0.1:8000](http://127.0.0.1:8000).

`start.sh` creates a virtual environment, installs the requirements, and starts the app. Leave that window open while you use the page. Stop it with Ctrl+C.

To run the tests:

```sh
.venv/bin/python -m unittest discover -s tests
```

## Put it on the internet

The simplest free host for this app is [Vercel](https://vercel.com). The Hobby plan is free. Streamed downloads are not limited to the usual 4.5 MB function body, which matters because a zip of a carousel is often larger than that.

1. Create a free account at [https://vercel.com](https://vercel.com).
2. On the dashboard, choose **Add New…** then **Project**.
3. Import this Git repository. If Vercel asks you to install its GitHub app, approve it for this repo.
4. Leave the framework as **Flask**. Do not add a build command. The start file is `app.py`.
5. Choose **Deploy**.
6. When the deploy finishes, open the `*.vercel.app` address. That address is the app. It works in Safari on an iPad.
7. If a later visit shows a Vercel login wall, open the project, go to **Settings**, then **Deployment Protection**, and turn protection off for production. The page has to be public so it can be opened without a Vercel account.

The app reads the port from the `PORT` environment variable, which Vercel sets for you. A fetch or zip that runs longer than 60 seconds will stop. After you deploy from a signed-in Hobby project, you can raise `maxDuration` in `vercel.json` up to 300.

A Docker host works too. The included `Dockerfile` starts the same app:

1. Create a free account on a host that runs Docker web services (for example Fly.io).
2. Install that host’s command-line tool and log in.
3. From this folder, launch the Dockerfile and deploy it.
4. Open the `https://` address the host prints.

## How the fetcher works, and how to update it

Instagram changes their website often. A public link that works today can fail after Instagram changes the page, until the fetcher is updated.

Insta Grab uses **[yt-dlp](https://github.com/yt-dlp/yt-dlp)** on the server. yt-dlp is a maintained open-source downloader. No Instagram account is configured.

On 2 December 2026 the sample carousel `https://www.instagram.com/p/DgGch51EllN/` was checked with two tools:

- **gallery-dl 1.32.21** was redirected to Instagram’s login page and returned nothing.
- **yt-dlp 2026.11.23** returned the caption, 8 photos, and 1 video with no login.

yt-dlp still reports “No video formats found” for still photos and would skip them. Insta Grab keeps the image addresses yt-dlp already collected for those slides, and it downloads the real video file for video slides. When a video file has no audio track, the label says so.

When a public post that used to work starts failing:

1. Open a terminal in this folder.
2. Run `python3 -m pip install -U "yt-dlp[default]"`.
3. Stop the app and start it again with `sh start.sh`.

On Vercel, commit the updated `requirements.txt` (or redeploy so the install step runs again) and deploy. New yt-dlp releases are listed at [https://github.com/yt-dlp/yt-dlp/releases](https://github.com/yt-dlp/yt-dlp/releases).

The `default` extra installs `curl_cffi`, which lets yt-dlp impersonate a normal browser. That is more reliable from a hosted server than a plain data-center request.

## Limits

- Public posts and reels only. Private accounts, and posts Instagram will not show to a logged-out visitor, stop with a plain error. Ask the owner for the file.
- There is no Instagram login and no saved cookie.
- Stories and profile grids are not supported. The link needs `/p/`, `/reel/`, or `/tv/`.
- A short `instagram.com/share/…` link is not opened. Open it, then copy the post link from the address bar.
- The zip stops if the files together are larger than 250 MB. Download the files one at a time in that case.
- Instagram’s file addresses expire. Pressing a download button reads the post again if the saved copy is more than 10 minutes old.
- Hosted copies can still be blocked by Instagram even when the same link works on a home computer. The error tells you when that happens.
- This tool does not bypass a private account.

## Privacy

The server does not have an account database. It keeps a post’s file addresses in memory for about 10 minutes so the download buttons stay fast, then drops them. It does not write captions or media to disk except a temporary zip that is deleted after it is sent.
