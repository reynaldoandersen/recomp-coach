


# Recomp Coach

Recomp Coach is a Telegram bot that tracks food, workouts and body weight. You send a photo of your
meal and the bot estimates the calories and protein. You log your gym sets in a table inside the chat,
and `/report` sends back a dashboard with your progress.

I built it for my own body recomposition goal (build muscle, lose fat), and it runs all day on a free
Google Cloud VM.

<p align="center">
  <img src="docs/report.png" width="340" alt="Dashboard with calories, protein, weight, waist and strength charts">
  &nbsp;&nbsp;
  <img src="docs/workout-table.png" width="300" alt="Workout table with weight and reps for each set">
</p>

*Left: the `/report` dashboard. Right: the workout table. All data in these pictures is made up.*

## Demo video
https://github.com/user-attachments/assets/76ad5388-c4a5-4159-a26c-970a4cc95a63

## Try the dashboard first (no keys needed)

You need Python 3.10 or newer. Run these commands one by one:

```bash
git clone https://github.com/reynaldoandersen/recomp-coach.git
cd recomp-coach
python -m venv .venv
```

Turn on the virtual environment:

```bash
.venv\Scripts\activate           # Windows
source .venv/bin/activate        # Mac or Linux
```

Then install the packages and run the demo:

```bash
pip install -r requirements.txt
python demo.py
```

The demo fills a temporary database with made-up data and saves the dashboard to `docs/report.png`. It
also prints a link that opens the workout table in your browser.

## Set up your own bot

Do the steps above first, then run everything below from the `recomp-coach` folder.

