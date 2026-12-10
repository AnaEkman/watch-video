#!/usr/bin/env python3
"""watch.py - let Claude "watch" a TikTok / Instagram / Facebook / YouTube link or a local video.

Free and local: yt-dlp downloads, ffmpeg pulls still frames, faster-whisper transcribes.
Writes a folder with report.md (metadata, caption, transcript, frame list) and frames/*.jpg.

Usage:
  python watch.py URL_OR_FILE [--out DIR] [--frames N] [--model small]
                  [--browser chrome|safari|firefox|edge|brave] [--no-transcribe]
"""
import argparse, glob, json, os, re, shutil, subprocess, sys, time
from pathlib import Path


def ffmpeg_exe():
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        sys.exit("ffmpeg not found. Run: pip install imageio-ffmpeg")


def fmt_ts(sec):
    sec = max(0, float(sec or 0))
    return f"{int(sec // 60):02d}:{sec % 60:04.1f}"


def probe_duration(ffmpeg, path):
    out = subprocess.run([ffmpeg, "-i", str(path)], capture_output=True, text=True).stderr
    m = re.search(r"Duration: (\d+):(\d+):(\d+\.?\d*)", out)
    if not m:
        return 0.0
    h, mi, s = m.groups()
    return int(h) * 3600 + int(mi) * 60 + float(s)


LOGIN_HINTS = ("login", "log in", "sign in", "cookies", "rate-limit", "private", "not available",
               "empty media response", "requested content is not available")


def download(url, workdir, ffmpeg, browser=None):
    """Download with yt-dlp. Retries once with the user's browser cookies if the site wants a login."""
    import yt_dlp

    def attempt(use_browser):
        opts = {
            "outtmpl": str(workdir / "video.%(ext)s"),
            "format": "bv*[height<=720]+ba/b[height<=720]/bv*+ba/b",
            "merge_output_format": "mp4",
            "ffmpeg_location": ffmpeg,
            "writeinfojson": True,
            "writesubtitles": True,
            "writeautomaticsub": True,
            "subtitleslangs": ["en.*", "en", "-live_chat"],
            "subtitlesformat": "vtt/best",
            "quiet": True,
            "noprogress": True,
            "no_warnings": True,
            "noplaylist": True,
            "ignoreerrors": False,
        }
        if use_browser:
            opts["cookiesfrombrowser"] = (use_browser,)
        with yt_dlp.YoutubeDL(opts) as ydl:
            try:
                return ydl.extract_info(url, download=True)
            except yt_dlp.utils.DownloadError as e:
                # Subtitles failing should not kill the whole run.
                if "subtitle" in str(e).lower():
                    opts["writesubtitles"] = opts["writeautomaticsub"] = False
                    with yt_dlp.YoutubeDL(opts) as ydl2:
                        return ydl2.extract_info(url, download=True)
                raise

    try:
        return attempt(browser), browser
    except Exception as e:
        msg = str(e).lower()
        if browser or not any(h in msg for h in LOGIN_HINTS):
            raise
        last = e
        for b in ("chrome", "safari", "firefox", "edge", "brave"):
            try:
                print(f"[watch] site wants a login, retrying with {b} cookies...", file=sys.stderr)
                return attempt(b), b
            except Exception as e2:
                last = e2
        raise last


def vtt_to_segments(path):
    segs, cur_start, buf = [], None, []
    ts_re = re.compile(r"(\d+:)?(\d+):(\d+\.\d+)\s*-->")
    for line in Path(path).read_text(encoding="utf-8", errors="ignore").splitlines():
        m = ts_re.match(line.strip())
        if m:
            if cur_start is not None and buf:
                segs.append((cur_start, " ".join(buf)))
            h = int((m.group(1) or "0:")[:-1])
            cur_start = h * 3600 + int(m.group(2)) * 60 + float(m.group(3))
            buf = []
        elif line.strip() and not line.startswith(("WEBVTT", "Kind:", "Language:", "NOTE")) and cur_start is not None:
            txt = re.sub(r"<[^>]+>", "", line).strip()
            if txt and (not buf or buf[-1] != txt):
                buf.append(txt)
    if cur_start is not None and buf:
        segs.append((cur_start, " ".join(buf)))
    # collapse rolling duplicate caption lines
    out = []
    for s, t in segs:
        if out and (t == out[-1][1] or t.startswith(out[-1][1])):
            out[-1] = (out[-1][0], t)
        else:
            out.append((s, t))
    return out


