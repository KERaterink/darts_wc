"""Build data/darts.csv, one row per dart, from the match files in data/raw/.

  python3 build_csv.py

Uses only files already on disk (no API requests). Each match is replayed from
501 and checked against the feed's own scores; disagreements are printed.

Column notes:
  seed, opponent_seed  tournament seeds 1-32 from data/seeds.csv, which was entered
                       from published draws (not in the feed); blank if unseeded
  dart_in_leg          this player's recorded darts so far in the leg, counting
                       this one; darts in bust visits count
  segment, multiplier  bullseye is 25 x 2, outer bull 25 x 1, no score 0 x 0
  score                segment x multiplier, even if the visit was then bust
  is_bust              this dart bust the visit
  visit_bust           any dart in this visit bust, so none of its score counted
  checkout_available   remaining can be finished on a double with the darts left
                       in this visit, counting this one (170 yes, 169 no; 150
                       yes on dart 1, no on dart 2)
  visit_incomplete     the feed logged fewer than 3 darts for this visit, with no
                       bust or leg win to explain it, so its dart numbers and
                       checkout_available may be wrong
  added_by_hand        dart missing from the feed, added from MISSING_DARTS; its
                       time is blank
  is_set_dart          this dart could win the set: remaining is a one-dart finish
                       (any double or bull) and winning the leg wins the set
  is_match_dart        the same for the match; match darts are also set darts
  is_set_visit, is_match_visit
                       the visit started with checkout_available and winning the
                       leg wins the set / match; same value on the whole visit.
                       All four mean possible, whatever the player aimed at
  remaining, sets_*, legs_*   state before the dart, from the thrower's side
"""
import csv
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RAW = Path(os.environ.get("DARTS_RAW_DIR", ROOT / "data" / "raw"))
OUT = ROOT / "data" / "darts.csv"
# Seeds for the 2026/27 PDC World Championship, collected 2026-12-29. These three
# sources agree on all 32 (the PDC's own site was not checked), and Flashscore's
# seeded first-round pairings match the draw in the feed:
#   https://www.thestatszone.com/2026-27-pdc-world-darts-championship-seed-tracker-252562
#   https://www.flashscore.co.uk/news/darts-pdc-world-championship-world-darts-championship-draw-littler-to-face-kist-in-first-round-at-ally-pally/ppQVxkLH/
#   https://en.wikipedia.org/wiki/2027_PDC_World_Darts_Championship
SEEDS = ROOT / "data" / "seeds.csv"
START = 501
OTHER = {"home": "away", "away": "home"}

DOUBLES = {2 * n for n in range(1, 21)} | {50}
SCORES = {m * n for n in range(1, 21) for m in (1, 2, 3)} | {25, 50}
# CHECKOUTS[n]: scores that can be finished on a double with at most n darts
CHECKOUTS = {1: DOUBLES}
for _n in (2, 3):
    CHECKOUTS[_n] = CHECKOUTS[_n - 1] | {s + c for s in SCORES for c in CHECKOUTS[_n - 1]}

COLUMNS = """match_id start_time round best_of_sets
player_id player seed opponent opponent_seed threw_first_in_leg
set_no leg_no visit_no dart_in_visit dart_in_leg
time segment multiplier score checkout_available is_checkout_attempt is_bust visit_bust visit_incomplete added_by_hand
is_set_dart is_match_dart is_set_visit is_match_visit
remaining opponent_remaining sets_for sets_against legs_for legs_against
won_leg won_set won_match""".split()

# Darts the feed failed to log, confirmed on video: {id of the feed's next dart
# event: (segment, multiplier) of the missing dart}
MISSING_DARTS = {
    # Dekker v Doets, set 3 leg 2, Dekker on 59: missed single 19 with his first dart
    2560632240: (0, 0),
    # Gawlas v Wattimena, set 2 leg 4, Wattimena on 98: second dart landed outside double 19
    2560572190: (0, 0),
}


def add_missing_darts(timeline):
    """Return the timeline with the MISSING_DARTS inserted."""
    out = []
    for e in timeline:
        if e["type"] == "dart" and e["id"] in MISSING_DARTS:
            segment, multiplier = MISSING_DARTS[e["id"]]
            out.append({
                "type": "dart", "time": "", "competitor": e["competitor"],
                "dart_score": segment, "dart_score_multiplier": multiplier,
                "is_checkout_attempt": False, "is_bust": False, "added_by_hand": True,
            })
        out.append(e)
    return out


