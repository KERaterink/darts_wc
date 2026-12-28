"""Build data/checkout_success.csv: how often a visit starting on each score wins the leg.

  python3 checkout_success.py

Reads data/darts.csv (run build_csv.py first). One row per score from 2 to 170.

Column notes:
  score_left          score remaining when the player came to the board
  checkout_available  0 for bogey numbers, which cannot be finished in 3 darts
  visits, finished    visits started on this score, and how many won the leg
  visit_pct           share of all visits that started on 170 or less
  success_pct         finished / visits, blank if there were no visits
"""
import csv
import sys
from collections import Counter

from build_csv import CHECKOUTS, OUT as DARTS

OUT = DARTS.with_name("checkout_success.csv")
VISIT = ("match_id", "set_no", "leg_no", "player_id", "visit_no")


def count_visits():
    """Return (visits, finished), each counted by the score the visit started on."""
    visits, finished = Counter(), Counter()
    start = {}
    with DARTS.open(newline="", encoding="utf-8") as f:
        for dart in csv.DictReader(f):
            visit = tuple(dart[c] for c in VISIT)
            if visit not in start:
                start[visit] = int(dart["remaining"])
                visits[start[visit]] += 1
            if (dart["score"] == dart["remaining"] and dart["multiplier"] == "2"
                    and dart["visit_bust"] == "0"):
                finished[start[visit]] += 1
    return visits, finished


def main():
    if not DARTS.exists():
        sys.exit(f"{DARTS} not found; run build_csv.py first")
    visits, finished = count_visits()
    scores = range(2, max(CHECKOUTS[3]) + 1)
    total = sum(visits[s] for s in scores)
    with OUT.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["score_left", "checkout_available", "visits", "visit_pct", "finished", "success_pct"])
        for s in scores:
            pct = round(100 * finished[s] / visits[s], 1) if visits[s] else ""
            writer.writerow([s, int(s in CHECKOUTS[3]), visits[s],
                             round(100 * visits[s] / total, 2), finished[s], pct])
    for name, group in (("checkout available", [s for s in scores if s in CHECKOUTS[3]]),
                        ("bogey numbers", [s for s in scores if s not in CHECKOUTS[3]])):
        print(f"{name}: {sum(visits[s] for s in group)} visits, "
              f"{sum(finished[s] for s in group)} finished")
    print(f"Saved {OUT}")


if __name__ == "__main__":
    main()
