#!/usr/bin/env python3
"""research.py - free, local video growth research (a do-it-yourself vidIQ).

Uses only free sources: yt-dlp for public video lists and stats, and YouTube's
search-box autocomplete for keyword ideas. No API keys, no credits.

Modelled on vidIQ's research tools, rebuilt with free data:
  outliers <creator>      a creator's videos ranked by breakout score (views / their median)   ~ vidIQ outliers
  search "<topic>"        YouTube topic search, each video scored against its own channel     ~ vidIQ outliers by keyword
  trending "<topic>"      newest uploads on a topic ranked by views per hour (VPH)            ~ vidIQ trending videos
  keywords "<seed>"       real search phrases: related, long-tail, questions                    ~ vidIQ keyword research
  channels "<niche>"      channels in a niche with size and typical views                      ~ vidIQ channel search
  watch add|remove|list|check   competitor list: new uploads, breakouts, views gained
                          since last check, and title changes that lifted views          ~ vidIQ competitors + title wins

<creator> can be a full link (YouTube channel, TikTok or Instagram profile) or a
handle: "@name" means YouTube, "tiktok:@name" and "instagram:name" the others.

Every command writes a markdown report (and a CSV for lists) under
~/claude-watch/research-reports/ and prints "REPORT: <path>".
"""
import argparse, csv, datetime as dt, json, re, statistics, sys, time, urllib.parse, urllib.request
from pathlib import Path

HOME = Path.home() / "claude-watch"
OUT = HOME / "research-reports"
WATCHLIST = OUT / "watchlist.json"
BROWSERS = ("chrome", "safari", "firefox", "edge", "brave")
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"


# ---------- helpers ----------

def slug(s, n=40):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:n] or "x"


def today():
    return dt.date.today().isoformat()


def human(n):
    if n is None:
        return "?"
    n = float(n)
    if 0 < n < 10 and n != int(n):
        return f"{n:.1f}"
    for unit, div in (("B", 1e9), ("M", 1e6), ("K", 1e3)):
        if n >= div:
            return f"{n / div:.1f}{unit}"
    return str(int(n))


def parse_date(e):
    d = e.get("upload_date")
    if d and len(d) == 8:
        return dt.date(int(d[:4]), int(d[4:6]), int(d[6:]))
    ts = e.get("timestamp") or e.get("release_timestamp")
    if ts:
        return dt.datetime.fromtimestamp(ts, dt.timezone.utc).date()
    return None


def write_report(name, md, rows=None):
    OUT.mkdir(parents=True, exist_ok=True)
    base = OUT / f"{today()}-{name}"
    Path(f"{base}.md").write_text(md)
    if rows:
        with open(f"{base}.csv", "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
    print(f"REPORT: {base}.md")
    if rows:
        print(f"CSV: {base}.csv")


def resolve(creator, shorts=False):
    """Turn a handle or link into (platform, url, label)."""
    c = creator.strip()
    low = c.lower()
    if low.startswith("tiktok:"):
        h = c.split(":", 1)[1].lstrip("@")
        return "tiktok", f"https://www.tiktok.com/@{h}", f"@{h}"
    if low.startswith(("instagram:", "ig:")):
        h = c.split(":", 1)[1].lstrip("@")
        return "instagram", f"https://www.instagram.com/{h}/reels/", h
    if "tiktok.com" in low:
        m = re.search(r"tiktok\.com/@([^/?#]+)", c)
        return "tiktok", c, "@" + (m.group(1) if m else c)
    if "instagram.com" in low:
        m = re.search(r"instagram\.com/([^/?#]+)", c)
        h = m.group(1) if m else c
        return "instagram", f"https://www.instagram.com/{h}/reels/", h
    if c.startswith("@") or "youtube.com" in low or "youtu.be" in low:
        base = c if c.startswith("http") else f"https://www.youtube.com/{c}"
        base = re.sub(r"/(videos|shorts|streams|featured)/?$", "", base.rstrip("/"))
        label = base.rsplit("/", 1)[-1]
        return "youtube", base + ("/shorts" if shorts else "/videos"), label
    sys.exit(f"Can't tell which platform '{creator}' is. Use a full link, '@handle' (YouTube), "
             f"'tiktok:@handle' or 'instagram:handle'.")


def ydl_list(url, limit, flat=True, browser=None):
    """List a playlist / profile / search with yt-dlp. Returns (info, entries)."""
    import yt_dlp
    opts = {"quiet": True, "no_warnings": True, "skip_download": True,
            "playlistend": limit, "ignoreerrors": True}
    if flat:
        opts["extract_flat"] = "in_playlist"
    if browser:
        opts["cookiesfrombrowser"] = (browser,)
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False) or {}
    entries = [e for e in (info.get("entries") or []) if e]
    return info, entries[:limit]


