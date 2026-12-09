---
name: watch-video
description: Watch a TikTok, Instagram, Facebook, YouTube or X video from a link (or a local video file) for free, locally: transcript, caption, stats and still frames. Use whenever the user pastes a video link or asks what a video says or shows.
---

# Watch a video from a link (free, local)

Use this when the user pastes a TikTok, Instagram Reel, Facebook video, YouTube Short or X video link, or a video file, and wants to know what it says or shows. Everything runs on the user's own computer with free open-source tools: yt-dlp downloads, ffmpeg pulls frames, faster-whisper transcribes. No API keys, no credits.

## Where it works

- It needs a shell on the user's own computer (a desktop coding session or similar). Cloud sandboxes usually can't reach TikTok or Instagram, so don't try it there; say so in one line.
- Tools live in `~/claude-watch/`: launcher `watch`, script `watch.py`, Python env `.venv`, Whisper model kept inside the folder. If that folder is missing, run the setup in the README first.

## Steps

1. Run:
   ```bash
   ~/claude-watch/watch "<LINK>"
   ```
   Options: `--frames 12` (cap on stills; default 6 to 16, taken at scene changes plus fill-ins so no ~6s stretch is missed, first frame is the hook), `--even` (evenly spaced instead), `--model medium` (better transcript for noisy audio, slower), `--browser chrome` (use that browser's login), `--no-transcribe` (use the platform's own captions instead of Whisper; faster but they garble names), `--keep-hours 0` (don't auto-delete; by default downloaded videos older than 24h are deleted, reports and frames stay).
   A TikTok takes about 10 to 25 seconds.
2. The script prints `REPORT: <path>`. Read that `report.md`. It has creator, date, views/likes/comments, the post caption and hashtags, the timestamped transcript and the list of frame images.
3. **Look at the frames.** Open at least 4 to 6 frame images spread across the video (all of them for short videos). Note on-screen text, who is on camera, setting, b-roll and hook visuals. Many short videos carry the message in on-screen text, not speech.
   - **Zoom on a moment:** if on-screen text is too small or something flashes between frames, grab big frames at exact seconds from the downloaded file (path is the report's "Video file" line):
     `~/claude-watch/watch "<VIDEO FILE>" --at 3.5,12`
   - Whisper mishears jargon and names (e.g. "clod code" for Claude Code). Fix obvious ones using the caption, on-screen text and context, and don't quote a garbled line as if it were exact.
   - Transcript lines marked **(unsure)** may be Whisper guessing over music or silence. Don't quote them; rely on frames and caption there.
4. Answer. Default shape: one line on what the video is (length, creator, format), the main argument or story, the hook (first 3 seconds: what's said and shown), key points, any call to action. Flag the creator's factual claims as theirs and unverified unless you check them.
5. Don't paste the whole transcript unless asked. Don't republish or re-upload the video. Keep files only in `~/claude-watch/videos/`; offer to delete them if the folder gets big.

## When the download fails

- **Instagram or Facebook "login required" / "empty media response":** the script already retries with browser cookies (Chrome, then Safari, Firefox, Edge, Brave). If it still fails, ask the user to open the link once in their browser while logged in, then run again with `--browser chrome`. On a Mac, the first cookie read may show a Keychain prompt; the user clicks "Allow".
- **"Unsupported URL" or odd errors:** update yt-dlp only, which fixes most breakages after platform changes. Never upgrade all packages at once: PyAV must stay at 14.2.0 (newer PyAV breaks faster-whisper 1.2.1 with "unexpected keyword argument 'metadata_errors'").
  `cd ~/claude-watch && .bootstrap/bin/uv pip install --python .venv/bin/python -U "yt-dlp[default,curl-cffi]"`
- **Photo carousel / slideshow posts:** no video is written. Say so and ask for screenshots.
- **Private videos** won't work unless the user's logged-in account can see them.

## Rules

- Use the user's login only through their browser cookies. Never ask for a password.
- Terms of service: downloading may break some platforms' terms. It's for private analysis only; never re-post the clips.
- Never comment on anyone's accent or similar personal traits when describing a video.
