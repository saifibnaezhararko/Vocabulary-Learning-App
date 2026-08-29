# Lexora

Learn. Remember. Speak.
Live Link : https://lexora-sipb.onrender.com/

A vocabulary and English-learning app for GRE and IELTS preparation, built
Bengali-first. Every word carries its meaning in both Bangla and English, and
the learner picks which one they want to see.

It is a Django application with no JavaScript framework behind it. HTMX handles
the interactive bits, the CSS is hand-written, and there is no build step to run
before the server starts.

---

## Why this exists

Most vocabulary apps are a flashcard queue with a streak counter bolted on. That
works, up to a point, but it quietly hides the problems that actually cost marks
in an exam. You never see *ingenious* and *ingenuous* on the same screen, so you
never learn to tell them apart. You get a progress bar that says 60% without
telling you whether those words will survive until the exam. And you drill words
in isolation, which is the one context in which you will never meet them again.

Lexora is an attempt to build the app around those gaps instead of around the
flashcard.

---

## Features

**Core study**

- A review queue scheduled by SM-2, the spaced repetition algorithm Anki uses
- Flashcard decks with a five-level ladder, in the style of Magoosh's app
- 62 word packs, 1,468 words, unlocked in sequence as you finish the one before
- A dictionary across the whole word bank, including words you have not unlocked
- Leaderboard, XP, levels, daily goals, streaks and achievement badges

**Practice modes**

- Word Rush, a timed round where your answer speed feeds the scheduler
- Dictation, where you hear the word and type it, so nothing is multiple-choice
- Trap Words, which drills confusable pairs head to head
- Learn Mode, a recognise-then-produce ladder
- Match, a pairing game
- Quizzes in four shapes: word to meaning, fill in the blank, synonym, antonym

**Exploration**

- Ambient Reader, which rewrites text you are already reading to contain exam words
- Word Roots, grouping the bank into Latin and Greek families
- Constellation, the same families drawn as a force-directed graph
- Picture Vocab, matching a photograph to an abstract word
- Debate Arena, where you argue against an AI opponent and have to land the words

**Personal**

- Exam Forecast, which predicts what you will still know on your exam date
- Flashback, a recap of what you reviewed yesterday
- Custom decks and cards of your own, graded on the same scheduler
- Add your own words to the bank
- Bookmarks with private notes
- Community mnemonics, with voting
- A feedback board where feature requests can be voted on

There is also a grammar section with topics, exercises and mock tests. The
machinery works, but it currently ships with almost no content, so treat it as
scaffolding rather than a finished feature.

---

## How the learning science is actually implemented

Three ideas hold the app together, and each one is a real implementation rather
than a label.

### Spaced repetition

`apps/vocabulary/services/srs.py` is a full SuperMemo-2 scheduler. Each word
keeps an ease factor, intervals run 1 day, then 6 days, then interval times ease,
capped at a year. A lapse resets the interval and takes 0.2 off the ease, which
is what stops a word you keep missing from vanishing for a month.

Two other schedulers sit alongside it. The flashcard decks run a Leitner
five-box ladder, stored on the same record as the SM-2 numbers so that a deck
round feeds the review queue for free. The Exam Forecast uses the Ebbinghaus
retention curve, `R = e^(-t/S)`, with stability taken from the card's current
interval, to estimate what you will still know on a given date.

When the learner does not grade themselves, SM-2 quality is inferred from how
long they took to answer: under five seconds is a 5, under twelve is a 4, slower
than that is a 3.

### Contextual learning

There is no single algorithm for this one, so it is spread across several
features.

The Ambient Reader inverts the synonym lists already attached to every word,
which gives a direct common-word to exam-word index, and uses it to swap a small
percentage of any text you paste in. No language model is involved. Fill-in-the-blank
questions are cloze deletions built from each word's example sentences. Word
Roots and Constellation group the bank by morphology. Trap Words discovers
confusable pairs from the bank itself, by edit distance under two combined with
a check that the two meanings are not synonyms, rather than from a list somebody
typed out by hand.

### Active recall

Learn Mode runs a three-stage ladder: recognise, produce, done. Two correct
answers move a word up, and a miss moves it back down, because being able to
pick a word out of four options is not the same as being able to summon it.

Dictation and the Debate Arena are the free-recall end of that. Landing a word
correctly in a live argument is graded into the scheduler as a confident success,
since using a word is stronger evidence than recognising one.

---

## Tech stack