def list_creator(platform, url, limit, browser=None):
    """Get a creator's recent videos with view counts, trying the cheapest way first."""
    tries = [browser] if browser else [None]
    if platform == "instagram" and not browser:
        tries = list(BROWSERS)  # Instagram profiles need a login
    last_err = None
    for b in tries:
        try:
            info, entries = ydl_list(url, limit, flat=True, browser=b)
            if entries and sum(1 for e in entries if e.get("view_count") is not None) < len(entries) / 2:
                # Flat listing had no stats (TikTok/Instagram sometimes): fetch each video's details.
                info, entries = ydl_list(url, limit, flat=False, browser=b)
            if entries:
                return info, entries
        except Exception as e:  # noqa: BLE001
            last_err = e
    sys.exit(f"Couldn't list videos for {url}. "
             + ("Instagram needs you logged in to it in your browser. " if platform == "instagram" else "")
             + (f"Last error: {last_err}" if last_err else "The profile came back empty."))


def enrich(entries, k, browser=None):
    """Fetch full details (date, likes, comments) for up to k entries that lack them.
    Flat YouTube listings have views but no dates or likes; this is one request per video."""
    import yt_dlp
    opts = {"quiet": True, "no_warnings": True, "skip_download": True, "noplaylist": True}
    if browser:
        opts["cookiesfrombrowser"] = (browser,)
    done = 0
    with yt_dlp.YoutubeDL(opts) as ydl:
        for e in entries:
            if done >= k:
                break
            if parse_date(e) and e.get("like_count") is not None:
                continue
            u = e.get("webpage_url") or e.get("url")
            if e.get("id") and (not u or not str(u).startswith("http")):
                u = f"https://www.youtube.com/watch?v={e['id']}"
            if not u:
                continue
            try:
                full = ydl.extract_info(u, download=False) or {}
                for key in ("upload_date", "timestamp", "like_count", "comment_count", "view_count",
                            "channel_follower_count", "duration", "channel", "channel_url", "title"):
                    if full.get(key) is not None:
                        e[key] = full[key]
            except Exception:  # noqa: BLE001
                pass
            done += 1
            time.sleep(0.3)


def metrics(e):
    """Views per hour since publishing and engagement rate ((likes+comments)/views), as vidIQ defines them."""
    v = e.get("view_count")
    ts = e.get("timestamp") or e.get("release_timestamp")
    if not ts:
        d = parse_date(e)
        if d:
            ts = dt.datetime(d.year, d.month, d.day, 12, tzinfo=dt.timezone.utc).timestamp()
    if v and ts:
        hours = max(1.0, (time.time() - ts) / 3600)
        e["_vph"] = round(v / hours, 1)
        e["_age_days"] = round(hours / 24, 1)
    if v and e.get("like_count") is not None:
        e["_er"] = round(((e.get("like_count") or 0) + (e.get("comment_count") or 0)) / v, 4)


def keep(e, a):
    """Filters copied from vidIQ: minimum views, engagement floor, publish window."""
    if getattr(a, "min_views", None) and (e.get("view_count") or 0) < a.min_views:
        return False
    if getattr(a, "min_er", None) and e.get("_er") is not None and e["_er"] < a.min_er:
        return False
    if getattr(a, "within", None) and e.get("_age_days") is not None and e["_age_days"] > a.within:
        return False
    return True


def score(entries):
    """Add outlier multiple (views / median views of the list) to each entry."""
    views = [e["view_count"] for e in entries if e.get("view_count")]
    med = statistics.median(views) if views else 0
    for e in entries:
        v = e.get("view_count")
        e["_x"] = round(v / med, 1) if v and med else None
    return med


