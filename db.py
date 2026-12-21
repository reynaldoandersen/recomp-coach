"""SQLite storage for the recomp bot: days, meals and workouts."""
import json
import os
import sqlite3
from datetime import date, timedelta

DB_PATH = os.getenv("DB_PATH", "recomp.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS days (
    date TEXT PRIMARY KEY,
    weight REAL, waist REAL, steps INTEGER, run_min REAL, sleep REAL,
    creatine INTEGER, notes TEXT
);
CREATE TABLE IF NOT EXISTS meals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL, name TEXT NOT NULL,
    kcal INTEGER NOT NULL, protein REAL NOT NULL,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS workouts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL, session TEXT NOT NULL,
    exercises TEXT NOT NULL,          -- JSON: [{name, sets:[{kg, reps}]}]
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS meals_date ON meals(date);
CREATE INDEX IF NOT EXISTS workouts_date ON workouts(date);
"""

DAY_FIELDS = ("weight", "waist", "steps", "run_min", "sleep", "creatine", "notes")


def conn():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    return c


def init():
    with conn() as c:
        c.executescript(SCHEMA)


# ---------- settings ----------
def get_setting(key, default=None):
    with conn() as c:
        r = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return json.loads(r[0]) if r else default


def set_setting(key, value):
    with conn() as c:
        c.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                  (key, json.dumps(value)))


# ---------- meals ----------
def add_meal(day, name, kcal, protein):
    with conn() as c:
        cur = c.execute("INSERT INTO meals(date,name,kcal,protein) VALUES(?,?,?,?)",
                        (day, name, int(round(kcal)), float(protein)))
        return cur.lastrowid


def edit_meal(meal_id, name=None, kcal=None, protein=None, day=None):
    sets, vals = [], []
    for col, v in (("name", name), ("kcal", kcal), ("protein", protein), ("date", day)):
        if v is not None:
            sets.append(f"{col}=?")
            vals.append(int(round(v)) if col == "kcal" else v)
    if not sets:
        return False
    with conn() as c:
        cur = c.execute(f"UPDATE meals SET {','.join(sets)} WHERE id=?", (*vals, meal_id))
        return cur.rowcount > 0


def delete_meal(meal_id):
    with conn() as c:
        return c.execute("DELETE FROM meals WHERE id=?", (meal_id,)).rowcount > 0


def last_meal():
    with conn() as c:
        r = c.execute("SELECT * FROM meals ORDER BY id DESC LIMIT 1").fetchone()
        return dict(r) if r else None


# ---------- day stats ----------
def set_day(day, **fields):
    fields = {k: v for k, v in fields.items() if k in DAY_FIELDS and v is not None}
    with conn() as c:
        c.execute("INSERT OR IGNORE INTO days(date) VALUES(?)", (day,))
        for k, v in fields.items():
            if k == "notes":
                old = c.execute("SELECT notes FROM days WHERE date=?", (day,)).fetchone()[0]
                v = f"{old}; {v}" if old else v
            c.execute(f"UPDATE days SET {k}=? WHERE date=?", (v, day))


# ---------- workouts ----------
def add_workout(day, session, exercises):
    with conn() as c:
        cur = c.execute("INSERT INTO workouts(date,session,exercises) VALUES(?,?,?)",
                        (day, session, json.dumps(exercises)))
        return cur.lastrowid


def delete_workout(workout_id):
    with conn() as c:
        return c.execute("DELETE FROM workouts WHERE id=?", (workout_id,)).rowcount > 0


def workouts(start=None, end=None, session=None, limit=None):
    q, args = "SELECT * FROM workouts WHERE 1=1", []
    if start:
        q += " AND date>=?"; args.append(start)
    if end:
        q += " AND date<=?"; args.append(end)
    if session:
        q += " AND lower(session)=lower(?)"; args.append(session)
    q += " ORDER BY date DESC, id DESC"
    if limit:
        q += " LIMIT ?"; args.append(limit)
    with conn() as c:
        return [{**dict(r), "exercises": json.loads(r["exercises"])} for r in c.execute(q, args)]


def last_sets(exercise_name):
    """Most recent sets logged for an exercise (any session)."""
    for w in workouts(limit=60):
        for ex in w["exercises"]:
            if ex["name"].lower() == exercise_name.lower():
                return {"date": w["date"], "sets": ex["sets"]}
    return None


# ---------- summaries ----------
def day_summary(day):
    with conn() as c:
        d = c.execute("SELECT * FROM days WHERE date=?", (day,)).fetchone()
        meals = [dict(r) for r in c.execute(
            "SELECT id,name,kcal,protein FROM meals WHERE date=? ORDER BY id", (day,))]
    stats = {k: d[k] for k in DAY_FIELDS if d and d[k] is not None} if d else {}
    return {
        "date": day,
        "meals": meals,
        "kcal": sum(m["kcal"] for m in meals),
        "protein": round(sum(m["protein"] for m in meals)),
        **stats,
    }


def range_summary(start, end):
    s, e = date.fromisoformat(start), date.fromisoformat(end)
    out = []
    while s <= e:
        out.append(day_summary(s.isoformat()))
        s += timedelta(days=1)
    return out


def weights(limit=30):
    with conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT date, weight, waist FROM days WHERE weight IS NOT NULL OR waist IS NOT NULL "
            "ORDER BY date DESC LIMIT ?", (limit,))]


def export_all():
    with conn() as c:
        return {
            "days": [dict(r) for r in c.execute("SELECT * FROM days ORDER BY date")],
            "meals": [dict(r) for r in c.execute("SELECT * FROM meals ORDER BY date, id")],
            "workouts": [{**dict(r), "exercises": json.loads(r["exercises"])}
                         for r in c.execute("SELECT * FROM workouts ORDER BY date, id")],
        }


# ---------- seed import ----------
def import_seed(path="seed.json"):
    """Load the history exported from the old tracker. Runs only on an empty database."""
    with conn() as c:
        if c.execute("SELECT COUNT(*) FROM meals").fetchone()[0] or \
           c.execute("SELECT COUNT(*) FROM workouts").fetchone()[0]:
            return False
    if not os.path.exists(path):
        return False
    data = json.load(open(path, encoding="utf-8"))
    for d in data.get("days", []):
        set_day(d["date"], **{k: d.get(k) for k in DAY_FIELDS})
        for name, kcal, protein in d.get("meals", []):
            add_meal(d["date"], name, kcal, protein)
    for w in data.get("workouts", []):
        exercises = [{"name": e["name"], "sets": [{"kg": kg, "reps": reps} for kg, reps in e["sets"]]}
                     for e in w["exercises"]]
        add_workout(w["date"], w["session"], exercises)
    return True
