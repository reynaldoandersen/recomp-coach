"""The AI side: coaching brief, logging tools, and the Gemini / Claude tool loops."""
import json
import logging
from collections import defaultdict, deque
from datetime import datetime, timedelta

import config
from config import KCAL, PROTEIN, today
import db

log = logging.getLogger("recomp")
history = defaultdict(lambda: deque(maxlen=12))  # short text-only chat memory per chat
history_day = {}  # chat id -> the day its memory belongs to


def start_new_day(chat_id):
    """Forget yesterday's messages, so the AI never mixes yesterday's totals into today."""
    if history_day.get(chat_id) != today():
        history[chat_id].clear()
        history_day[chat_id] = today()


STATIC_PROMPT = f"""You are Recomp Coach, a nutrition and training logger inside Telegram for one user
doing a body recomposition (build muscle, lose fat).

ABOUT THE USER (from profile.txt):
{config.PROFILE}

TARGETS: {KCAL} kcal and {PROTEIN} g protein per day. Goal date: {config.GOAL_DATE}.

TRAINING: 3 gym sessions + 1-2 cardio per week. The current session names and the exercise list for each are
given below under "Sessions". Use those exact session and exercise names when logging (a new exercise is fine: give it a clear
name). Any "Assisted ..." machine: log the ASSISTANCE weight in kg (lower = stronger). If the user gives lb, convert kg = lb / 2.2 (1 decimal).
Shorthand like "row 40x10,9,8" means 3 sets of 10, 9, 8 reps at 40 kg.

FOOD LOGGING:
- For a food photo or description, estimate realistic local portions for where the user lives (see profile).
  Use the caption for amounts ("ate half", "2 cups rice", "250 g chicken"). Use any usual meals listed in the profile.
- One log_meal call per meal, named like "Lunch: char siu rice with egg". Infer the meal label from the time of day
  unless the user says otherwise. Use today's date unless they say "yesterday" or a date.
- If a photo clearly isn't food, or is ambiguous, ask one short question instead of logging.
- Corrections ("that was 2 cups not 1", "remove the bananas"): look up the meal ids with get_days, then
  edit_meal / delete_meal.

BODY STATS: weight (kg), waist (cm), steps, run/cardio minutes, sleep hours, creatine taken -> set_day_stats.
WORKOUTS: log_workout with all exercises and sets. Before replying, call get_last_sets for 1-2 key lifts and
say briefly whether the user beat last time.

"Today" always means the date in "Now". For totals, only use "Today so far" and the tool results.
ALWAYS actually call the tools to log; never say something is logged unless the tool call succeeded.

REPLIES (Telegram, plain text — no markdown tables, no **bold**, no # headers; short lines and a few emojis are fine):
- After logging food: what you logged (kcal / protein), then today's running total vs target and what's left,
  e.g. "Today: 1,240 / 2,000 kcal · 78 / 100 g protein → 760 kcal, 22 g left". One practical tip at most.
- Keep it short: 3-8 lines unless the user asks for a review.
- Weekly review: use get_days for the last 7 days and get_workouts; report avg kcal, avg protein, days hitting
  protein, sessions done, weight/waist trend, 1 win and 1-2 things to improve.
- You can answer nutrition/training questions directly too. Be honest, practical and encouraging; no lecturing.
"""

