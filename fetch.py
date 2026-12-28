"""Download raw dart-by-dart match timelines from the Sportradar Darts v2 API.

  python3 fetch.py competitions [text]   list competitions, e.g. "world championship"
  python3 fetch.py seasons <competition_id>
  python3 fetch.py matches <season_id>   save each finished match to data/raw/

Matches already on disk are skipped, so re-running costs few requests.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RAW = Path(os.environ.get("DARTS_RAW_DIR", ROOT / "data" / "raw"))
BASE = os.environ.get("DARTS_API_BASE", "https://api.sportradar.com/darts/trial/v2/en")
MIN_INTERVAL = 1.2  # trial keys allow 1 request per second
PAGE = 100

_last_request = 0.0


def api_key():
    key = os.environ.get("SPORTRADAR_API_KEY", "")
    env = ROOT / ".env"
    if not key and env.exists():
        for line in env.read_text().splitlines():
            name, _, value = line.partition("=")
            if name.strip() == "SPORTRADAR_API_KEY":
                key = value.strip().strip("\"'")
    if not key:
        sys.exit("No API key: set SPORTRADAR_API_KEY in .env")
    return key


def get(path):
    global _last_request
    time.sleep(max(0, _last_request + MIN_INTERVAL - time.monotonic()))
    req = urllib.request.Request(
        f"{BASE}/{path}", headers={"x-api-key": api_key(), "Accept": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as e:
        hint = {
            401: "key rejected",
            403: "key rejected, or it has no Darts trial",
            429: "rate limit or 30-day quota reached; re-run later to resume",
        }.get(e.code, e.reason)
        sys.exit(f"HTTP {e.code} for {path}: {hint}")
    except urllib.error.URLError as e:
        sys.exit(f"Request failed for {path}: {e.reason}")
    finally:
        _last_request = time.monotonic()


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data))
    tmp.replace(path)


def competitions(text=""):
    for c in get("competitions.json")["competitions"]:
        if text.lower() in c["name"].lower():
            print(c["id"], c["name"], c.get("gender", ""), sep="\t")


def seasons(competition_id):
    for s in get(f"competitions/{competition_id}/seasons.json")["seasons"]:
        print(s["id"], s["name"], s.get("start_date"), s.get("end_date"), sep="\t")


def season_matches(season_id):
    found = {}
    start = 0
    while True:
        page = get(f"seasons/{season_id}/summaries.json?start={start}&limit={PAGE}")
        items = page.get("summaries", [])
        new = {m["sport_event"]["id"]: m for m in items if m["sport_event"]["id"] not in found}
        found.update(new)
        if len(items) < PAGE or not new:
            return list(found.values())
        start += PAGE


def matches(season_id):
    folder = RAW / season_id.replace(":", "_")
    all_matches = season_matches(season_id)
    save(folder / "summaries.json", all_matches)
    # "closed" means the result is confirmed, so the timeline is final.
    closed = [m for m in all_matches if m["sport_event_status"]["status"] == "closed"]
    print(f"{len(all_matches)} matches in season, {len(closed)} finished")
    no_darts = []
    for m in closed:
        event_id = m["sport_event"]["id"]
        path = folder / f"{event_id.replace(':', '_')}.json"
        if path.exists():
            continue
        timeline = get(f"sport_events/{event_id}/timeline.json")
        darts = sum(e["type"] == "dart" for e in timeline.get("timeline", []))
        names = " v ".join(c["name"] for c in m["sport_event"]["competitors"])
        print(f"{names}: {darts} darts", flush=True)
        if darts:
            save(path, timeline)
        else:
            no_darts.append(names)
    if no_darts:
        print(f"\nNot saved, no dart events returned for {len(no_darts)}: " + "; ".join(no_darts))


COMMANDS = {"competitions": (competitions, 0, 1), "seasons": (seasons, 1, 1), "matches": (matches, 1, 1)}

if __name__ == "__main__":
    command, args = (sys.argv[1] if len(sys.argv) > 1 else ""), sys.argv[2:]
    if command not in COMMANDS or not COMMANDS[command][1] <= len(args) <= COMMANDS[command][2]:
        sys.exit(__doc__)
    COMMANDS[command][0](*args)