1. **Create the Telegram bot.** Message [@BotFather](https://t.me/BotFather), send `/newbot` and copy the token.
2. **Get an AI key.** Go to [Google AI Studio](https://aistudio.google.com) and click *Get API key*. The free
   tier is enough. You can also use Claude with a key from [console.anthropic.com](https://console.anthropic.com).
3. **Make your settings file.** Copy `.env.example` to `.env`, then paste in the token and the key. For Claude,
   also set `AI_PROVIDER=claude`.
4. **Describe yourself.** Copy `profile.example.txt` to `profile.txt` and fill in your height, goal and usual
   meals. The AI reads this file before it answers.
5. **Run the bot.** Use `python bot.py`, then send `/start` to your bot in Telegram. It replies with your user ID.
6. **Lock the bot to you.** Put that ID in `.env` as `ALLOWED_USER_ID`, stop the bot with Ctrl+C and run it
   again. Now it only answers you.

To copy the two files from the terminal:

```bash
cp .env.example .env
cp profile.example.txt profile.txt
```

(In the old Windows Command Prompt, use `copy` instead of `cp`.)

### Workout table (optional)

Telegram can only open the table from a public https address. GitHub Pages is free:

1. Create a new public GitHub repo and upload `webapp/index.html` to it.
2. Go to *Settings > Pages*, choose *Deploy from a branch*, then `main` and `/ (root)`.
3. Set `WEBAPP_URL=https://<your-username>.github.io/<repo-name>/` in `.env` and restart the bot.

If `webapp/index.html` changes later, upload it to that repo again.

Without it, `/workout` still works with text. You type one line per exercise:

| You type | Meaning |
|---|---|
| `40x10,9,8` | 3 sets at 40 kg with 10, 9 and 8 reps |
| `100lbx8` | 1 set at 100 lb, saved in kg |
| `40x10 35x8,8` | 1 set at 40 kg, then 2 sets at 35 kg |
| `-` | skipped |

### Run it all day (optional)

I use a free Google Cloud **e2-micro** VM (Debian 12, standard persistent disk, in `us-west1`, `us-central1` or
`us-east1`). Copy the project folder to the VM, including your `.env` and `profile.txt`, then run:

```bash
cd ~/recomp-coach
bash deploy/setup.sh
```

The script installs the packages and starts the bot as a system service. To see the logs or restart it:

```bash
journalctl -u recomp-bot -f
sudo systemctl restart recomp-bot
```

## What it can do

- **Food photos:** send a photo with an optional caption like "ate half". The bot logs the meal and tells you
  what is left for the day. Every log has an Undo button.
- **Plain text:** "weight 72.5 waist 84", "yesterday dinner: duck and rice" or "that rice was 2 cups, not 1".
- **Workouts:** the table is pre-filled with your last weights. You can switch between kg and lb, skip an
  exercise or add a new one. After saving, the bot compares each exercise with last time.
- **Your own splits:** tap *Edit* in the table to rename a split, change the order of the exercises or remove
  the ones you don't do anymore. The history you already logged is kept.
- **Reminders:** a message at 21:30 if you logged fewer than two meals. You can also get a reminder to log
  your meal at fixed times, for example `MEAL_REMINDERS=12:00,19:00` in `.env`.

| Command | What it does |
|---|---|
| `/workout` | Log a gym session |
| `/exercises`, `/addex`, `/removeex` | See and change the exercises in each session |
| `/today` | Today's meals and what is left |
| `/report` | Dashboard image |
| `/week` | Weekly review written by the AI |
| `/missing` | Days with missing logs |
| `/undo` | Remove the last meal |
| `/export` | Download a JSON backup |

## How it works

```
Telegram  -->  bot.py  -->  workout.py   sets typed in the right format, no AI needed
                       -->  coach.py     everything else, sent to Gemini or Claude
                                |
                                v
                              db.py       SQLite: days, meals, workouts, settings
                                |
                                v
                            report.py     dashboard image, sent back to Telegram
```

- The AI cannot write to the database by itself. It asks the bot to run a function (for example `log_meal`),
  the bot runs it, and the AI sees the result before it replies.
- Workout lines in the right format are read without the AI, so they are instant and still work when the AI
  service is down.
- If the main Gemini model is busy, the bot tries again and then switches to a lighter model.

| File | What is inside |
|---|---|
| `bot.py` | Telegram commands, messages and the reminder |
| `coach.py` | AI instructions, the functions it can call, Gemini and Claude code |
| `workout.py` | Exercise lists, the set parser, comparison with last time |
| `report.py` | The dashboard (Matplotlib) |
| `db.py` | SQLite storage |
| `config.py` | Reads `.env` and `profile.txt` |
| `demo.py` | Dashboard demo with made-up data |
| `webapp/index.html` | The workout table (Telegram Mini App) |
| `deploy/setup.sh` | Server install script |
| `tests/` | Tests for the set parser |

Built with Python, python-telegram-bot, Gemini and Claude APIs, SQLite, Matplotlib and Google Cloud.

## Settings in `.env`

| Name | Default | What it is |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | none | Token from BotFather |
| `ALLOWED_USER_ID` | none | Your Telegram user ID |
| `AI_PROVIDER` | `gemini` | `gemini` or `claude` |
| `GEMINI_API_KEY`, `ANTHROPIC_API_KEY` | none | Key for the AI you chose |
| `KCAL_TARGET`, `PROTEIN_TARGET` | `2000`, `100` | Daily targets, change them to yours |
| `GOAL_DATE` | empty | Date you want to reach your goal |
| `REMINDER_TIME`, `TZ_NAME` | `21:30`, `Asia/Hong_Kong` | Evening check time and time zone |
| `MEAL_REMINDERS` | empty | Times for meal reminders, e.g. `12:00,19:00` |
| `WEBAPP_URL` | empty | Address of the workout table |
| `GEMINI_MODEL`, `GEMINI_FALLBACKS`, `CLAUDE_MODEL` | see `.env.example` | AI models |

## Tests

```bash
pip install pytest
python -m pytest
```

The tests check how the bot reads a workout line (kg, lb, mixed weights, skipped and invalid lines), the
reminders, editing a split, and that the chat memory starts fresh each day.

## Privacy

Your keys (`.env`), your profile (`profile.txt`) and your logs (`*.db`, `seed.json`) stay on your own machine and
are ignored by Git. Your messages and photos are sent to the AI provider you choose. On Gemini's free tier, Google
may use them to improve its products.

## License

[MIT](LICENSE)
