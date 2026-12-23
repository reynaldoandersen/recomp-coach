"""Recomp Coach — Telegram bot that logs food photos, workouts and body stats with AI (Gemini or Claude).

Run:  python bot.py
"""
import asyncio
import io
import json
import logging
import os
from datetime import datetime, timedelta

from telegram import (BotCommand, InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton,
                      ReplyKeyboardMarkup, ReplyKeyboardRemove, Update, WebAppInfo)
from telegram.constants import ChatAction
from telegram.error import NetworkError
from telegram.ext import (Application, CallbackQueryHandler, CommandHandler,
                          ContextTypes, MessageHandler, filters)

import config  # loads .env first
from config import ALLOWED_USER_ID, KCAL, PROTEIN, TZ, today
import coach
import db
import report
import workout

logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("recomp")

RETRY_SECONDS = 30
# By default a reminder is dropped if the server is more than 1 second late. Allow up to 1 hour.
SEND_LATE = {"misfire_grace_time": 3600, "coalesce": True}


def allowed(update: Update) -> bool:
    return bool(ALLOWED_USER_ID) and update.effective_user and update.effective_user.id == ALLOWED_USER_ID


async def send(update: Update, text, created=None):
    markup = None
    if created:
        markup = InlineKeyboardMarkup([[InlineKeyboardButton(
            "↩️ Undo", callback_data="undo:" + ",".join(map(str, created)))]])
    for i in range(0, len(text), 4000):  # Telegram limit is 4096 chars
        await update.effective_message.reply_text(text[i:i + 4000], reply_markup=markup if i == 0 else None)


# ---------------- commands ----------------
async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not ALLOWED_USER_ID:
        await update.message.reply_text(
            f"Your Telegram user id is {uid}.\nPut ALLOWED_USER_ID={uid} in your .env file and restart the bot.")
        return
    if not allowed(update):
        return
    await update.message.reply_text(
        "💪 Recomp Coach ready.\n\n"
        "📸 Send a food photo (caption optional: 'lunch, ate half')\n"
        "🏋️ 'Pull: pull-up 10x8,8,7 / row 40x10,9,8'\n"
        "⚖️ 'weight 72.5 waist 84 steps 8000'\n\n"
        "/workout  /today  /report  /week  /missing  /undo  /export\n"
        "Tip: type / to see the menu.")