def video_url(platform, e):
    u = e.get("webpage_url") or e.get("url") or ""
    if platform == "youtube" and e.get("id") and not u.startswith("http"):
        return f"https://www.youtube.com/watch?v={e['id']}"
    return u


def rows_for(platform, entries):
    out = []
    for e in entries:
        d = parse_date(e)
        out.append({
            "outlier_x": e.get("_x"),
            "views": e.get("view_count"),
            "vph": e.get("_vph"),
            "engagement": e.get("_er"),
            "likes": e.get("like_count"),
            "comments": e.get("comment_count"),
            "date": d.isoformat() if d else "",
            "duration_s": int(e["duration"]) if e.get("duration") else "",
            "title": (e.get("title") or e.get("description") or "").replace("\n", " ")[:150],
            "url": video_url(platform, e),
        })
    return out


def md_table(rows, cols):
    head = "| " + " | ".join(c for c, _ in cols) + " |\n|" + "---|" * len(cols) + "\n"
    body = ""
    for r in rows:
        body += "| " + " | ".join(str(f(r)).replace("|", "/") for _, f in cols) + " |\n"
    return head + body


# ---------- commands ----------

COLS = [("Score", lambda r: f"{r['outlier_x']}x" if r.get("outlier_x") else "?"),
        ("Views", lambda r: human(r["views"])),
        ("VPH", lambda r: human(r.get("vph"))),
        ("Eng.", lambda r: f"{r['engagement']*100:.1f}%" if r.get("engagement") is not None else "?"),
        ("Date", lambda r: r.get("date") or "?"),
        ("Title / caption", lambda r: r["title"][:90]),
        ("Link", lambda r: r["url"])]

SCORE_NOTE = ("Score = views divided by this creator's median views (vidIQ calls it the breakout score). "
              "2x is notable, 3x+ a real breakout, under 1x underperformed. VPH = views per hour since "
              "posting (the number vidIQ uses for trending). Eng. = (likes + comments) / views: real "
              "creators usually sit around 3-12%, re-upload and content-farm channels under 1%.\n")


def cmd_outliers(a):
    platform, url, label = resolve(a.creator, a.shorts)
    info, entries = list_creator(platform, url, a.n, a.browser)
    med = score(entries)
    if platform == "youtube":
        top = sorted(entries, key=lambda e: e.get("_x") or 0, reverse=True)
        enrich(top, a.details)
    for e in entries:
        metrics(e)
    entries = [e for e in entries if keep(e, a)]
    ranked = sorted(entries, key=lambda e: e.get("_x") or 0, reverse=True)
    rows = rows_for(platform, ranked)
    name = info.get("channel") or info.get("uploader") or info.get("title") or label
    subs = info.get("channel_follower_count")
    young = [r for r in rows if r["date"] and (dt.date.today() - dt.date.fromisoformat(r["date"])).days < 7]
    md = f"# Outliers: {name} ({platform})\n\n"
    md += f"- Source: {url}\n- Videos checked: {len(rows)} most recent\n"
    md += f"- Usual views (median): {human(med)}\n"
    if subs:
        md += f"- Followers: {human(subs)}\n"
    md += f"- Checked: {today()}\n\n" + SCORE_NOTE
    if young:
        md += f"{len(young)} video(s) are under 7 days old, so their numbers are still growing.\n"
    md += "\n## Breakouts (2x or more)\n\n"
    hits = [r for r in rows if (r["outlier_x"] or 0) >= 2]
    md += md_table(hits, COLS) if hits else "None in this window.\n"
    md += "\n## All videos checked\n\n" + md_table(rows, COLS)
    write_report(f"outliers-{platform}-{slug(label)}", md, rows)


def channel_median(channel_url, n=30):
    try:
        _, entries = ydl_list(channel_url.rstrip("/") + "/videos", n, flat=True)
        views = [e["view_count"] for e in entries if e.get("view_count")]
        return statistics.median(views) if views else None
    except Exception:  # noqa: BLE001
        return None