| Layer | Choice |
| --- | --- |
| Backend | Django 5, five apps, around 9,900 lines of Python |
| Database | SQLite in development, PostgreSQL in production |
| Frontend | HTMX 2 and vanilla JavaScript, hand-written CSS |
| Static files | WhiteNoise with hashed manifest storage |
| Server | Gunicorn |
| Optional AI | Gemini 2.5 Flash for the debate opponent and tailored examples |
| Optional images | Pexels for Picture Vocab |

Both optional integrations degrade gracefully. With no API key set, the debate
opponent falls back to an offline generator and Picture Vocab reports itself as
unavailable. Nothing raises.

The app also ships as a PWA, with a manifest, a service worker and an offline
fallback, and it respects the system light and dark theme.

---

## Getting started

You need Python 3.12 or newer.

```bash
git clone <your-repo-url>
cd Vocabulary-Learning-App

python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

pip install -r requirements.txt

cp .env.example .env             # Windows: copy .env.example .env

python manage.py migrate
python manage.py bootstrap_data  # loads the starter word packs
python manage.py createsuperuser
python manage.py runserver
```

The app is then at http://127.0.0.1:8000/.

`manage.py` defaults to `config.settings.dev`, so you do not need to set
`DJANGO_SETTINGS_MODULE` locally.

---

## Configuration

Everything is read from the environment, and `.env.example` documents each
setting with the reasoning behind it. The ones that matter:

| Variable | Purpose |
| --- | --- |
| `DJANGO_SECRET_KEY` | Required in production |
| `DJANGO_DEBUG` | Defaults to `True` |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated, defaults to localhost |
| `DATABASE_URL` | A Postgres connection string. Overrides the `DB_*` variables |
| `DB_ENGINE`, `DB_NAME`, `DB_USER`, ... | Used when `DATABASE_URL` is unset |
| `DJANGO_DB_BACKED_MEDIA` | Store uploads in the database instead of on disk |
| `GOOGLE_API_KEY` | Optional. Enables the Debate Arena and tailored examples |
| `PEXELS_API_KEY` | Optional. Enables Picture Vocab |

`DJANGO_DB_BACKED_MEDIA` exists because most container hosts, and every free
tier, throw away the filesystem between deploys. On those, an upload written to
disk is lost rather than saved.

---

## Management commands

```
bootstrap_data       Load the starter content, but only into an empty database
seed_words           Seed sample packs and grammar topics
import_wordlist      Import words from the parsed source wordlist JSON
import_exam_words    Build the GRE and IELTS packs from the bundled word bank
fix_word_data        Repair Bengali meanings and fill in missing fields
warm_picture_cache   Pre-fetch Picture Vocab photos so the drill loads instantly
```

`bootstrap_data` is safe to run on every deploy. It checks whether the database
already has words and leaves it alone if so, because a deploy step cannot ask
whether it is the first one.

---

## Project layout

```
apps/
  accounts/      Login, registration, profile
  common/        Shared helpers, the seed fixture, stored-file media
  vocabulary/    The core: words, packs, SRS, and every practice mode
    data/        Bundled word banks and root definitions
    services/    SRS, gamification, forecast, ambient, roots, AI, pictures
  quizzes/       Quiz session generation and grading
  grammar/       Topics, exercises and mock tests
  feedback/      Feature requests and voting
config/
  settings/      base.py, dev.py, prod.py
static/          CSS, JS, manifest, icons, logo
templates/       Around 50 templates, all extending base.html
scripts/         One-off parsers for the source wordlist PDF
```

---

## Tests

```bash
python manage.py test
```

89 tests across `vocabulary`, `accounts`, `common` and `feedback`. The suite
takes a couple of minutes, so during development it is worth narrowing it:

```bash
python manage.py test apps.vocabulary
```

---

## Deployment

The production settings module is `config.settings.prod`. It forces HTTPS,
marks the session and CSRF cookies secure, and reads the forwarded-proto header
so that a platform terminating TLS at its edge does not cause a redirect loop.

A typical deploy is:

```bash
pip install -r requirements.txt
python manage.py collectstatic --noinput
python manage.py migrate
python manage.py bootstrap_data
gunicorn config.wsgi:application
```

Set `DJANGO_SETTINGS_MODULE=config.settings.prod`, provide `DATABASE_URL`, and
put the deployed hostname in `DJANGO_ALLOWED_HOSTS`. On a custom domain you also
need `DJANGO_CSRF_TRUSTED_ORIGINS`.

---

## A note on the word bank

The starter packs were imported from a freely distributed GRE and IELTS
wordlist PDF, and the pack descriptions still credit it as the source. That
attribution is deliberate and should stay.

---

## License

MIT. See [LICENSE](LICENSE).
