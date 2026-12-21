"""Try the dashboard without Telegram or any API key. All data here is made up.

Run:  python demo.py
It fills a temporary database, saves the /report image to docs/report.png and
prints a link that opens the workout table in your browser.
"""
import os
import random
import tempfile
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent
END = date(2025, 6, 30)  # fixed date, so the picture is the same every time

SESSIONS = [  # (session, [(exercise, first kg, last kg)])
    ("Push", [("Machine chest press", 30, 42.5), ("Machine shoulder press", 15, 22.5), ("Assisted dips", 32, 22),
              ("Chest fly", 15, 20), ("Lateral raise", 4, 7), ("Triceps pushdown", 15, 22.5)]),
    ("Pull", [("Assisted pull-up", 36, 24), ("Machine row", 32.5, 45), ("Wide-grip lat pulldown", 30, 40),
              ("Rear delt fly", 12.5, 17.5), ("Concentration curl", 6, 10)]),
    ("Legs", [("Leg press", 60, 90), ("Dumbbell RDL", 14, 22), ("Leg extension", 25, 35), ("Abs", 20, 30)]),
]
MEALS = [("Breakfast: oats and yogurt", 420, 24), ("Lunch: chicken rice", 680, 36), ("Dinner: tofu and noodles", 610, 28),
         ("Snack: banana and milk", 230, 10)]


def fill(db, rng):
    """Eight weeks of made-up weights and workouts, and two weeks of made-up meals."""
    start = END - timedelta(days=55)
    for i in range(0, 56, 4):
        share = i / 55
        db.set_day((start + timedelta(days=i)).isoformat(),
                   weight=round(74 - 2.5 * share + rng.uniform(-0.4, 0.4), 1),
                   waist=round(88 - 4 * share + rng.uniform(-0.5, 0.5), 1))
    for i in range(14):
        if i == 5:
            continue  # one day with nothing logged
        for name, kcal, protein in MEALS[:4 if rng.random() < 0.75 else 3]:
            size = rng.uniform(0.85, 1.2)
            db.add_meal((END - timedelta(days=13 - i)).isoformat(), name, kcal * size, round(protein * size))
    for week in range(8):
        for day, (session, lifts) in zip((0, 2, 4), SESSIONS):
            exercises = [{"name": name, "sets": [{"kg": round((a + (b - a) * week / 7) * 2) / 2, "reps": reps}
                                                 for reps in (rng.randint(9, 10), 8, rng.randint(6, 8))]}
                         for name, a, b in lifts]
            db.add_workout((start + timedelta(days=week * 7 + day)).isoformat(), session, exercises)


def main():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        # Set before importing the bot's modules, so your own database and targets are never used
        os.environ.update(DB_PATH=str(Path(folder) / "demo.db"), KCAL_TARGET="2000", PROTEIN_TARGET="100")
        import db
        import report
        import workout

        report.today = END.isoformat
        db.init()
        fill(db, random.Random(7))
        image, _ = report.build_report()
        out = ROOT / "docs" / "report.png"
        out.write_bytes(image.getvalue())
        print(f"Saved {out}")
        print("\nWorkout table (open in a browser):")
        print(workout.webapp_url((ROOT / "webapp" / "index.html").as_uri(), "Push"))


if __name__ == "__main__":
    main()
