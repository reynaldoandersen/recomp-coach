"""Reminders must still arrive when the server is a bit late or the network fails for a moment."""
import asyncio
from datetime import time
from types import SimpleNamespace

from telegram.error import NetworkError
from telegram.ext import Application

import bot


def test_late_reminders_are_still_sent(monkeypatch):
    monkeypatch.setattr(bot.config, "REMINDER_TIMES", [time(21, 30, tzinfo=bot.TZ)])
    monkeypatch.setattr(bot.config, "MEAL_REMINDER_TIMES", [time(12, 0, tzinfo=bot.TZ), time(19, 0, tzinfo=bot.TZ)])
    job_queue = Application.builder().token("123:fake").build().job_queue
    bot.schedule_reminders(job_queue)
    jobs = job_queue.jobs()
    assert sorted(j.name for j in jobs) == ["meal_reminder", "meal_reminder", "reminder"]
    assert all(j.job.misfire_grace_time == 3600 for j in jobs)


def send_with(failures, monkeypatch):
    """Run notify with a network that fails the first `failures` times. Returns the messages that got through."""
    sent, left = [], [failures]

    async def send_message(chat_id, text):
        if left[0]:
            left[0] -= 1
            raise NetworkError("no connection")
        sent.append(text)

    monkeypatch.setattr(bot, "RETRY_SECONDS", 0)
    asyncio.run(bot.notify(SimpleNamespace(bot=SimpleNamespace(send_message=send_message)), "log your meal"))
    return sent


def test_reminder_is_sent_again_after_a_network_problem(monkeypatch):
    assert send_with(2, monkeypatch) == ["log your meal"]


def test_reminder_gives_up_after_three_tries_without_crashing(monkeypatch):
    assert send_with(3, monkeypatch) == []