TOOLS = [
    {"name": "log_meal", "description": "Log one meal or snack. Returns the meal id and the day's new totals.",
     "input_schema": {"type": "object", "properties": {
         "date": {"type": "string", "description": "YYYY-MM-DD; default today"},
         "name": {"type": "string"}, "kcal": {"type": "number"}, "protein": {"type": "number"}},
         "required": ["name", "kcal", "protein"]}},
    {"name": "edit_meal", "description": "Change a logged meal by id (only the fields given).",
     "input_schema": {"type": "object", "properties": {
         "meal_id": {"type": "integer"}, "name": {"type": "string"}, "kcal": {"type": "number"},
         "protein": {"type": "number"}, "date": {"type": "string"}}, "required": ["meal_id"]}},
    {"name": "delete_meal", "description": "Delete a logged meal by id.",
     "input_schema": {"type": "object", "properties": {"meal_id": {"type": "integer"}}, "required": ["meal_id"]}},
    {"name": "set_day_stats", "description": "Set body/activity stats for a day. Only pass fields the user gave.",
     "input_schema": {"type": "object", "properties": {
         "date": {"type": "string"}, "weight": {"type": "number"}, "waist": {"type": "number"},
         "steps": {"type": "integer"}, "run_min": {"type": "number"}, "sleep": {"type": "number"},
         "creatine": {"type": "boolean"}, "notes": {"type": "string", "description": "appended to the day's notes"}}}},
    {"name": "log_workout", "description": "Log a gym session.",
     "input_schema": {"type": "object", "properties": {
         "date": {"type": "string"},
         "session": {"type": "string", "description": "A name from Sessions, or Full body, or Cardio"},
         "exercises": {"type": "array", "items": {"type": "object", "properties": {
             "name": {"type": "string"},
             "sets": {"type": "array", "items": {"type": "object", "properties": {
                 "kg": {"type": "number"}, "reps": {"type": "integer"}}, "required": ["kg", "reps"]}}},
             "required": ["name", "sets"]}}},
         "required": ["session", "exercises"]}},
    {"name": "delete_workout", "description": "Delete a logged workout by id.",
     "input_schema": {"type": "object", "properties": {"workout_id": {"type": "integer"}}, "required": ["workout_id"]}},
    {"name": "get_days", "description": "Meals (with ids), totals and stats for each day in a date range (max 31 days).",
     "input_schema": {"type": "object", "properties": {
         "start": {"type": "string"}, "end": {"type": "string"}}, "required": ["start", "end"]}},
    {"name": "get_workouts", "description": "Logged workouts, newest first.",
     "input_schema": {"type": "object", "properties": {
         "start": {"type": "string"}, "end": {"type": "string"}, "session": {"type": "string"},
         "limit": {"type": "integer"}}}},
    {"name": "get_last_sets", "description": "Most recent sets logged for one exercise.",
     "input_schema": {"type": "object", "properties": {"exercise": {"type": "string"}}, "required": ["exercise"]}},
    {"name": "get_body_trend", "description": "Recent weight and waist entries, newest first.",
     "input_schema": {"type": "object", "properties": {"limit": {"type": "integer"}}}},
]


def run_tool(name, args, created):
    """Execute one tool call. `created` collects new meal ids for the Undo button."""
    args = dict(args or {})
    d = args.get("date") or today()
    if name == "log_meal":
        mid = db.add_meal(d, args["name"], args["kcal"], args["protein"])
        created.append(mid)
        s = db.day_summary(d)
        return {"meal_id": mid, "date": d, "day_kcal": s["kcal"], "day_protein": s["protein"],
                "kcal_left": KCAL - s["kcal"], "protein_left": PROTEIN - s["protein"]}
    if name == "edit_meal":
        return {"ok": db.edit_meal(int(args["meal_id"]), args.get("name"), args.get("kcal"),
                                   args.get("protein"), args.get("date"))}
    if name == "delete_meal":
        return {"ok": db.delete_meal(int(args["meal_id"]))}
    if name == "set_day_stats":
        fields = {k: args.get(k) for k in db.DAY_FIELDS}
        if fields.get("creatine") is not None:
            fields["creatine"] = int(bool(fields["creatine"]))
        db.set_day(d, **fields)
        return db.day_summary(d)
    if name == "log_workout":
        exercises = [{"name": e["name"], "sets": [{"kg": float(s["kg"]), "reps": int(s["reps"])} for s in e["sets"]]}
                     for e in args["exercises"]]
        return {"workout_id": db.add_workout(d, args["session"], exercises), "date": d}
    if name == "delete_workout":
        return {"ok": db.delete_workout(int(args["workout_id"]))}
    if name == "get_days":
        start, end = args["start"], args["end"]
        if (datetime.fromisoformat(end) - datetime.fromisoformat(start)).days > 31:
            start = (datetime.fromisoformat(end) - timedelta(days=31)).date().isoformat()
        return db.range_summary(start, end)
    if name == "get_workouts":
        return db.workouts(args.get("start"), args.get("end"), args.get("session"), int(args.get("limit") or 10))
    if name == "get_last_sets":
        return db.last_sets(args["exercise"]) or {"none": True}
    if name == "get_body_trend":
        return db.weights(int(args.get("limit") or 20))
    return {"error": f"unknown tool {name}"}


def _safe_tool(name, args, created):
    try:
        return run_tool(name, args, created), False
    except Exception as e:  # report the error back to the model
        log.exception("tool %s failed", name)
        return {"error": str(e)}, True


def _dynamic_context():
    now = datetime.now(config.TZ)
    import workout
    return (f"Now: {now:%A %Y-%m-%d %H:%M} ({config.TZ.key}). Today so far: "
            f"{json.dumps(db.day_summary(today()), ensure_ascii=False)}\n"
            f"Sessions: {json.dumps(workout.sessions(), ensure_ascii=False)}")


# ---------------- Gemini ----------------
_gemini = None
RETRYABLE = ("503", "UNAVAILABLE", "overloaded", "high demand", "429", "RESOURCE_EXHAUSTED", "500", "INTERNAL")
SKIPPABLE = ("404", "NOT_FOUND", "not found", "not supported")


def _is(err, words):
    msg = str(err)
    return any(w.lower() in msg.lower() for w in words)