def load_seeds():
    """Return {player_id: seed}."""
    with SEEDS.open(newline="", encoding="utf-8") as f:
        return {row["player_id"]: int(row["seed"]) for row in csv.DictReader(f)}


def leg_wins_set(legs_for, legs_against, deciding):
    """Would winning the next leg win the set?

    Sets are first to 3 legs. A deciding set must be won by 2 clear legs, up to
    5-5, when one last leg settles it.
    """
    won = legs_for + 1
    return won >= 3 and (not deciding or won - legs_against >= 2 or won == 6)


def replay(match, seeds):
    """Return (rows, problems) for one match."""
    event, status = match["sport_event"], match["sport_event_status"]
    timeline = add_missing_darts(match["timeline"])
    players = {c["qualifier"]: c for c in event["competitors"]}
    winner = next((s for s, c in players.items() if c["id"] == status.get("winner_id")), None)
    info = next((e for e in timeline if e["type"] == "match_info"), {})
    rows, problems = [], []

    sets, legs = {"home": 0, "away": 0}, {"home": 0, "away": 0}
    set_no, set_scores = 1, []
    left = {"home": START, "away": START}
    set_rows, leg_rows, visit = [], [], []
    visits, thrown = {"home": 0, "away": 0}, {"home": 0, "away": 0}
    first = None

    def problem(e, text):
        problems.append(f"set {set_no} leg {sum(legs.values()) + 1} at {e['time']}: {text}")

    def end_visit():
        bust = any(r["is_bust"] for r in visit)
        if visit:
            side = visit[0]["_side"]
            if bust:
                left[side] = visit[0]["remaining"]
            for r in visit:
                r["visit_bust"] = int(bust)
        visit.clear()

    for e in timeline:
        kind = e["type"]
        if kind == "dart":
            side, other = e["competitor"], OTHER[e["competitor"]]
            if visit and visit[0]["_side"] != side:
                problem(e, "player changed without a score update")
                end_visit()
            if not visit:
                visits[side] += 1
            thrown[side] += 1
            first = first or side
            sets_to_win = info["best_of_sets"] // 2 + 1
            deciding = sets["home"] == sets["away"] == sets_to_win - 1
            for_set = leg_wins_set(legs[side], legs[other], deciding)
            for_match = for_set and sets[side] == sets_to_win - 1
            finish = left[side] in DOUBLES
            # Judged on the first dart, then carried through the visit
            visit_finish = visit[0]["checkout_available"] if visit else left[side] in CHECKOUTS[3]
            segment, multiplier = e["dart_score"], e["dart_score_multiplier"]
            if segment == 50:
                segment, multiplier = 25, 2
            row = {
                "_side": side,
                "match_id": event["id"],
                "start_time": event["start_time"],
                "round": event["sport_event_context"]["round"].get("name", ""),
                "best_of_sets": info.get("best_of_sets", ""),
                "player_id": players[side]["id"],
                "player": players[side]["name"],
                "seed": seeds.get(players[side]["id"], ""),
                "opponent": players[other]["name"],
                "opponent_seed": seeds.get(players[other]["id"], ""),
                "threw_first_in_leg": int(side == first),
                "set_no": set_no,
                "leg_no": sum(legs.values()) + 1,
                "visit_no": visits[side],
                "dart_in_visit": len(visit) + 1,
                "dart_in_leg": thrown[side],
                "time": e["time"],
                "segment": segment,
                "multiplier": multiplier,
                "score": segment * multiplier,
                "checkout_available": int(left[side] in CHECKOUTS.get(3 - len(visit), ())),
                "is_checkout_attempt": int(e["is_checkout_attempt"]),
                "is_bust": int(e["is_bust"]),
                "visit_incomplete": 0,
                "added_by_hand": int(e.get("added_by_hand", False)),
                "is_set_dart": int(finish and for_set),
                "is_match_dart": int(finish and for_match),
                "is_set_visit": int(visit_finish and for_set),
                "is_match_visit": int(visit_finish and for_match),
                "remaining": left[side],
                "opponent_remaining": left[other],
                "sets_for": sets[side],
                "sets_against": sets[other],
                "legs_for": legs[side],
                "legs_against": legs[other],
                "won_set": 0,
                "won_match": int(side == winner),
            }
            left[side] -= row["score"]
            for group in (rows, set_rows, leg_rows, visit):
                group.append(row)
        elif kind == "score_change":
            if len(visit) != 3 and not any(r["is_bust"] for r in visit):
                problem(e, f"visit has {len(visit)} darts")
                for r in visit:
                    r["visit_incomplete"] = 1
            end_visit()
            feed = {"home": e["home_score"], "away": e["away_score"]}
            if left != feed:
                problem(e, f"replay has {left}, feed has {feed}")
                left = feed  # trust the feed, so one error does not spread
        elif kind == "period_score":  # a leg was won
            won = e["competitor"]
            end_visit()
            if left[won] != 0 or leg_rows[-1]["_side"] != won or leg_rows[-1]["multiplier"] != 2:
                problem(e, f"leg did not end on a double to zero ({left[won]} left)")
            for r in leg_rows:
                r["won_leg"] = int(r["_side"] == won)
            legs[won] += 1
            if legs != {"home": e["home_score"], "away": e["away_score"]}:
                problem(e, f"replay has legs {legs}, feed has {e['home_score']}-{e['away_score']}")
            left = {"home": START, "away": START}
            visits, thrown = {"home": 0, "away": 0}, {"home": 0, "away": 0}
            leg_rows, first = [], None
        elif kind == "leg_score_change":  # a set was won
            won = e["competitor"]
            for r in set_rows:
                r["won_set"] = int(r["_side"] == won)
            sets[won] += 1
            set_scores.append((legs["home"], legs["away"]))
            legs, set_rows, set_no = {"home": 0, "away": 0}, [], set_no + 1

    if leg_rows or set_rows:
        problems.append("timeline ends in the middle of a leg or set")
    if (sets["home"], sets["away"]) != (status["home_score"], status["away_score"]):
        problems.append(f"replay has sets {sets}, result is {status['home_score']}-{status['away_score']}")
    if set_scores != [(p["home_score"], p["away_score"]) for p in status["period_scores"]]:
        problems.append(f"set scores differ from the result: {set_scores}")
    problems += check_statistics(match, rows)
    return rows, problems


