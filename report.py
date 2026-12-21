"""/report: a phone-friendly progress dashboard rendered as one PNG."""
import io
from datetime import date, timedelta

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402

from config import KCAL, PROTEIN, today  # noqa: E402
import db  # noqa: E402

# Light-mode palette (validated reference slots); one hue per chart, text in text inks.
BLUE, ORANGE, AQUA, VIOLET = "#257de0", "#f47230", "#00b894", "#6a4ce2"
INK, INK2, GRID, SURFACE = "#191919", "#666666", "#e6e6e6", "#ffffff"

KEY_LIFTS = [  # (exercise, title, lower_is_better)
    ("Machine chest press", "Chest press\nest. 1-rep max (kg)", False),
    ("Machine row", "Machine row\nest. 1-rep max (kg)", False),
    ("Machine shoulder press", "Shoulder press\nest. 1-rep max (kg)", False),
    ("Assisted pull-up", "Pull-up assistance\n(kg, lower = stronger)", True),
]


def e1rm(kg, reps):
    """Epley estimate, so extra reps at the same weight also show as progress."""
    return kg * (1 + reps / 30)


def _style(ax, title):
    ax.set_title(title, loc="left", fontsize=12, color=INK, fontweight="bold", pad=8)
    ax.set_facecolor(SURFACE)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(GRID)
    ax.tick_params(colors=INK2, labelsize=9, length=0)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def _target(ax, y, label):
    ax.axhline(y, color=INK2, linewidth=1.2, linestyle=(0, (4, 3)))
    ax.annotate(label, xy=(1, y), xycoords=("axes fraction", "data"), xytext=(-2, 4),
                textcoords="offset points", ha="right", fontsize=9, color=INK2)


def summary_text(days):
    logged = [d for d in days if d["meals"]]
    n = len(logged) or 1
    avg_k = sum(d["kcal"] for d in logged) / n
    avg_p = sum(d["protein"] for d in logged) / n
    hit = sum(d["protein"] >= PROTEIN for d in logged)
    start = (date.fromisoformat(today()) - timedelta(days=6)).isoformat()
    sessions = len(db.workouts(start=start))
    w = db.weights(60)
    trend = ""
    if len(w) >= 2 and w[0].get("weight") and w[-1].get("weight"):
        trend = f"\nWeight: {w[-1]['weight']} → {w[0]['weight']} kg ({w[0]['weight'] - w[-1]['weight']:+.1f})"
    waists = [x["waist"] for x in w if x.get("waist")]
    if len(waists) >= 2:
        trend += f" · Waist: {waists[-1]} → {waists[0]} cm"
    return (f"📊 Last 7 days ({len(logged)} days logged)\n"
            f"Avg: {avg_k:,.0f} kcal (target {KCAL:,}) · {avg_p:.0f} g protein (target {PROTEIN})\n"
            f"Protein target hit: {hit}/{len(logged)} days · Gym sessions: {sessions}{trend}")


def build_report(days_back=14):
    end = date.fromisoformat(today())
    days = db.range_summary((end - timedelta(days=days_back - 1)).isoformat(), end.isoformat())
    x = [date.fromisoformat(d["date"]) for d in days]
    labels = [d.strftime("%d\n%b") if i % 2 == 0 else "" for i, d in enumerate(x)]

    fig = plt.figure(figsize=(7, 13), dpi=150, facecolor=SURFACE)
    gs = fig.add_gridspec(5, 2, top=0.935, bottom=0.03, hspace=0.85, wspace=0.3)

    # 1) calories
    ax = fig.add_subplot(gs[0, :])
    _style(ax, f"Calories — last {days_back} days  (– = not logged)")
    ax.bar(range(len(x)), [d["kcal"] for d in days], color=BLUE, width=0.7)
    _target(ax, KCAL, f"target {KCAL:,}")
    ax.set_xticks(range(len(x)), labels)
    for i, d in enumerate(days):
        if not d["meals"]:
            ax.text(i, KCAL * 0.04, "–", ha="center", color=INK2, fontsize=9)

    # 2) protein
    ax = fig.add_subplot(gs[1, :])
    _style(ax, "Protein (g)")
    ax.bar(range(len(x)), [d["protein"] for d in days], color=ORANGE, width=0.7)
    _target(ax, PROTEIN, f"target {PROTEIN} g")
    ax.set_xticks(range(len(x)), labels)

    # 3) weight + 4) waist (separate charts, never a dual axis)
    body = list(reversed(db.weights(60)))
    for col, key, title, color in ((0, "weight", "Weight (kg)", AQUA), (1, "waist", "Waist (cm)", VIOLET)):
        ax = fig.add_subplot(gs[2, col])
        _style(ax, title)
        pts = [(date.fromisoformat(b["date"]), b[key]) for b in body if b.get(key)]
        if pts:
            ax.plot([p[0] for p in pts], [p[1] for p in pts], color=color, linewidth=2,
                    marker="o", markersize=5, markeredgecolor=SURFACE, markeredgewidth=1.5)
            ax.annotate(f"{pts[-1][1]:g}", pts[-1], xytext=(4, 6), textcoords="offset points",
                        fontsize=9, color=INK)
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
            ax.xaxis.set_major_locator(mdates.AutoDateLocator(maxticks=4))
        else:
            ax.text(0.5, 0.5, "no data yet", transform=ax.transAxes, ha="center", color=INK2)

    # 5) key lifts: top-set weight per session (small multiples)
    for i, (name, title, lower_better) in enumerate(KEY_LIFTS):
        ax = fig.add_subplot(gs[3 + i // 2, i % 2])
        _style(ax, title)
        pts = []
        for w in reversed(db.workouts(limit=200)):
            for ex in w["exercises"]:
                if ex["name"].lower() == name.lower() and ex["sets"]:
                    if lower_better:
                        v = min(s["kg"] for s in ex["sets"])
                    else:
                        v = round(max(e1rm(s["kg"], s["reps"]) for s in ex["sets"]), 1)
                    pts.append((date.fromisoformat(w["date"]), v))
        if pts:
            ax.plot([p[0] for p in pts], [p[1] for p in pts], color=BLUE, linewidth=2,
                    marker="o", markersize=5, markeredgecolor=SURFACE, markeredgewidth=1.5)
            ax.annotate(f"{pts[-1][1]:g}", pts[-1], xytext=(4, 6), textcoords="offset points",
                        fontsize=9, color=INK)
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
            ax.xaxis.set_major_locator(mdates.AutoDateLocator(maxticks=4))
            lo, hi = min(p[1] for p in pts), max(p[1] for p in pts)
            pad = max(1, (hi - lo) * 0.25)
            ax.set_ylim(max(0, lo - pad), hi + pad)
        else:
            ax.text(0.5, 0.5, "no data yet", transform=ax.transAxes, ha="center", color=INK2)

    fig.suptitle(f"Recomp report · {end:%d %b %Y}", x=0.06, ha="left", fontsize=15,
                 color=INK, fontweight="bold", y=0.985)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight", facecolor=SURFACE)
    plt.close(fig)
    buf.seek(0)
    buf.name = "report.png"
    return buf, summary_text(days[-7:])
