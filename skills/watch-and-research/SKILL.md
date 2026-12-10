---
name: watch-and-research
description: Watch any TikTok, Instagram, Facebook, YouTube or X video from a link (transcript, caption, stats, frames), then research it like vidIQ - how it performed against the creator's usual views, the creator's other breakouts, what people search on the topic, and the top videos on that topic. Also runs research on its own (breakout videos, trending, keywords, niche channels, competitor watchlist). Free and local. Use whenever the user pastes a video link, asks what a video says or why it worked, or asks what's working in a niche.
---

# Watch and research (free, local vidIQ-style research)

One skill, two steps: **watch** the video, then **research** it. Everything is free (yt-dlp, ffmpeg, local Whisper, YouTube search suggestions). No API keys, no credits.

## Where it works

Needs a shell on the user's own computer. The setup lives in `~/claude-watch/` (Python env, Whisper model). Cloud sandboxes usually can't reach TikTok or YouTube; say so in one line.

## Main command: watch, then research

```
~/claude-watch/video "<link>" --topic "<2-4 word topic>"
```

- Prints `REPORT: <path>`. Read that one file: it has the video report (stats, caption, transcript, frame list) and then a **Research** section.
- Open the frame images listed in the report to see what's on screen; the first frame is the hook.
- `--topic` is optional. Without it, the tool uses the video's tags; if there are none, the report says so: pick the topic from the transcript and run the two topic commands below.
- Options: `--frames N`, `--model small` (Whisper size), `--n 30` (creator videos to compare), `--no-research` (watch only), `--browser chrome` (needed for Instagram creator research and some login-only videos; it reads the browser's login, which can show a Keychain prompt on a Mac, so only use it when needed).

### What the Research section gives

1. **How this video did:** its views divided by the creator's median views over their recent videos (breakout score), its rank, and a verdict. Under 7 days old means still growing.
2. **The creator's top recent videos** with scores: compare hooks and topics with the watched video.
3. **Topic research:** real YouTube searches on the topic, questions people ask, and the top YouTube videos on it scored against their own channels.

## The numbers

- **Score** = views / creator's median. 2x notable, 3x+ breakout, under 1x underperformed. A small creator's 5x matters more than a big creator's normal day.
- **VPH** = views per hour since posting (what "trending" ranks by).
- **Eng.** = (likes + comments) / views. Real creators 3-12%; under 1% often a re-upload or content farm.
- "?" means that number wasn't fetched (limits on how many channels/videos get checked, or YouTube rate limiting).

## Research on its own

```
~/claude-watch/video research <command> ...
```

| The user asks | Run |
|---|---|
| What's breaking out for a creator | `outliers @handle` (YouTube), `outliers tiktok:@handle`, `outliers instagram:handle --browser chrome`. Add `--shorts` for YouTube Shorts. |
| Best videos on a topic | `search "<topic>" --n 15 --channels 8` |
| What's hot right now | `trending "<topic>" --window week` (hour, today, week, month, year) |
| Title / keyword ideas | `keywords "<topic>"` (short seeds work best) |
| Channels in a niche | `channels "<niche>" --n 10` |
| Track competitors | `watch add @a tiktok:@b`, then `watch check` (new uploads, momentum, title changes) |

Filters on outliers/search/trending: `--min-views N`, `--min-er 0.02`, `--within 30` (days).
Research reports go to `~/claude-watch/research-reports/` (`.md` + `.csv`).

## How to answer

Lead with the answer: what the video says and shows, whether it worked (score), and why (hook, topic, format) compared with the creator's breakouts. Then give 3-5 concrete ideas the user can use for their own posts (titles, hooks, angles from the searches). Keep it short; link the report path.

## Rules

- Private analysis only. Never re-post or re-upload anyone's clips.
- Logins only through browser cookies (`--browser`); never ask for a password.
- If downloads break, update yt-dlp only. Never upgrade all packages: PyAV must stay at 14.2.0.