# YouTube search filters (the "sp" parameter), used for trending and channel search.
UPLOAD_WINDOW = {"hour": "EgIIAQ%3D%3D", "today": "EgIIAg%3D%3D", "week": "EgIIAw%3D%3D",
                 "month": "EgIIBA%3D%3D", "year": "EgIIBQ%3D%3D"}
SHORTS_UNDER_4MIN = "EgIYAQ%3D%3D"
CHANNELS_ONLY = "EgIQAg%3D%3D"


def yt_results_url(q, sp=None):
    u = "https://www.youtube.com/results?" + urllib.parse.urlencode({"search_query": q})
    return u + (f"&sp={sp}" if sp else "")


def chan_of(e):
    return e.get("channel_url") or (f"https://www.youtube.com/channel/{e['channel_id']}" if e.get("channel_id") else None)


def score_against_channels(entries, max_channels):
    medians, chans = {}, []
    for e in entries:
        cu = chan_of(e)
        e["_chan"] = cu
        if cu and cu not in chans:
            chans.append(cu)
    for cu in chans[:max_channels]:
        medians[cu] = channel_median(cu)
        time.sleep(0.5)
    for e in entries:
        m = medians.get(e.get("_chan"))
        e["_med"] = m
        e["_x"] = round(e["view_count"] / m, 1) if e.get("view_count") and m else None


def search_rows(entries):
    rows = []
    for e in entries:
        d = parse_date(e)
        rows.append({
            "outlier_x": e.get("_x"), "views": e.get("view_count"), "vph": e.get("_vph"),
            "engagement": e.get("_er"), "date": d.isoformat() if d else "",
            "channel": e.get("channel") or e.get("uploader") or "",
            "channel_median": int(e["_med"]) if e.get("_med") else None,
            "duration_s": int(e["duration"]) if e.get("duration") else "",
            "title": (e.get("title") or "").replace("\n", " "), "url": video_url("youtube", e),
        })
    return rows


SEARCH_COLS = [COLS[0], COLS[1], COLS[2], COLS[3], ("Channel", lambda r: r["channel"]),
               ("Ch. median", lambda r: human(r["channel_median"])), COLS[5], COLS[6]]


def cmd_search(a):
    q = a.query
    url = yt_results_url(q, SHORTS_UNDER_4MIN) if a.shorts else f"ytsearch{a.n}:{q}"
    _, entries = ydl_list(url, a.n, flat=True)
    if not entries:
        sys.exit("No results. YouTube may be blocking the request; try again in a minute.")
    if not a.fast:
        score_against_channels(entries, a.channels)
        enrich(sorted(entries, key=lambda e: e.get("_x") or 0, reverse=True), a.details)
    for e in entries:
        metrics(e)
    entries = [e for e in entries if keep(e, a)]
    rows = search_rows(entries)
    rows.sort(key=lambda r: (r["outlier_x"] or 0, r["views"] or 0), reverse=True)
    md = f"# YouTube topic outliers: {q}\n\n- Results: {len(rows)}{' (Shorts)' if a.shorts else ''}\n- Checked: {today()}\n\n"
    md += SCORE_NOTE.replace("this creator's", "the video's own channel's")
    md += "A high score from a small channel means the topic or packaging did the work, not the audience.\n\n"
    md += md_table(rows, SEARCH_COLS)
    write_report(f"search-{slug(q)}", md, rows)


def cmd_trending(a):
    q = a.query
    _, entries = ydl_list(yt_results_url(q, UPLOAD_WINDOW[a.window]), a.n, flat=True)
    if not entries:
        sys.exit("No results for that window. Try --window month.")
    enrich(entries, a.n)
    for e in entries:
        metrics(e)
    if not a.fast:
        score_against_channels(entries, a.channels)
    entries = [e for e in entries if keep(e, a)]
    rows = search_rows(entries)
    rows.sort(key=lambda r: r["vph"] or 0, reverse=True)
    md = f"# Trending on YouTube: {q}\n\n- Uploaded in the last {a.window}, ranked by views per hour\n- Checked: {today()}\n\n"
    md += ("Trending measures raw speed (VPH), whatever the channel's size. The Score column adds how that "
           "video compares with its own channel, so you can tell a big channel's normal day from a real breakout.\n\n")
    md += md_table(rows, SEARCH_COLS)
    write_report(f"trending-{slug(q)}", md, rows)


