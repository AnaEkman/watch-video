#!/usr/bin/env python3
"""video.py - watch a video, then research it. One command, free and local.

  video <link or file> [--topic "ai sales"] [--n 30] [--no-research]
        [--frames N] [--model small] [--browser chrome] [--no-transcribe]
      1. Watches it (watch.py): download, transcript, frames, stats.
      2. Researches it (research.py): how this video did against the creator's usual views
         (breakout score), the creator's other breakouts, and, with a topic, keyword ideas
         plus the top YouTube videos on that topic.
      Everything lands in one report.md. Prints "REPORT: <path>".

  video research <command> ...
      Any research command on its own: outliers, search, trending, keywords, channels, watch.
"""
import json, os, re, statistics, subprocess, sys
from pathlib import Path

HOME = Path.home() / "claude-watch"
PY = str(HOME / ".venv" / "bin" / "python")
sys.path.insert(0, str(HOME))


def run(script, args):
    env = dict(os.environ, HF_HOME=os.environ.get("HF_HOME", str(HOME / ".models")))
    p = subprocess.run([PY, str(HOME / script), *args], capture_output=True, text=True, env=env)
    m = re.search(r"^REPORT: (.+)$", p.stdout, re.M)
    return p.returncode, (m.group(1).strip() if m else None), p.stdout + p.stderr


def creator_of(info):
    """Work out the creator's handle or link from the watched video's details."""
    key = (info.get("extractor_key") or info.get("extractor") or "").lower()
    page = info.get("webpage_url") or ""
    if "youtube" in key:
        cu = info.get("channel_url") or info.get("uploader_url")
        shorts = "/shorts/" in page or (info.get("duration") or 999) <= 180
        return ("youtube", cu, shorts) if cu else (None, None, False)
    if "tiktok" in key:
        h = info.get("uploader") or info.get("channel")
        return ("tiktok", f"tiktok:@{h.lstrip('@')}", False) if h else (None, None, False)
    if "instagram" in key:
        h = info.get("uploader_id") or info.get("channel") or info.get("uploader")
        return ("instagram", f"instagram:{h}", False) if h else (None, None, False)
    return None, None, False


def table_head(path, rows=12):
    """First rows of the first table in a research report."""
    lines = Path(path).read_text().splitlines()
    start = next((i for i, l in enumerate(lines) if l.startswith("| ")), None)
    return "\n".join(lines[start:start + rows + 2]) if start is not None else ""