async def cmd_today(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    s = db.day_summary(today())
    lines = [f"📅 {s['date']}"]
    lines += [f"• {m['name']} — {m['kcal']} kcal, {round(m['protein'])} g" for m in s["meals"]] or ["No meals yet."]
    lines.append(f"\nTotal: {s['kcal']:,} / {KCAL:,} kcal · {s['protein']} / {PROTEIN} g protein")
    lines.append(f"Left: {KCAL - s['kcal']:,} kcal · {max(0, PROTEIN - s['protein'])} g protein")
    await update.message.reply_text("\n".join(lines))


async def cmd_report(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    await context.bot.send_chat_action(update.effective_chat.id, ChatAction.UPLOAD_PHOTO)
    png, caption = report.build_report()
    await update.message.reply_photo(png, caption=caption)


async def cmd_missing(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    end = datetime.now(TZ).date()
    lines = []
    for i in range(7, 0, -1):
        d = (end - timedelta(days=i)).isoformat()
        n = len(db.day_summary(d)["meals"])
        if n < 2:
            lines.append(f"• {d}: {'no meals' if n == 0 else 'only 1 meal'}")
    wk = db.range_summary((end - timedelta(days=6)).isoformat(), end.isoformat())
    if not any("weight" in d for d in wk):
        lines.append("• No weight logged this week")
    if not db.workouts(start=(end - timedelta(days=6)).isoformat()):
        lines.append("• No workouts logged this week")
    await update.message.reply_text(
        "Missing (last 7 days):\n" + "\n".join(lines) if lines else "✅ Nothing missing this week.")


async def cmd_undo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    m = db.last_meal()
    if not m:
        await update.message.reply_text("Nothing to undo.")
        return
    db.delete_meal(m["id"])
    await update.message.reply_text(f"🗑 Removed: {m['name']} ({m['kcal']} kcal) on {m['date']}")


async def cmd_export(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    buf = io.BytesIO(json.dumps(db.export_all(), indent=1, ensure_ascii=False).encode())
    buf.name = f"recomp-export-{today()}.json"
    await update.message.reply_document(buf)


async def cmd_week(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    await handle(update, context, "Give me my weekly review for the last 7 days.")


OTHER_BTN, CANCEL_BTN = "✍️ Other / cardio", "✖️ Cancel"


def table_keyboard():
    """One button per session. Each opens the table (Mini App) with that session's latest list and numbers."""
    icons = {"Push": "💪", "Pull": "🔙", "Legs": "🦵"}
    names = list(workout.sessions())
    rows = [names[i:i + 3] for i in range(0, len(names), 3)]
    return ReplyKeyboardMarkup(
        [[KeyboardButton(f"{icons.get(s, '🏋️')} {s}",
                         web_app=WebAppInfo(workout.webapp_url(config.WEBAPP_URL, s))) for s in row]
         for row in rows] +
        [[KeyboardButton(OTHER_BTN), KeyboardButton(CANCEL_BTN)]],
        resize_keyboard=True, one_time_keyboard=True)


async def cmd_workout(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    if config.WEBAPP_URL:  # table form inside Telegram (Mini App)
        await update.message.reply_text("Pick a session below — a table opens with your last numbers.",
                                        reply_markup=table_keyboard())
        return
    names = list(workout.sessions())
    kb = InlineKeyboardMarkup(
        [[InlineKeyboardButton(s, callback_data=f"wk:{s}"[:64]) for s in names[i:i + 3]]
         for i in range(0, len(names), 3)] +
        [[InlineKeyboardButton("✍️ Other / cardio", callback_data="wk:Other"),
          InlineKeyboardButton("✖️ Cancel", callback_data="wk:cancel")]])
    await update.message.reply_text("Which session?", reply_markup=kb)


async def on_workout_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if not allowed(update):
        return
    choice = q.data.split(":", 1)[1]
    await q.answer()
    if choice == "cancel":
        context.user_data.pop("workout", None)
        await q.edit_message_text("Cancelled.")
        return
    context.user_data["workout"] = choice
    if choice in workout.sessions():
        await q.edit_message_text(workout.template(choice))
    else:
        await q.edit_message_text("✍️ Type your workout in any format, e.g.\n"
                                  "'Full body: leg press 80x10,10 / chest press 40x10,9'\n"
                                  "'Cardio: 30 min incline walk 10%'")


async def log_workout_reply(update: Update, context: ContextTypes.DEFAULT_TYPE, session, text):
    """Fast path: parse the typed sets locally (no AI needed). Falls back to the AI."""
    if session in workout.sessions():
        exercises = workout.parse(session, text)
        if exercises:
            before = {e["name"]: db.last_sets(e["name"]) for e in exercises}
            wid = db.add_workout(today(), session, exercises)
            kb = InlineKeyboardMarkup([[InlineKeyboardButton("↩️ Undo workout", callback_data=f"undow:{wid}")]])
            await update.message.reply_text(
                f"✅ {session} logged ({today()})\n\n{workout.compare(exercises, before)}\n\n"
                "⬆️ beat last time · ➖ same · ⬇️ lower", reply_markup=kb)
            return
        names = ", ".join(workout.sessions()[session])
        prompt = f"Log this as today's {session} workout (exercises in order: {names}):\n{text}"
    else:
        prompt = f"Log this workout for today:\n{text}"
    await handle(update, context, prompt)


def sessions_text():
    lines = []
    for name, exs in workout.sessions().items():
        lines.append(f"\n{name}:")
        lines += [f"  {i}. {e}" for i, e in enumerate(exs, 1)]
    return "\n".join(lines)


async def cmd_exercises(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    await update.message.reply_text(
        "🏋️ Your sessions:" + sessions_text() +
        "\n\nChange them:\n/addex Push Incline dumbbell press\n/removeex Push 4   (number or name)\n"
        "/addex Arms Hammer curl   (a new session name creates that session)" +
        ("\n\nTo rename a split or change the order: /workout, open it and tap Edit." if config.WEBAPP_URL else ""))


async def cmd_addex(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    if len(context.args) < 2:
        await update.message.reply_text("Usage: /addex <session> <exercise name>\ne.g. /addex Push Incline dumbbell press")
        return
    key = workout.add_exercise(*workout.split_args(context.args))
    await update.message.reply_text(f"✅ Added. {key} is now:\n" +
                                    "\n".join(f"  {i}. {e}" for i, e in enumerate(workout.sessions()[key], 1)))


async def cmd_removeex(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    if len(context.args) < 2:
        await update.message.reply_text("Usage: /removeex <session> <number or name>\ne.g. /removeex Push 4")
        return
    removed = workout.remove_exercise(*workout.split_args(context.args))
    if not removed:
        await update.message.reply_text("Couldn't find that. Send /exercises to see the numbers.")
        return
    await update.message.reply_text(f"🗑 Removed {removed}. Your logged history for it is kept." + sessions_text())


async def on_webapp_data(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Data sent back by the workout table (Mini App)."""
    if not allowed(update):
        return
    try:
        session, exercises, keep, edit = workout.from_webapp(update.effective_message.web_app_data.data)
    except Exception as e:
        log.exception("bad web app data")
        await update.effective_message.reply_text(f"⚠️ Couldn't read the workout: {e}",
                                                  reply_markup=ReplyKeyboardRemove())
        return
    changes = []
    if keep and workout.find_session(session):
        for name in keep:
            workout.add_exercise(session, name)
        changes.append(f"📌 Added to {session} for next time: {', '.join(keep)}")
    elif keep and not edit:  # an old table, opened before the split was renamed or deleted
        changes.append(f"⚠️ {session} doesn't exist any more, so {', '.join(keep)} was not added to it.")
    if edit:
        new_name, done = workout.edit_session(session, **edit)
        session = new_name or session
        changes += done
    if not exercises:
        if changes:  # only the split was edited: show the new list and buttons that open the updated table
            exs = workout.sessions().get(session, [])
            listing = f"\n\n{session} is now:\n" + "\n".join(f"  {i}. {e}" for i, e in enumerate(exs, 1)) if exs else ""
            await update.effective_message.reply_text("\n".join(changes) + listing, reply_markup=table_keyboard())
            return
        await update.effective_message.reply_text("Nothing filled in — nothing logged.",
                                                  reply_markup=ReplyKeyboardRemove())
        return
    kept = "".join(f"\n{c}" for c in changes)
    before = {e["name"]: db.last_sets(e["name"]) for e in exercises}
    wid = db.add_workout(today(), session, exercises)
    await update.effective_message.reply_text(f"✅ {session} logged ({today()}){kept}", reply_markup=ReplyKeyboardRemove())
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("↩️ Undo workout", callback_data=f"undow:{wid}")]])
    await update.effective_message.reply_text(
        f"{workout.compare(exercises, before)}\n\n⬆️ beat last time · ➖ same · ⬇️ lower", reply_markup=kb)


async def on_undo_workout(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if not allowed(update):
        return
    ok = db.delete_workout(int(q.data.split(":", 1)[1]))
    await q.answer("Undone" if ok else "Already removed")
    await q.edit_message_reply_markup(None)
    await q.message.reply_text("↩️ Workout removed." if ok else "That workout was already removed.")


async def on_undo_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if not allowed(update):
        return
    ids = [int(x) for x in q.data.split(":", 1)[1].split(",") if x]
    removed = sum(db.delete_meal(i) for i in ids)
    await q.answer("Undone")
    await q.edit_message_reply_markup(None)
    await q.message.reply_text(f"↩️ Removed {removed} logged item(s).")


# ---------------- messages (photos and text) ----------------
async def handle(update: Update, context: ContextTypes.DEFAULT_TYPE, text_override=None):
    if not allowed(update):
        return
    msg = update.effective_message
    if text_override is None and msg.text in (OTHER_BTN, CANCEL_BTN):
        if msg.text == CANCEL_BTN:
            context.user_data.pop("workout", None)
            await msg.reply_text("Cancelled.", reply_markup=ReplyKeyboardRemove())
        else:
            context.user_data["workout"] = "Other"
            await msg.reply_text("✍️ Type your workout in any format, e.g.\n"
                                 "'Cardio: 30 min incline walk 10%'", reply_markup=ReplyKeyboardRemove())
        return
    if text_override is None and msg.text and context.user_data.get("workout"):
        session = context.user_data.pop("workout")
        await log_workout_reply(update, context, session, msg.text)
        return
    await context.bot.send_chat_action(msg.chat_id, ChatAction.TYPING)

    image = None
    if msg.photo:
        image = (bytes(await (await msg.photo[-1].get_file()).download_as_bytearray()), "image/jpeg")
    elif msg.document and (msg.document.mime_type or "").startswith("image/"):
        image = (bytes(await (await msg.document.get_file()).download_as_bytearray()), msg.document.mime_type)
    text = text_override or msg.text or msg.caption or ("Log this." if image else "")

    try:
        reply, created = await coach.ask(msg.chat_id, text, image)
    except Exception as e:
        log.exception("AI call failed")
        err = str(e)
        if any(w in err for w in ("503", "UNAVAILABLE", "overloaded", "high demand")):
            reply = "⏳ Gemini is overloaded right now. Nothing was logged — please resend in a few minutes."
        elif "429" in err or "RESOURCE_EXHAUSTED" in err:
            reply = "⏳ Free-tier limit reached. Nothing was logged — try again in a minute (or tomorrow if it's the daily cap)."
        else:
            reply = f"⚠️ Something went wrong: {err[:300]}"
        created = []
    await send(update, reply, created)


async def notify(context: ContextTypes.DEFAULT_TYPE, text):
    """Send a reminder. Try up to 3 times, so a short network problem doesn't lose it."""
    for attempt in range(3):
        try:
            await context.bot.send_message(ALLOWED_USER_ID, text)
            return
        except NetworkError as e:
            log.warning("Reminder not sent (try %s of 3): %s", attempt + 1, e)
            if attempt < 2:
                await asyncio.sleep(RETRY_SECONDS)


async def meal_reminder(context: ContextTypes.DEFAULT_TYPE):
    s = db.day_summary(today())
    await notify(
        context,
        f"🍽 Time to log your meal. Today so far: {len(s['meals'])} meal(s), "
        f"{s['kcal']:,} / {KCAL:,} kcal, {s['protein']} / {PROTEIN} g protein. Send a photo or a quick list.")


async def reminder(context: ContextTypes.DEFAULT_TYPE):
    s = db.day_summary(today())
    if len(s["meals"]) >= 2:
        return
    await notify(
        context,
        f"🍽 Log check: only {len(s['meals'])} meal(s) logged today "
        f"({s['kcal']} kcal, {s['protein']} g protein). Send photos or a quick list!")


MENU = [
    BotCommand("workout", "Log a gym session or edit a split"),
    BotCommand("exercises", "See / change your exercise lists"),
    BotCommand("today", "Today's meals and what's left"),
    BotCommand("report", "Progress dashboard (charts)"),
    BotCommand("week", "Weekly review"),
    BotCommand("missing", "Days with missing logs"),
    BotCommand("undo", "Remove the last logged meal"),
    BotCommand("export", "Download a backup"),
    BotCommand("help", "How to use the bot"),
]


def schedule_reminders(job_queue):
    for t in config.REMINDER_TIMES:
        job_queue.run_daily(reminder, t, job_kwargs=SEND_LATE)
    for t in config.MEAL_REMINDER_TIMES:
        job_queue.run_daily(meal_reminder, t, job_kwargs=SEND_LATE)


async def set_menu(app: Application):
    await app.bot.set_my_commands(MENU)  # shows when you type "/" in the chat


def main():
    if not config.TOKEN:
        raise SystemExit("TELEGRAM_BOT_TOKEN is missing — copy .env.example to .env and fill it in.")
    db.init()
    if db.import_seed(os.getenv("SEED_PATH", "seed.json")):
        log.info("Imported history from seed.json")
    app = Application.builder().token(config.TOKEN).post_init(set_menu).build()
    for name, fn in (("start", cmd_start), ("help", cmd_start), ("workout", cmd_workout),
                     ("exercises", cmd_exercises), ("addex", cmd_addex), ("removeex", cmd_removeex),
                     ("today", cmd_today), ("report", cmd_report),
                     ("week", cmd_week), ("missing", cmd_missing), ("undo", cmd_undo), ("export", cmd_export)):
        app.add_handler(CommandHandler(name, fn))
    app.add_handler(CallbackQueryHandler(on_undo_button, pattern=r"^undo:"))
    app.add_handler(CallbackQueryHandler(on_undo_workout, pattern=r"^undow:"))
    app.add_handler(CallbackQueryHandler(on_workout_button, pattern=r"^wk:"))
    app.add_handler(MessageHandler(filters.StatusUpdate.WEB_APP_DATA, on_webapp_data))
    app.add_handler(MessageHandler(
        (filters.TEXT & ~filters.COMMAND) | filters.PHOTO | filters.Document.IMAGE, handle))
    if ALLOWED_USER_ID:
        schedule_reminders(app.job_queue)
    model = config.CLAUDE_MODEL if config.PROVIDER == "claude" else config.GEMINI_MODEL
    log.info("Recomp Coach running (%s: %s)", config.PROVIDER, model)
    log.info("Today is %s, time zone %s", today(), TZ.key)
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