def cmd_channels(a):
    q = a.niche
    _, entries = ydl_list(yt_results_url(q, CHANNELS_ONLY), a.n, flat=True)
    rows = []
    for e in entries:
        cu = e.get("url") or e.get("channel_url") or ""
        if "youtube.com" not in cu:
            continue
        med = None if a.fast else channel_median(cu)
        rows.append({"channel": e.get("title") or e.get("channel") or "", "followers": e.get("channel_follower_count"),
                     "median_views": int(med) if med else None, "url": cu,
                     "about": (e.get("description") or "").replace("\n", " ")[:120]})
        time.sleep(0.3)
    if a.max_subs:
        rows = [r for r in rows if not r["followers"] or r["followers"] <= a.max_subs]
    md = f"# Channels in: {q}\n\n- Checked: {today()}\n\n"
    md += ("Median views = typical views on their last 30 long videos. A channel whose median is high "
           "compared with its followers is reaching beyond its audience: worth studying.\n\n")
    md += md_table(rows, [("Channel", lambda r: r["channel"]), ("Followers", lambda r: human(r["followers"])),
                          ("Median views", lambda r: human(r["median_views"])), ("About", lambda r: r["about"]),
                          ("Link", lambda r: r["url"])])
    write_report(f"channels-{slug(q)}", md, rows)


def suggest(q):
    url = "https://suggestqueries.google.com/complete/search?" + urllib.parse.urlencode(
        {"client": "firefox", "ds": "yt", "hl": "en", "q": q})
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=10) as r:
        data = json.loads(r.read().decode("utf-8", "replace"))
    return data[1] if len(data) > 1 else []


def cmd_keywords(a):
    seed = a.seed.strip()
    found = {}  # phrase -> list of probes that surfaced it
    probes = [seed]
    if not a.quick:
        probes += [f"{seed} {c}" for c in "abcdefghijklmnopqrstuvwxyz"]
        probes += [f"{w} {seed}" for w in ("how to", "how does", "why", "what is", "can", "should", "best", "is")]
        probes += [f"{seed} {w}" for w in ("for", "vs", "with", "without", "tutorial", "examples", "mistakes",
                                           str(dt.date.today().year))]
    for p in probes:
        try:
            for s in suggest(p):
                found.setdefault(s, []).append(p)
        except Exception as e:  # noqa: BLE001
            print(f"warn: '{p}': {e}", file=sys.stderr)
        time.sleep(0.15)
    # Phrases that come up under more probes, and higher in the plain seed list, are more common searches.
    top = suggest(seed) if found else []
    ranked = sorted(found, key=lambda s: (-len(found[s]), top.index(s) if s in top else 99, s))
    rows = [{"phrase": s, "hits": len(found[s]), "in_top_list": s in top} for s in ranked]
    questions = [r["phrase"] for r in rows if re.match(r"^(how|why|what|which|is|can|should|does|do|when|who)\b", r["phrase"])]
    md = f"# Keyword ideas: {seed}\n\n- Source: YouTube search-box suggestions, {today()}\n- Phrases found: {len(rows)}\n\n"
    md += ("These are real searches people type, but YouTube gives no volumes. Phrases that showed up under "
           "more probes (hits) are usually searched more. Use them for titles, descriptions and spoken hooks.\n\n")
    md += "## Top suggestions for the exact seed\n\n" + ("\n".join(f"- {s}" for s in top) or "None") + "\n\n"
    words = [w for w in re.findall(r"\w+", seed.lower()) if len(w) > 2]
    longtail = [r["phrase"] for r in rows if r["phrase"] != seed.lower()
                and all(w in r["phrase"].lower() for w in words)]
    if longtail:
        md += "## Long-tail (keeps every seed word)\n\n" + "\n".join(f"- {s}" for s in longtail[:40]) + "\n\n"
    if questions:
        md += "## Questions people ask\n\n" + "\n".join(f"- {s}" for s in questions[:40]) + "\n\n"
    md += "## All phrases\n\n" + md_table(rows, [("Phrase", lambda r: r["phrase"]), ("Hits", lambda r: r["hits"])])
    write_report(f"keywords-{slug(seed)}", md, rows)