def transcribe(video, model_name):
    from faster_whisper import WhisperModel
    model = WhisperModel(model_name, device="cpu", compute_type="int8")
    segments, info = model.transcribe(str(video), vad_filter=True, beam_size=1)
    segs = []
    for s in segments:
        t = s.text.strip()
        if not t:
            continue
        # Whisper invents words over music/silence; flag shaky lines so Claude leans on frames instead.
        if s.no_speech_prob > 0.6 or s.avg_logprob < -1.0 or s.compression_ratio > 2.4:
            t = "(unsure) " + t
        segs.append((s.start, t))
    return segs, info.language


def scene_times(ffmpeg, video, threshold=0.27):
    """Timestamps where the picture changes (ffmpeg scene detection)."""
    r = subprocess.run([ffmpeg, "-hide_banner", "-i", str(video), "-vf",
                        f"select='gt(scene,{threshold})',showinfo", "-an", "-f", "null", "-"],
                       capture_output=True, text=True)
    return [float(x) for x in re.findall(r"pts_time:(\d+\.?\d*)", r.stderr)]


def grab(ffmpeg, video, t, name, width=512):
    subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", str(video),
                    "-frames:v", "1", "-vf", f"scale={width}:-2", "-q:v", "4", str(name)], check=False)
    return name.exists()


