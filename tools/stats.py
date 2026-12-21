#!/usr/bin/env python3
"""Fetch GitHub profile stats and normalize them into tools/stats_cache.json.

Sources (build-time only):
  * github-readme-stats  -> overall counts + top languages
  * streak-stats         -> total contributions, current/longest streak

The banner engine reads the cache and renders the data in our own layout;
nothing is fetched at render time.

Usage:
    python3 tools/stats.py cache
"""

import json
import re
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

USER = "prince-io"
STATS_URL = (
    f"https://github-readme-stats.vercel.app/api?username={USER}"
    "&include_all_commits=true"
)
LANGS_URL = (
    f"https://github-readme-stats.vercel.app/api/top-langs/?username={USER}"
    "&include_all_commits=true&layout=compact"
)
STREAK_URL = f"https://streak-stats.demolab.com/?user={USER}"

ERROR_MARKERS = ("Something went wrong", "Could not fetch")

TEXT = re.compile(r">([^<>]{1,80})</text>")
DATE = re.compile(r"[A-Z][a-z]{2} \d+ - ([A-Z][a-z]{2} \d+|Present)")


def fetch(url, tries=3):
    last = None
    for _ in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            return urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "replace")
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(2)
    raise RuntimeError(f"fetch failed: {url}: {last}")


def texts(svg):
    return [t.strip() for t in TEXT.findall(svg)]


def parse_overall(svg):
    out, pending = [], None
    for t in texts(svg):
        if t.endswith(":"):
            pending = t[:-1]
        elif pending is not None:
            out.append({"label": pending, "value": t})
            pending = None
    return out


def parse_langs(svg):
    out = []
    for t in texts(svg):
        m = re.fullmatch(r"(.+?)\s+([\d.]+)%", t)
        if m:
            out.append({"label": m.group(1), "value": f"{m.group(2)}%"})
    return out


def parse_streaks(svg):
    ts = texts(svg)
    numbers = [t for t in ts if re.fullmatch(r"\d+", t)]
    dates = [t for t in ts if DATE.fullmatch(t)]
    labels = [t for t in ts if "Streak" in t or "Contributions" in t]
    order = ["Total Contributions", "Current Streak", "Longest Streak"]
    labels = sorted(set(labels), key=lambda l: order.index(l) if l in order else 99)
    out = []
    for i, label in enumerate(order):
        value = numbers[i] if i < len(numbers) else "0"
        sub = dates[i] if i < len(dates) else ""
        if i == 0:  # total contributions is a count, streaks are day counts
            out.append({"label": label, "value": value, "sub": sub})
        else:
            out.append({"label": label, "value": value, "sub": sub, "unit": "days"})
    return out


def cache():
    target = ROOT / "tools" / "stats_cache.json"
    old = {}
    if target.exists():
        try:
            old = json.loads(target.read_text())
        except Exception:  # noqa: BLE001
            old = {}

    sections = [
        ("overall", STATS_URL, parse_overall),
        ("streaks", STREAK_URL, parse_streaks),
        ("languages", LANGS_URL, parse_langs),
    ]
    data = {}
    for key, url, parser in sections:
        items = []
        for attempt in range(2):
            try:
                svg = fetch(url)
            except Exception as exc:  # noqa: BLE001
                print(f"  {key}: fetch failed (attempt {attempt + 1}): {exc}")
                time.sleep(2)
                continue
            if any(marker in svg for marker in ERROR_MARKERS):
                print(f"  {key}: upstream error (attempt {attempt + 1}); retrying")
                time.sleep(2)
                continue
            items = parser(svg)
            if items:
                break
            print(f"  {key}: empty parse (attempt {attempt + 1}); retrying")
            time.sleep(2)
        if not items:
            items = old.get(key, [])
            print(f"  warning: {key} unavailable; keeping previous ({len(items)} items)")
        data[key] = items
        print(f"  {key}: {len(items)}")

    target.write_text(json.dumps(data, indent=1) + "\n")
    print(f"wrote {target.relative_to(ROOT)}")


def main():
    if len(sys.argv) < 2 or sys.argv[1] == "cache":
        cache()
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