def load_watch():
    if WATCHLIST.exists():
        return json.loads(WATCHLIST.read_text())
    return {"creators": {}}


def save_watch(w):
    OUT.mkdir(parents=True, exist_ok=True)
    WATCHLIST.write_text(json.dumps(w, indent=2))


def cmd_watch(a):
    w = load_watch()
    if a.action == "list":
        if not w["creators"]:
            print("Watchlist is empty. Add one: research watch add tiktok:@name")
        for k, v in w["creators"].items():
            print(f"{k}  (last checked {v.get('last_checked') or 'never'})")
        return
    if a.action in ("add", "remove"):
        if not a.creators:
            sys.exit("Name at least one creator.")
        for c in a.creators:
            resolve(c)  # validate
            if a.action == "add":
                w["creators"].setdefault(c, {"videos": {}, "last_checked": None})
            else:
                w["creators"].pop(c, None)
        save_watch(w)
        print(f"Watchlist now has {len(w['creators'])} creator(s).")
        return
    # check
    if not w["creators"]:
        sys.exit("Watchlist is empty. Add one: research watch add tiktok:@name")
    md = f"# Watchlist check, {today()}\n\n"
    md += ("Score = views / that creator's median. 'Views since last check' and 'VPH now' come from comparing "
           "with the previous check, so they show what is moving this week, not lifetime totals. "
           "A title change followed by a jump in VPH is a repackaging win worth copying.\n\n")
    all_rows = []
    now = time.time()
    for c, state in w["creators"].items():
        platform, url, label = resolve(c)
        try:
            info, entries = list_creator(platform, url, a.n, a.browser)
        except SystemExit as e:
            md += f"## {label} ({platform})\n\nCouldn't check: {e}\n\n"
            continue
        med = score(entries)
        if platform == "youtube":
            enrich(sorted(entries, key=lambda e: e.get("_x") or 0, reverse=True), a.details)
        for e in entries:
            metrics(e)
        rows = rows_for(platform, entries)
        snap = state.setdefault("videos", {})
        first = not snap
        new, moving, retitled = [], [], []
        for r in rows:
            prev = snap.get(r["url"])
            if not prev:
                if not first:
                    new.append(r)
            else:
                hrs = max(1.0, (now - prev["t"]) / 3600)
                gained = (r["views"] or 0) - (prev.get("views") or 0)
                r["views_gained"] = gained
                r["vph_now"] = round(gained / hrs, 1)
                if prev.get("title") and r["title"] and prev["title"] != r["title"]:
                    r["old_title"] = prev["title"]
                    r["lift"] = round(r["vph_now"] / prev["vph_now"], 1) if prev.get("vph_now") else None
                    retitled.append(r)
                if gained > 0:
                    moving.append(r)
            snap[r["url"]] = {"views": r["views"], "title": r["title"], "t": now, "vph_now": r.get("vph_now")}
        if len(snap) > 500:
            for k in sorted(snap, key=lambda k: snap[k]["t"])[: len(snap) - 500]:
                snap.pop(k)
        hot = sorted([r for r in rows if (r["outlier_x"] or 0) >= a.min_x], key=lambda r: -(r["outlier_x"] or 0))
        md += f"## {info.get('channel') or info.get('uploader') or label} ({platform})\n\n"
        md += f"Median views: {human(med)}. "
        md += ("First check: saved a baseline; next time you'll see what moved.\n\n" if first
               else f"Since {state.get('last_checked')}: {len(new)} new video(s).\n\n")
        if new:
            md += "New videos:\n\n" + md_table(new, COLS) + "\n"
        if moving:
            mv = sorted(moving, key=lambda r: -(r["views_gained"] or 0))[:8]
            md += "Most views gained since last check:\n\n" + md_table(mv, [
                ("Gained", lambda r: human(r["views_gained"])), ("VPH now", lambda r: human(r["vph_now"])),
                COLS[0], COLS[5], COLS[6]]) + "\n"
        if retitled:
            md += "Title changes:\n\n" + md_table(retitled, [
                ("Old title", lambda r: r["old_title"][:70]), ("New title", lambda r: r["title"][:70]),
                ("VPH lift", lambda r: f"{r['lift']}x" if r.get("lift") else "?"), COLS[6]]) + "\n"
        md += f"Breakouts ({a.min_x}x or more):\n\n" + (md_table(hot[:10], COLS) if hot else "None.\n") + "\n"
        state["last_checked"] = today()
        for r in new + retitled + hot[:5]:
            all_rows.append({"creator": label, "platform": platform, **{k: r.get(k) for k in
                             ("outlier_x", "views", "vph", "engagement", "date", "title", "url")}})
        time.sleep(1)
    save_watch(w)
    write_report("watchlist", md, all_rows or None)


