"""/workout flow: pick a session, see last numbers, type sets one line per exercise.

Reply format (one line per exercise, in the order shown):
    40x10,9,8          -> 3 sets at 40 kg: 10, 9, 8 reps
    100lbx8,8          -> lb converted to kg (/2.2)
    40x10 35x8,8       -> mixed weights in one exercise
    -                  -> skipped
"""
import base64
import json
import re
from datetime import date

import db

DEFAULT_SESSIONS = {
    "Push": ["Machine chest press", "Machine shoulder press", "Assisted dips", "Chest fly",
             "Lateral raise", "Triceps pushdown"],
    "Pull": ["Assisted pull-up", "Machine row", "Wide-grip lat pulldown", "Rear delt fly", "Concentration curl"],
    "Legs": ["Leg press", "Dumbbell RDL", "Leg extension", "Abs"],
}
MAX_SESSION_NAME = 20  # longer names don't fit on the Telegram buttons


def sessions():
    """Current session -> exercise list (editable in the table or with /addex and /removeex; stored in the database)."""
    return db.get_setting("sessions") or {k: list(v) for k, v in DEFAULT_SESSIONS.items()}


def save_sessions(value):
    db.set_setting("sessions", value)


def find_session(name):
    return next((k for k in sessions() if k.lower() == name.strip().lower()), None)


def add_exercise(session, exercise):
    """Add an exercise to a session (creates the session if new). Returns the session's key."""
    cur = sessions()
    key = find_session(session) or session.strip().title()
    lst = cur.setdefault(key, [])
    if exercise.lower() not in (e.lower() for e in lst):
        lst.append(exercise)
    save_sessions(cur)
    return key


def remove_exercise(session, which):
    """Remove by number (1-based) or name. Returns the removed name or None."""
    cur = sessions()
    key = find_session(session)
    if not key:
        return None
    lst = cur[key]
    idx = int(which) - 1 if which.strip().isdigit() else next(
        (i for i, e in enumerate(lst) if e.lower() == which.strip().lower()), -1)
    if not 0 <= idx < len(lst):
        return None
    removed = lst.pop(idx)
    if not lst:
        del cur[key]
    save_sessions(cur)
    return removed


def _clean(name, limit=60):
    return " ".join(str(name).split())[:limit]


def edit_session(session, new_name, order, removed):
    """Rename a session, reorder its exercises and drop the removed ones. Logged workouts are not touched.

    Returns (session name now, or None if the session is gone, and a list of what changed).
    Exercises that are in neither list stay at the end, so an old table can't delete newer ones.
    """
    cur = sessions()
    key = find_session(session)
    if not key:
        return None, [f"⚠️ {session} doesn't exist any more, so its edits were not saved."]
    before, done = cur[key], []
    rank = {_clean(n).lower(): i for i, n in enumerate(order)}
    gone = {_clean(n).lower() for n in removed} - rank.keys()  # removed and then added back = kept
    kept = [e for e in before if _clean(e).lower() not in gone]
    dropped = [e for e in before if e not in kept]
    if not kept:
        if len(cur) == 1:
            return key, [f"⚠️ {key} is your only split, so it was kept. Add an exercise before removing the rest."]
        del cur[key]
        save_sessions(cur)
        return None, [f"🗑 Deleted the {key} split. Your logged workouts are kept."]
    new = sorted(kept, key=lambda e: rank.get(_clean(e).lower(), len(rank)))

    name = _clean(new_name, MAX_SESSION_NAME) or key
    if any(k != key and k.lower() == name.lower() for k in cur):
        done.append(f"⚠️ You already have a split called {name}, so {key} keeps its name.")
        name = key
    if name != key:
        done.append(f"✏️ Renamed {key} to {name}")
    if dropped:
        done.append(f"🗑 Removed {', '.join(dropped)}. Your logged history is kept.")
    if new != kept:
        done.append("↕️ Saved the new order")
    save_sessions({name if k == key else k: new if k == key else v for k, v in cur.items()})
    return name, done


def split_args(args):
    """['Upper', 'body', 'Cable', 'row'] -> ('Upper body', 'Cable row') if that session exists.

    The longest matching session name wins. With no match, the first word is the session."""
    for n in range(len(args) - 1, 0, -1):
        key = find_session(" ".join(args[:n]))
        if key:
            return key, " ".join(args[n:])
    return args[0], " ".join(args[1:])


def is_assisted(name):
    """Assistance machines: the logged weight is the help, so lower = stronger."""
    return name.lower().startswith("assisted")

GROUP = re.compile(r"(\d+(?:\.\d+)?)\s*(kg|lbs?)?\s*[x×*]\s*(\d+(?:\s*,\s*\d+)*)", re.I)


def fmt_sets(sets):
    """[{kg:40,reps:10},{kg:40,reps:9}] -> '40×10,9'"""
    out, cur_kg, reps = [], None, []
    for s in sets:
        if s["kg"] != cur_kg and reps:
            out.append(f"{cur_kg:g}×{','.join(reps)}")
            reps = []
        cur_kg = s["kg"]
        reps.append(str(s["reps"]))
    if reps:
        out.append(f"{cur_kg:g}×{','.join(reps)}")
    return " ".join(out)


