"""The AI's short chat memory must not carry yesterday's totals into a new day."""
import asyncio

import coach


def test_memory_is_kept_within_a_day_and_cleared_the_next_day(monkeypatch):
    seen = []

    async def fake_ai(chat_id, text, image):
        seen.append([t for _, t in coach.history[chat_id]])
        return f"Logged {text}", []

    day = ["2025-06-29"]
    monkeypatch.setattr(coach, "today", lambda: day[0])
    monkeypatch.setattr(coach, "_ask_gemini", fake_ai)
    monkeypatch.setattr(coach.config, "PROVIDER", "gemini")
    monkeypatch.setattr(coach, "history_day", {})
    coach.history.clear()

    asyncio.run(coach.ask(1, "lunch"))
    asyncio.run(coach.ask(1, "dinner"))
    day[0] = "2025-06-30"
    asyncio.run(coach.ask(1, "breakfast"))

    assert seen == [[], ["lunch", "Logged lunch"], []]
