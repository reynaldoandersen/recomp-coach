"""Editing a split in the workout table: rename it, change the order, remove exercises."""
import asyncio
import base64
import json
from types import SimpleNamespace

import pytest

import bot
import db
import workout

PUSH = workout.DEFAULT_SESSIONS["Push"]


@pytest.fixture(autouse=True)
def empty_database(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "test.db"))
    db.init()


def test_rename_keeps_the_exercises_and_the_place_in_the_list():
    name, _ = workout.edit_session("Push", "  Upper   body ", PUSH, [])
    assert name == "Upper body"
    assert list(workout.sessions()) == ["Upper body", "Pull", "Legs"]
    assert workout.sessions()["Upper body"] == PUSH


def test_new_order_is_saved():
    workout.edit_session("Push", "Push", PUSH[::-1], [])
    assert workout.sessions()["Push"] == PUSH[::-1]


def test_removed_exercise_is_gone_but_its_history_is_kept():
    db.add_workout("2025-06-29", "Push", [{"name": "Chest fly", "sets": [{"kg": 20, "reps": 10}]}])
    workout.edit_session("Push", "Push", [e for e in PUSH if e != "Chest fly"], ["Chest fly"])
    assert "Chest fly" not in workout.sessions()["Push"]
    assert db.last_sets("Chest fly")["sets"] == [{"kg": 20, "reps": 10}]


def test_an_old_table_does_not_delete_a_newer_exercise():
    workout.add_exercise("Push", "Cable fly")
    workout.edit_session("Push", "Push", PUSH[::-1], [])
    assert workout.sessions()["Push"] == PUSH[::-1] + ["Cable fly"]


def test_removed_and_added_back_is_kept():
    workout.edit_session("Push", "Push", PUSH, ["Chest fly"])
    assert "Chest fly" in workout.sessions()["Push"]


@pytest.mark.parametrize("name, expected", [("pull", "Push"), ("", "Push"), ("push", "push"), ("U" * 50, "U" * 20)])
def test_names_that_need_care(name, expected):
    assert workout.edit_session("Push", name, PUSH, [])[0] == expected
    assert list(workout.sessions()) == [expected, "Pull", "Legs"]


def test_removing_every_exercise_deletes_the_split_but_never_the_last_one():
    assert workout.edit_session("Push", "Push", [], PUSH)[0] is None
    assert list(workout.sessions()) == ["Pull", "Legs"]
    workout.save_sessions({"Legs": ["Abs"]})
    assert workout.edit_session("Legs", "Legs", [], ["Abs"])[0] == "Legs"
    assert workout.sessions() == {"Legs": ["Abs"]}


def test_commands_work_with_a_split_name_of_two_words():
    workout.edit_session("Push", "Upper body", PUSH, [])
    assert workout.split_args(["upper", "body", "Cable", "row"]) == ("Upper body", "Cable row")
    assert workout.split_args(["Pull", "4"]) == ("Pull", "4")
    assert workout.split_args(["Arms", "Hammer", "curl"]) == ("Arms", "Hammer curl")  # new session


# ---------- what the bot does with the data the table sends ----------
def send(payload, monkeypatch):
    """Send table data to the bot. Returns [(text, keyboard)] of its replies."""
    replies = []

    async def reply_text(text, reply_markup=None):
        replies.append((text, reply_markup))

    monkeypatch.setattr(bot, "allowed", lambda update: True)
    monkeypatch.setattr(bot.config, "WEBAPP_URL", "https://example.com/")
    message = SimpleNamespace(web_app_data=SimpleNamespace(data=json.dumps(payload)), reply_text=reply_text)
    asyncio.run(bot.on_webapp_data(SimpleNamespace(effective_message=message), None))
    return replies


def test_edit_only_saves_the_split_and_sends_updated_buttons(monkeypatch):
    order = ["Lateral raise", "Machine chest press", "Cable fly"]
    replies = send({"s": "Push", "u": "kg", "ex": [{"n": "Cable fly", "sets": [], "k": 1}],
                    "edit": {"s": "Upper", "order": order, "rm": [e for e in PUSH if e not in order]}}, monkeypatch)
    assert workout.sessions()["Upper"] == order
    assert db.workouts() == []
    (text, keyboard), = replies
    button = keyboard.keyboard[0][0]
    packed = button.web_app.url.split("d=")[1]
    table = json.loads(base64.urlsafe_b64decode(packed + "=" * (-len(packed) % 4)))
    assert "Renamed Push to Upper" in text and "Upper" in button.text
    assert (table["s"], [e["n"] for e in table["ex"]], table["o"]) == ("Upper", order, ["Pull", "Legs"])


def test_edit_and_sets_together_are_logged_under_the_new_name(monkeypatch):
    send({"s": "Push", "u": "lb", "ex": [{"n": "Chest fly", "sets": [[44, 10]]}],
          "edit": {"s": "Upper", "order": PUSH, "rm": []}}, monkeypatch)
    logged, = db.workouts()
    assert (logged["session"], logged["exercises"]) == ("Upper", [{"name": "Chest fly", "sets": [{"kg": 20.0, "reps": 10}]}])


def test_an_old_table_cannot_bring_back_a_renamed_split(monkeypatch):
    workout.edit_session("Push", "Upper", PUSH, [])
    text = send({"s": "Push", "u": "kg", "ex": [{"n": "Dips", "sets": [], "k": 1}]}, monkeypatch)[0][0]
    assert "Push" not in workout.sessions() and "was not added" in text
    text = send({"s": "Push", "u": "kg", "ex": [], "edit": {"s": "X", "order": [], "rm": PUSH}}, monkeypatch)[0][0]
    assert workout.sessions()["Upper"] == PUSH and "not saved" in text


def test_a_table_without_edits_still_works(monkeypatch):
    send({"s": "Push", "u": "kg", "ex": [{"n": "Chest fly", "sets": [[20, 10]]}]}, monkeypatch)
    assert db.workouts()[0]["session"] == "Push" and workout.sessions()["Push"] == PUSH