def research_section(info, a):
    import research as R
    L = ["", "---", "", "# Research", ""]
    platform, creator, shorts = creator_of(info)
    views = info.get("view_count")
    if not creator:
        L.append("Couldn't tell who made this video, so no creator research. "
                 "Run `video research outliers <creator>` yourself.")
    else:
        try:
            plat, url, label = R.resolve(creator, shorts)
            if plat == "instagram" and not a.browser:
                raise RuntimeError("Instagram profiles need your login. Run again with --browser chrome "
                                   "(or safari) to research this creator.")
            cinfo, entries = R.list_creator(plat, url, a.n, a.browser)
            med = R.score(entries)
            for e in entries:
                R.metrics(e)
            ranked = sorted(entries, key=lambda e: e.get("_x") or 0, reverse=True)
            if plat == "youtube":
                R.enrich(ranked[:8], 8)
                for e in ranked[:8]:
                    R.metrics(e)
            name = cinfo.get("channel") or cinfo.get("uploader") or label
            L += [f"## How this video did for {name} ({plat})", ""]
            L.append(f"- Creator's usual views (median of last {len(entries)}"
                     f"{' Shorts' if shorts and plat == 'youtube' else ''}): {R.human(med)}")
            if views and med:
                x = round(views / med, 1)
                verdict = ("a real breakout" if x >= 3 else "notable, above usual" if x >= 2
                           else "about usual" if x >= 0.8 else "below usual")
                L.append(f"- This video: {R.human(views)} views = **{x}x** usual ({verdict})")
                better = sum(1 for e in entries if (e.get("view_count") or 0) > views)
                L.append(f"- Ranks #{better + 1} of {len(entries) + 1} against their recent videos")
            age = None
            if info.get("timestamp"):
                import time
                age = (time.time() - info["timestamp"]) / 86400
            if age is not None and age < 7:
                L.append(f"- Posted {age:.1f} days ago, so it is still growing; don't judge it final yet.")
            L.append("- Score = views / creator's median: 2x notable, 3x+ breakout. "
                     "Compare this video's hook and topic with their breakouts below to see what works for them.")
            rows = R.rows_for(plat, ranked[:8])
            L += ["", f"### {name}'s top recent videos", "", R.md_table(rows, R.COLS)]
        except SystemExit as e:
            L.append(f"Couldn't research the creator: {e}")
        except Exception as e:  # noqa: BLE001
            L.append(f"Couldn't research the creator: {e}")

    topic = a.topic
    if not topic:
        tags = [t for t in (info.get("tags") or []) if 2 <= len(t.split()) <= 4]
        topic = tags[0] if tags else None
    if not topic:
        L += ["", "## Topic research", "",
              "No topic given. Claude: pick the video's topic in 2-4 words from the transcript, then run "
              "`~/claude-watch/video research keywords \"<topic>\"` and "
              "`~/claude-watch/video research search \"<topic>\" --n 15 --channels 8`."]
        return L
    L += ["", f"## Topic research: {topic}", ""]
    rc, rep, out = run("research.py", ["keywords", topic])
    if rep:
        text = Path(rep).read_text()
        top = re.search(r"## Top suggestions for the exact seed\n\n(.*?)\n\n", text, re.S)
        qs = re.search(r"## Questions people ask\n\n(.*?)\n\n", text, re.S)
        L.append("**What people search** (YouTube suggestions):\n")
        L.append(top.group(1) if top else "None")
        if qs:
            L += ["", "**Questions people ask:**\n", "\n".join(qs.group(1).splitlines()[:10])]
        L.append(f"\nFull list: {rep}")
    else:
        L.append(f"Keyword research failed: {out.strip()[-300:]}")
    rc, rep, out = run("research.py", ["search", topic, "--n", "15", "--channels", "8"])
    if rep:
        L += ["", "**Top YouTube videos on this topic, scored against their own channel:**", "",
              table_head(rep, 10), f"\nFull report: {rep}"]
    else:
        L.append(f"Topic search failed: {out.strip()[-300:]}")
    return L


def main():
    argv = sys.argv[1:]
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return
    if argv[0] == "research":
        os.execv(PY, [PY, str(HOME / "research.py"), *argv[1:]])
    import argparse
    ap = argparse.ArgumentParser(description="Watch a video, then research it.")
    ap.add_argument("source")
    ap.add_argument("--topic", help="topic for keyword and YouTube search research, e.g. 'ai sales'")
    ap.add_argument("--n", type=int, default=30, help="creator videos to compare against (default 30)")
    ap.add_argument("--no-research", action="store_true", help="only watch")
    ap.add_argument("--browser", default=None)
    a, watch_args = ap.parse_known_args(argv)
    if a.browser:
        watch_args += ["--browser", a.browser]
    print("Watching...", flush=True)
    rc, report, out = run("watch.py", [a.source, *watch_args])
    if not report:
        print(out)
        sys.exit(rc or 1)
    if a.no_research or Path(a.source).expanduser().exists():
        print(out.strip())
        return
    infos = list(Path(report).parent.glob("*.info.json"))
    info = json.loads(infos[0].read_text()) if infos else {}
    print("Researching...", flush=True)
    section = research_section(info, a)
    with open(report, "a", encoding="utf-8") as f:
        f.write("\n".join(section) + "\n")
    print(out.strip())


if __name__ == "__main__":
    main()