def check_statistics(match, rows):
    """Compare 3-dart average and 180s with the feed's published match statistics."""
    problems = []
    for c in match.get("statistics", {}).get("totals", {}).get("competitors", []):
        stats, mine = c["statistics"], [r for r in rows if r["_side"] == c["qualifier"]]
        points = sum(r["score"] for r in mine if not r["visit_bust"])
        # The feed counts every visit as 3 darts unless it won the leg, so early
        # busts and visits with an unrecorded dart still cost 3.
        by_visit = {(r["set_no"], r["leg_no"], r["visit_no"]): r for r in mine}
        darts = sum(
            r["dart_in_visit"] if r["score"] == r["remaining"] and not r["visit_bust"] else 3
            for r in by_visit.values()
        )
        average = 3 * points / darts if darts else 0
        if "average_3_darts" in stats and abs(average - stats["average_3_darts"]) > 0.02:
            problems.append(f"{c['name']}: average {average:.2f}, feed says {stats['average_3_darts']}")
        visits = {}
        for r in mine:
            key = r["set_no"], r["leg_no"], r["visit_no"]
            visits[key] = visits.get(key, 0) + r["score"]
        maximums = sum(v == 180 for v in visits.values())
        if "scores_180s" in stats and maximums != stats["scores_180s"]:
            problems.append(f"{c['name']}: {maximums} 180s, feed says {stats['scores_180s']}")
    return problems


def main():
    files = RAW.glob("*/sr_sport_event_*.json")
    matches = [json.loads(f.read_text()) for f in files]
    if not matches:
        sys.exit(f"No match files in {RAW}; run fetch.py first")
    matches.sort(key=lambda m: (m["sport_event"]["start_time"], m["sport_event"]["id"]))

    seeds = load_seeds()
    total = flagged = 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for match in matches:
            rows, problems = replay(match, seeds)
            writer.writerows(rows)
            total += len(rows)
            if problems:
                flagged += 1
                names = " v ".join(c["name"] for c in match["sport_event"]["competitors"])
                print(f"CHECK {names} ({match['sport_event']['id']})")
                for p in problems:
                    print(f"  {p}")
    tmp.replace(OUT)
    print(f"{OUT}: {total} darts from {len(matches)} matches, {flagged} flagged")


if __name__ == "__main__":
    main()