def pick_times(ffmpeg, video, duration, n, even=False):
    if n <= 0:
        n = int(min(16, max(6, duration / 4)))  # 6 to 16 frames
    if even:
        return [duration * (i + 0.5) / n for i in range(n)]
    times = [min(0.5, duration / 2)]  # always the hook
    for t in scene_times(ffmpeg, video):
        if t - times[-1] >= 1.0 and t < duration - 0.3:  # drop near-duplicate cuts
            times.append(t + 0.3)  # just after the cut, so the new shot is settled
    # fill long gaps (talking heads have few cuts) so no stretch over ~6s goes unseen
    filled = []
    edges = times + [duration]
    for a, b in zip(edges, edges[1:]):
        filled.append(a)
        gap = b - a
        k = int(gap // 6)
        filled += [a + gap * (j + 1) / (k + 1) for j in range(k)]
    if len(filled) > n:  # thin out evenly, keep the hook
        step = (len(filled) - 1) / (n - 1)
        filled = [filled[round(i * step)] for i in range(n)]
    return sorted(set(round(t, 2) for t in filled))


def extract_frames(ffmpeg, video, outdir, duration, n, even=False, at=None):
    outdir.mkdir(exist_ok=True)
    if duration <= 0:
        duration = 10.0
    frames = []
    if at:  # exact moments, bigger images for reading small on-screen text
        for t in at:
            name = outdir / f"at_{fmt_ts(t).replace(':', 'm')}s.jpg"
            if grab(ffmpeg, video, t, name, width=1080):
                frames.append((t, name))
        return frames
    for i, t in enumerate(pick_times(ffmpeg, video, duration, n, even)):
        name = outdir / f"frame_{i + 1:02d}_{fmt_ts(t).replace(':', 'm')}s.jpg"
        if grab(ffmpeg, video, t, name):
            frames.append((t, name))
    return frames


def cleanup(parent, hours=24):
    """Delete downloaded videos older than `hours`; keep reports and frames."""
    cutoff = time.time() - hours * 3600
    for p in Path(parent).glob("*/video.*"):
        try:
            if p.stat().st_mtime < cutoff:
                p.unlink()
        except OSError:
            pass


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", help="video URL or local video file")
    ap.add_argument("--out", default=str(Path.home() / "claude-watch" / "videos"), help="parent output folder")
    ap.add_argument("--frames", type=int, default=0, help="number of frames (0 = auto)")
    ap.add_argument("--model", default="small", help="whisper model: tiny, base, small, medium, large-v3")
    ap.add_argument("--browser", default=None, help="use this browser's login cookies (chrome, safari, firefox, edge, brave)")
    ap.add_argument("--no-transcribe", action="store_true", help="skip Whisper, use platform captions only (faster)")
    ap.add_argument("--even", action="store_true", help="evenly spaced frames instead of scene changes")
    ap.add_argument("--at", default=None, help="only grab big frames at these seconds, e.g. 3.5,12 (works on a video already downloaded)")
    ap.add_argument("--keep-hours", type=float, default=24, help="delete downloaded videos older than this (0 = keep)")
    a = ap.parse_args()

    ffmpeg = ffmpeg_exe()
    if a.at:
        at = [float(x) for x in a.at.split(",") if x.strip()]
        src = Path(a.source).expanduser()
        if not src.exists():
            sys.exit("--at needs a video file path (use the 'Video file' line from report.md)")
        outdir = src.parent / "frames"
        for t, p in extract_frames(ffmpeg, src, outdir, probe_duration(ffmpeg, src), 0, at=at):
            print(f"FRAME [{fmt_ts(t)}]: {p}")
        return
    if a.keep_hours > 0:
        cleanup(Path(a.out).expanduser(), a.keep_hours)
    is_file = Path(a.source).expanduser().exists()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    workdir = Path(a.out).expanduser() / stamp
    workdir.mkdir(parents=True, exist_ok=True)

    info, used_browser = {}, None
    if is_file:
        video = Path(a.source).expanduser().resolve()
    else:
        try:
            info, used_browser = download(a.source, workdir, ffmpeg, a.browser)
        except Exception as e:
            print(f"[watch] DOWNLOAD FAILED: {e}", file=sys.stderr)
            print("[watch] Tips: make sure you are logged in to the site in Chrome or Safari, "
                  "update yt-dlp (pip install -U yt-dlp), or pass --browser NAME.", file=sys.stderr)
            sys.exit(2)
        vids = [p for p in workdir.glob("video.*") if p.suffix in (".mp4", ".mkv", ".webm", ".mov", ".m4a", ".mp3")]
        if not vids:
            sys.exit("[watch] yt-dlp finished but no video file was written (maybe a photo post or carousel).")
        video = vids[0]

    duration = float(info.get("duration") or 0) or probe_duration(ffmpeg, video)

    # Transcript: local Whisper first (platform auto-captions mangle names), platform captions as fallback.
    segs, source = [], None
    if not a.no_transcribe:
        try:
            segs, lang = transcribe(video, a.model)
            source = f"Whisper {a.model}, local (language: {lang})"
        except Exception as e:
            source = f"Whisper failed ({e})"
    subs = sorted(glob.glob(str(workdir / "video*.vtt")))
    if not segs and subs:
        segs = vtt_to_segments(subs[0])
        source = f"platform captions ({Path(subs[0]).name})" + (f"; {source}" if source else "")

    frames = extract_frames(ffmpeg, video, workdir / "frames", duration, a.frames, a.even)

    # Report
    L = ["# Video report", ""]
    L.append(f"- **Source:** {a.source}")
    if info:
        def g(k):
            return info.get(k)
        for label, key in [("Title", "title"), ("Creator", "uploader"), ("Handle", "uploader_id"),
                           ("Channel", "channel"), ("Upload date", "upload_date"), ("Views", "view_count"),
                           ("Likes", "like_count"), ("Comments", "comment_count"), ("Reposts", "repost_count"),
                           ("Platform", "extractor_key"), ("Page", "webpage_url")]:
            if g(key) not in (None, ""):
                v = g(key)
                if key == "upload_date" and isinstance(v, str) and len(v) == 8:
                    v = f"{v[:4]}-{v[4:6]}-{v[6:]}"
                L.append(f"- **{label}:** {v}")
        if g("track") or g("artist"):
            L.append(f"- **Sound:** {g('track') or ''} {('- ' + g('artist')) if g('artist') else ''}".rstrip())
    L.append(f"- **Duration:** {duration:.1f}s")
    if used_browser:
        L.append(f"- **Logged in with:** {used_browser} cookies")
    L.append(f"- **Video file:** {video}")
    if info.get("description"):
        L += ["", "## Caption / description", "", info["description"].strip()]
    tags = info.get("tags") or []
    if tags:
        L += ["", "**Tags:** " + ", ".join(tags[:30])]
    L += ["", "## Transcript", "", f"_Source: {source or 'none (no speech found)'}_", ""]
    if segs:
        L += [f"[{fmt_ts(s)}] {t}" for s, t in segs]
    elif source and source.startswith("Whisper failed"):
        L += ["(no transcript: Whisper failed, see source line above; rely on caption and frames)"]
    else:
        L += ["(no speech detected: music-only or text-on-screen video; look at the frames)"]
    L += ["", "## Frames", "", "Taken at scene changes (first one is the hook). Open each image to see what is on screen. "
          "Lines marked (unsure) in the transcript may be Whisper guessing over music: trust frames and caption there.", ""]
    L += [f"- [{fmt_ts(t)}] {p}" for t, p in frames]
    report = workdir / "report.md"
    report.write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"REPORT: {report}")
    print(f"FRAMES: {workdir / 'frames'} ({len(frames)} images)")


if __name__ == "__main__":
    main()