def main():
    p = argparse.ArgumentParser(description="Free video growth research (YouTube, TikTok, Instagram).")
    sub = p.add_subparsers(dest="cmd", required=True)

    def filters(x):
        x.add_argument("--min-views", type=int, help="skip videos under this many views")
        x.add_argument("--min-er", type=float, help="engagement floor, e.g. 0.02 drops content farms")
        x.add_argument("--within", type=float, help="only videos posted in the last N days")

    o = sub.add_parser("outliers", help="a creator's videos ranked by breakout score")
    o.add_argument("creator")
    o.add_argument("--n", type=int, default=40, help="how many recent videos to check (default 40)")
    o.add_argument("--shorts", action="store_true", help="YouTube: check the Shorts tab instead of long videos")
    o.add_argument("--details", type=int, default=10, help="YouTube: fetch date/likes for the top N (default 10)")
    o.add_argument("--browser", choices=BROWSERS, help="use this browser's login (needed for Instagram)")
    filters(o)
    o.set_defaults(fn=cmd_outliers)

    s = sub.add_parser("search", help="YouTube topic search, each video scored against its own channel")
    s.add_argument("query")
    s.add_argument("--n", type=int, default=25)
    s.add_argument("--channels", type=int, default=15, help="how many channels to score (each is one extra request)")
    s.add_argument("--details", type=int, default=10, help="fetch date/likes for the top N (default 10)")
    s.add_argument("--shorts", action="store_true", help="only short videos (under 4 minutes)")
    s.add_argument("--fast", action="store_true", help="skip channel scoring, just list results")
    filters(s)
    s.set_defaults(fn=cmd_search)

    t = sub.add_parser("trending", help="recent uploads on a topic ranked by views per hour")
    t.add_argument("query")
    t.add_argument("--window", choices=list(UPLOAD_WINDOW), default="week")
    t.add_argument("--n", type=int, default=20)
    t.add_argument("--channels", type=int, default=10)
    t.add_argument("--fast", action="store_true", help="skip channel scoring")
    filters(t)
    t.set_defaults(fn=cmd_trending)

    k = sub.add_parser("keywords", help="related, long-tail and question searches for a topic")
    k.add_argument("seed")
    k.add_argument("--quick", action="store_true", help="only the seed itself, no expansion")
    k.set_defaults(fn=cmd_keywords)

    ch = sub.add_parser("channels", help="YouTube channels in a niche, with size and typical views")
    ch.add_argument("niche")
    ch.add_argument("--n", type=int, default=15)
    ch.add_argument("--max-subs", type=int, help="leave out channels bigger than this")
    ch.add_argument("--fast", action="store_true", help="skip median views (one request per channel)")
    ch.set_defaults(fn=cmd_channels)

    w = sub.add_parser("watch", help="competitor list: new uploads, breakouts, momentum, title changes")
    w.add_argument("action", choices=("add", "remove", "list", "check"))
    w.add_argument("creators", nargs="*")
    w.add_argument("--n", type=int, default=20)
    w.add_argument("--min-x", type=float, default=2.0, help="breakout threshold (default 2x)")
    w.add_argument("--details", type=int, default=5, help="YouTube: fetch date/likes for the top N per creator")
    w.add_argument("--browser", choices=BROWSERS)
    w.set_defaults(fn=cmd_watch)

    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
