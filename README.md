# watch-video

A skill that lets an AI assistant "watch" a short video from a link, then research it. Paste a TikTok, Instagram Reel, Facebook, YouTube or X link. It reads the transcript, the caption, the stats and still frames from the video, then checks how the video performed: views against the creator's usual views (a breakout score), the creator's other breakouts, what people search on the topic, and the top videos on it.

It's free and runs on your own computer. No API keys, no credits.

## Why I built it

I watch a lot of short videos for content research, and I wanted to ask my assistant about them instead of copy-pasting transcripts or paying per video. Most of these videos carry the message in on-screen text, not just speech, so a transcript alone misses half of it. This tool pulls frames at every scene change so the assistant can see the screen too.

Then I wanted to know *why* a video worked, the way paid tools like vidIQ show it, without paying per lookup. So the skill now researches every video it watches, using free public data only.

## What you get

For each link, a folder with:

- `report.md`: creator, date, views, likes, comments, the caption and hashtags, and a timestamped transcript
- `frames/`: still images taken at scene changes, starting with the hook
- a **Research** section in the same report:
  - **Breakout score:** this video's views divided by the creator's median views over their last 30 videos, its rank, and a verdict (2x notable, 3x+ breakout)
  - **The creator's top recent videos**, scored the same way, so you can compare hooks and topics
  - **Topic research:** real YouTube search suggestions and questions on the topic, and the top YouTube videos on it, each scored against its own channel

The assistant reads the report, looks at the frames, and answers: what the video says, whether it worked and why, and ideas you can use.

Research also works on its own: `outliers` (a creator's breakout videos), `search`, `trending` (views per hour), `keywords`, `channels`, and a competitor `watch` list that tracks new uploads and title changes.

## What is in this repo

```
README.md                       this file
skills/watch-and-research/SKILL.md    the skill: how the assistant runs it and reads the results
skills/watch-and-research/video.py    one command: watch, then research
skills/watch-and-research/watch.py    the watching part
skills/watch-and-research/research.py the research part (also runs on its own)
.gitignore                      keeps downloaded videos and the Python env out of the repo
```

## Setup (once)

You need a Mac or Linux computer with Python 3 and an assistant that can run commands on it. This installs everything into one folder, `~/claude-watch`, and nothing system-wide.

```bash
mkdir -p ~/claude-watch && cd ~/claude-watch
python3 -m venv .bootstrap && .bootstrap/bin/pip install uv
UV_PYTHON_INSTALL_DIR=~/claude-watch/.python .bootstrap/bin/uv venv --python 3.12 .venv
.bootstrap/bin/uv pip install --python .venv/bin/python "yt-dlp[default,curl-cffi]" faster-whisper imageio-ffmpeg "av==14.2.0"
cp /path/to/this/repo/skills/watch-and-research/*.py ~/claude-watch/
cat > video <<'SH'
#!/bin/sh
export HF_HOME="$HOME/claude-watch/.models"
exec "$HOME/claude-watch/.venv/bin/python" "$HOME/claude-watch/video.py" "$@"
SH
chmod +x video
```

Then add the `skills/watch-and-research` folder as a skill in your AI assistant. Check your assistant's documentation for how it loads skills.

## Using it

Paste a video link and ask what it says. Or run it yourself:

```bash
~/claude-watch/video "https://www.tiktok.com/@someone/video/123"
~/claude-watch/video "<link>" --no-research        # watch only
~/claude-watch/video research outliers @somechannel # research on its own
```

Watching a TikTok takes about 10 to 25 seconds; the research adds up to a minute. The first run is slower because it downloads the Whisper model.

## Good to know

- Instagram and Facebook sometimes want a login. The script then tries your browser's cookies, so be logged in there. It never asks for a password.
- If a site changes and downloads break, update yt-dlp only. Don't upgrade everything at once: PyAV has to stay at 14.2.0.
- Researching an Instagram creator needs your browser login: add `--browser chrome`.
- YouTube sometimes limits requests. Then some scores show "?".
- Downloaded videos are deleted after 24 hours. Reports and frames stay.
- Downloading videos may go against some platforms' terms. Use it for your own analysis, and never re-post anyone's clips.

## Built with

[yt-dlp](https://github.com/yt-dlp/yt-dlp), YouTube's public search suggestions, [ffmpeg](https://ffmpeg.org/) and [faster-whisper](https://github.com/SYSTRAN/faster-whisper).

## Install with Claude Code

```
claude plugin marketplace add AnaEkman/ekmangtm-skills
claude plugin install watch-video@ekmangtm
```

Or copy the folder under `skills/` into your own skills folder.

## License

Apache License 2.0. You may use, change and share this, including at work and in client projects. Keep the `LICENSE` and `NOTICE` files with any copy you share. See [LICENSE](LICENSE).

## Author

Built by Ana Ekman. Feedback and suggestions welcome through Issues.
