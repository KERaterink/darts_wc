"""Report how often a visit starting on each score wins the leg. Writes to doubles/:

  checkout_success.csv   one row per score from 2 to 170
  checkout_success.png   chart of success rate by score (needs matplotlib)

  python3 checkout_success.py

Reads data/darts.csv (run build_csv.py first).

CSV column notes:
  score_left          score remaining when the player came to the board
  checkout_available  0 for bogey numbers, which cannot be finished in 3 darts
  visits, finished    visits started on this score, and how many won the leg
  visit_pct           share of all visits that started on 170 or less
  success_pct         finished / visits, blank if there were no visits
"""
import csv
import sys
from collections import Counter

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from build_csv import CHECKOUTS, OUT as DARTS, ROOT

FOLDER = ROOT / "doubles"
OUT = FOLDER / "checkout_success.csv"
CHART = FOLDER / "checkout_success.png"
TREND = 10  # the trend averages visits up to this far from each score, nearest most
VISIT = ("match_id", "set_no", "leg_no", "player_id", "visit_no")


def count_visits():
    """Return (visits, finished, matches, last_day).

    visits and finished are counted by the score the visit started on.
    """
    visits, finished, matches, last_day = Counter(), Counter(), set(), ""
    start = {}
    with DARTS.open(newline="", encoding="utf-8") as f:
        for dart in csv.DictReader(f):
            matches.add(dart["match_id"])
            last_day = max(last_day, dart["start_time"][:10])
            visit = tuple(dart[c] for c in VISIT)
            if visit not in start:
                start[visit] = int(dart["remaining"])
                visits[start[visit]] += 1
            if (dart["score"] == dart["remaining"] and dart["multiplier"] == "2"
                    and dart["visit_bust"] == "0"):
                finished[start[visit]] += 1
    return visits, finished, len(matches), last_day


def write_chart(visits, finished, matches, last_day):
    blue, ink, muted, grid, surface = "#257de0", "#191919", "#666666", "#e4e4e4", "#ffffff"
    can = sorted(CHECKOUTS[3])
    seen = [s for s in can if visits[s]]
    bogeys = [s for s in range(2, max(can) + 1) if s not in CHECKOUTS[3]]

    def pooled(s):
        weight = {t: 1 - abs(t - s) / (TREND + 1) for t in can if abs(t - s) <= TREND}
        return (100 * sum(w * finished[t] for t, w in weight.items())
                / sum(w * visits[t] for t, w in weight.items()))

    fig, ax = plt.subplots(figsize=(12, 6.5), dpi=150, facecolor=surface)
    ax.set_facecolor(surface)
    area = 1.6  # dot area per visit
    ax.scatter(seen, [100 * finished[s] / visits[s] for s in seen],
               s=[max(6, area * visits[s]) for s in seen], color=blue, alpha=0.45,
               edgecolors=surface, linewidths=0.8, zorder=3, clip_on=False)
    ax.plot(can, [pooled(s) for s in can], color=ink, linewidth=2, zorder=4,
            label="Trend (weighted average of nearby scores)")
    ax.scatter(bogeys, [0] * len(bogeys), marker="x", s=28, color=muted, linewidths=1.3,
               zorder=5, clip_on=False, label="Bogey number (no 3-dart finish)")
    for n in (10, 100, 300):
        ax.scatter([], [], s=area * n, color=blue, alpha=0.45, edgecolors=surface, label=f"{n} visits")
    for s, dx, dy in ((40, 0, 20), (32, 0, 16), (170, 0, 16)):
        ax.annotate(str(s), (s, 100 * finished[s] / visits[s]), (dx, dy),
                    textcoords="offset points", color=ink, fontsize=10, ha="center", zorder=6)
    ax.set_xlim(0, 172)
    ax.set_ylim(0, 100)
    ax.set_xticks([2, *range(20, 171, 10)])
    ax.set_yticks(range(0, 101, 20), [f"{y}%" for y in range(0, 101, 20)])
    ax.grid(axis="y", color=grid, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(colors=muted, length=0, pad=8)
    for side in ax.spines.values():
        side.set_visible(False)
    ax.set_xlabel("Score left at the start of the visit", color=muted, labelpad=8)
    ax.set_ylabel("Visits that won the leg", color=muted, labelpad=8)
    fig.suptitle("Checkout success by score left", x=0.07, y=0.965, ha="left",
                 fontsize=16, fontweight="bold", color=ink)
    fig.text(0.07, 0.895, f"2026/27 PDC World Championship, {matches} matches to {last_day}. "
             "Bigger dots have more visits; small ones are mostly noise.", color=muted, fontsize=10.5)
    ax.legend(loc="upper right", frameon=True, framealpha=1, facecolor=surface, edgecolor=surface, labelcolor=muted, fontsize=10, labelspacing=0.9)
    fig.subplots_adjust(left=0.07, right=0.97, top=0.86, bottom=0.11)
    fig.savefig(CHART, facecolor=surface)
    plt.close(fig)


def main():
    if not DARTS.exists():
        sys.exit(f"{DARTS} not found; run build_csv.py first")
    visits, finished, matches, last_day = count_visits()
    FOLDER.mkdir(exist_ok=True)
    write_chart(visits, finished, matches, last_day)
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
    print(f"Saved {OUT.name} and {CHART.name} in {FOLDER}")


if __name__ == "__main__":
    main()