def template(session):
    lines = [f"🏋️ {session} — type one line per exercise, in this order:\n"]
    for i, name in enumerate(sessions()[session], 1):
        last = db.last_sets(name)
        last_txt = (f"last {fmt_sets(last['sets'])} ({date.fromisoformat(last['date']):%d %b})"
                    if last else "no history")
        tag = " (assist kg)" if is_assisted(name) else ""
        lines.append(f"{i}. {name}{tag} — {last_txt}")
    lines.append("\nExample:\n40x10,9,8\n20x8,6\n-\n…\n\n'-' = skipped · '100lbx8' works too · "
                 "or just describe it in words.")
    return "\n".join(lines)


def parse_line(line):
    """Return a list of {kg, reps} sets, [] for a skip, or None if the line isn't in the format."""
    line = line.strip()
    if line in ("-", "–", "skip", "x", ""):
        return []
    line = re.sub(r"^\s*\d+[.)]\s+", "", line)  # allow "1. 40x10,9"
    sets, pos = [], 0
    for m in GROUP.finditer(line):
        if line[pos:m.start()].strip(" ;/,"):
            return None
        kg = float(m.group(1))
        if m.group(2) and m.group(2).lower().startswith("lb"):
            kg = round(kg / 2.2, 1)
        sets += [{"kg": kg, "reps": int(r)} for r in m.group(3).replace(" ", "").split(",")]
        pos = m.end()
    if not sets or line[pos:].strip(" ;/,"):
        return None
    return sets


def parse(session, text):
    """Parse the typed reply. Returns exercises list, or None if it should go to the AI instead."""
    names = sessions()[session]
    lines = [l for l in text.strip().splitlines() if l.strip()]
    if len(lines) != len(names):
        return None
    exercises = []
    for name, line in zip(names, lines):
        sets = parse_line(line)
        if sets is None:
            return None
        if sets:
            exercises.append({"name": name, "sets": sets})
    return exercises or None


def _score(name, sets):
    if is_assisted(name):  # lower assistance is better, then more reps
        best = min(s["kg"] for s in sets)
        return (-best, sum(s["reps"] for s in sets if s["kg"] == best))
    top = max(s["kg"] for s in sets)
    # best estimated 1-rep max first, then total reps at the top weight (an extra set or rep counts)
    return (round(max(s["kg"] * (1 + s["reps"] / 30) for s in sets), 1),
            sum(s["reps"] for s in sets if s["kg"] == top))


def compare(exercises, before):
    """Compare with the sets logged before this session. `before` = {name: last or None}."""
    lines = []
    for ex in exercises:
        last = before.get(ex["name"])
        if not last:
            arrow = "🆕"
        else:
            new, old = _score(ex["name"], ex["sets"]), _score(ex["name"], last["sets"])
            arrow = "⬆️" if new > old else ("➖" if new == old else "⬇️")
        prev = f"  (last {fmt_sets(last['sets'])})" if last else ""
        lines.append(f"{arrow} {ex['name']}: {fmt_sets(ex['sets'])}{prev}")
    return "\n".join(lines)


def webapp_url(base, session):
    """Mini App link with this session's exercises and last sets packed into the URL."""
    ex = []
    for name in sessions()[session]:
        last = db.last_sets(name)
        ex.append({"n": name, "a": int(is_assisted(name)),
                   "l": [[s["kg"], s["reps"]] for s in last["sets"]] if last else [],
                   "ld": f"{date.fromisoformat(last['date']):%d %b}" if last else ""})
    others = [s for s in sessions() if s != session]  # so the table can warn about a name already in use
    raw = json.dumps({"s": session, "ex": ex, "o": others}, separators=(",", ":")).encode()
    d = base64.urlsafe_b64encode(raw).decode().rstrip("=")
    return f"{base}{'&' if '?' in base else '?'}d={d}"


def from_webapp(payload):
    """Turn the Mini App's JSON into (session, exercises in kg, new exercises to keep, split edits or None)."""
    data = json.loads(payload)
    f = 1 / 2.2 if data.get("u") == "lb" else 1
    exercises, keep = [], []
    for e in data.get("ex", []):
        name = _clean(e.get("n", ""))
        if not name:
            continue
        if e.get("k"):
            keep.append(name)
        sets = [{"kg": round(float(kg) * f, 1), "reps": int(reps)} for kg, reps in e.get("sets", []) if int(reps) > 0]
        if sets:
            exercises.append({"name": name, "sets": sets})
    edit = data.get("edit")
    if edit:
        edit = {"new_name": str(edit.get("s", "")), "order": list(edit.get("order", [])),
                "removed": list(edit.get("rm", []))}
    return _clean(data.get("s", "Workout")), exercises, keep, edit or None