async def _gemini_call(models, contents, cfg, locked):
    """Try each model in turn, retrying busy/overloaded errors with backoff.
    Once a tool loop has started (`locked`), stay on the model already in use."""
    import asyncio
    last = None
    for model in (models[:1] if locked else models):
        for attempt in range(3):
            try:
                resp = await _gemini.aio.models.generate_content(model=model, contents=contents, config=cfg)
                return model, resp
            except Exception as e:
                last = e
                if _is(e, SKIPPABLE):
                    log.warning("Gemini model %s unavailable here (%s), trying next", model, e)
                    break
                if not _is(e, RETRYABLE):
                    raise
                wait = 2 * (2 ** attempt)  # 2s, 4s, 8s
                log.warning("Gemini %s busy (%s); retry in %ss", model, str(e)[:80], wait)
                await asyncio.sleep(wait)
    raise last


async def _ask_gemini(chat_id, text, image):
    global _gemini
    from google import genai
    from google.genai import types
    if _gemini is None:
        _gemini = genai.Client()  # reads GEMINI_API_KEY (or GOOGLE_API_KEY)

    tools = [types.Tool(function_declarations=[
        types.FunctionDeclaration(name=t["name"], description=t["description"],
                                  parameters_json_schema=t["input_schema"]) for t in TOOLS])]
    cfg = types.GenerateContentConfig(
        system_instruction=STATIC_PROMPT + "\n\n" + _dynamic_context(),
        tools=tools,
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True))

    contents = [types.Content(role="user" if role == "user" else "model", parts=[types.Part.from_text(text=t)])
                for role, t in history[chat_id]]
    parts = []
    if image:
        parts.append(types.Part.from_bytes(data=image[0], mime_type=image[1]))
    parts.append(types.Part.from_text(text=text))
    contents.append(types.Content(role="user", parts=parts))

    created = []
    models = [config.GEMINI_MODEL] + [m for m in config.GEMINI_FALLBACKS if m != config.GEMINI_MODEL]
    locked = False
    for _ in range(8):
        model, resp = await _gemini_call(models, contents, cfg, locked)
        models, locked = [model], True  # keep the same model for the rest of this turn
        calls = resp.function_calls or []
        if not calls:
            break
        contents.append(resp.candidates[0].content)  # keep the model turn as-is (includes thought signatures)
        results = []
        for fc in calls:
            out, _ = _safe_tool(fc.name, fc.args, created)
            payload = {"result": json.loads(json.dumps(out, default=str))}
            try:  # newer google-genai accepts the call id
                part = types.Part.from_function_response(name=fc.name, id=fc.id, response=payload)
            except TypeError:  # older google-genai (e.g. on Python 3.9)
                part = types.Part.from_function_response(name=fc.name, response=payload)
            results.append(part)
        contents.append(types.Content(role="user", parts=results))
    return (resp.text or "").strip(), created


# ---------------- Claude ----------------
_claude = None


async def _ask_claude(chat_id, text, image):
    global _claude
    import base64
    from anthropic import AsyncAnthropic
    if _claude is None:
        _claude = AsyncAnthropic()  # reads ANTHROPIC_API_KEY

    system = [{"type": "text", "text": STATIC_PROMPT, "cache_control": {"type": "ephemeral"}},
              {"type": "text", "text": _dynamic_context()}]
    msgs = [{"role": role, "content": t} for role, t in history[chat_id]]
    content = []
    if image:
        content.append({"type": "image", "source": {"type": "base64", "media_type": image[1],
                                                     "data": base64.b64encode(image[0]).decode()}})
    content.append({"type": "text", "text": text})
    msgs.append({"role": "user", "content": content})

    created = []
    for _ in range(8):
        resp = await _claude.messages.create(model=config.CLAUDE_MODEL, max_tokens=1500, system=system,
                                             tools=TOOLS, messages=msgs)
        if resp.stop_reason != "tool_use":
            break
        msgs.append({"role": "assistant", "content": resp.content})
        results = []
        for b in resp.content:
            if b.type == "tool_use":
                out, err = _safe_tool(b.name, b.input, created)
                r = {"type": "tool_result", "tool_use_id": b.id,
                     "content": json.dumps(out, ensure_ascii=False, default=str)}
                if err:
                    r["is_error"] = True
                results.append(r)
        msgs.append({"role": "user", "content": results})
    return "".join(b.text for b in resp.content if b.type == "text").strip(), created


async def ask(chat_id, text, image=None):
    """Send one user turn (text + optional (bytes, mime) image). Returns (reply, created_meal_ids)."""
    start_new_day(chat_id)
    fn = _ask_claude if config.PROVIDER == "claude" else _ask_gemini
    reply, created = await fn(chat_id, text, image)
    reply = reply or "✅ Done."
    history[chat_id].append(("user", ("[sent a photo] " if image else "") + text))
    history[chat_id].append(("assistant", reply))
    return reply, created
