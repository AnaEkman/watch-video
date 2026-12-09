# watch-video

A skill that lets an AI assistant "watch" a short video from a link. Paste a TikTok, Instagram Reel, Facebook, YouTube or X link, and it reads the transcript, the caption, the stats and still frames from the video, then tells you what it says and shows.

It's free and runs on your own computer. No API keys, no credits.

## Why I built it

I watch a lot of short videos for content research, and I wanted to ask my assistant about them instead of copy-pasting transcripts or paying per video. Most of these videos carry the message in on-screen text, not just speech, so a transcript alone misses half of it. This tool pulls frames at every scene change so the assistant can see the screen too.

## What you get

For each link, a folder with:

- `report.md`: creator, date, views, likes, comments, the caption and hashtags, and a timestamped transcript
- `frames/`: still images taken at scene changes, starting with the hook

The assistant reads the report, looks at the frames, and answers: what the video is, the hook, the main points and any call to action.

## What is in this repo

```
README.md                       this file
skills/watch-video/SKILL.md     the skill: how the assistant runs it and reads the results
skills/watch-video/watch.py     the script
.gitignore                      keeps downloaded videos and the Python env out of the repo
```

## Setup (once)

You need a Mac or Linux computer with Python 3 and an assistant that can run commands on it. This installs everything into one folder, `~/claude-watch`, and nothing system-wide.

```bash
mkdir -p ~/claude-watch && cd ~/claude-watch
python3 -m venv .bootstrap && .bootstrap/bin/pip install uv
UV_PYTHON_INSTALL_DIR=~/claude-watch/.python .bootstrap/bin/uv venv --python 3.12 .venv
.bootstrap/bin/uv pip install --python .venv/bin/python "yt-dlp[default,curl-cffi]" faster-whisper imageio-ffmpeg "av==14.2.0"
cp /path/to/this/repo/skills/watch-video/watch.py ~/claude-watch/watch.py
cat > watch <<'SH'
#!/bin/sh
export HF_HOME="$HOME/claude-watch/.models"
exec "$HOME/claude-watch/.venv/bin/python" "$HOME/claude-watch/watch.py" "$@"
SH
chmod +x watch
```

Then add the `skills/watch-video` folder as a skill in your AI assistant. Check your assistant's documentation for how it loads skills.

## Using it

Paste a video link and ask what it says. Or run it yourself:

```bash
~/claude-watch/watch "https://www.tiktok.com/@someone/video/123"
```

A TikTok takes about 10 to 25 seconds. The first run is slower because it downloads the Whisper model.

## Good to know

- Instagram and Facebook sometimes want a login. The script then tries your browser's cookies, so be logged in there. It never asks for a password.
- If a site changes and downloads break, update yt-dlp only. Don't upgrade everything at once: PyAV has to stay at 14.2.0.
- Downloaded videos are deleted after 24 hours. Reports and frames stay.
- Downloading videos may go against some platforms' terms. Use it for your own analysis, and never re-post anyone's clips.

## Built with

[yt-dlp](https://github.com/yt-dlp/yt-dlp), [ffmpeg](https://ffmpeg.org/) and [faster-whisper](https://github.com/SYSTRAN/faster-whisper).

## Author

Built by Ana Ekman. Feedback and suggestions welcome through Issues.
