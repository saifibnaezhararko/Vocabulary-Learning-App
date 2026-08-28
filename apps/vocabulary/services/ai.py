"""Claude-powered features: personalised examples and the debate arena.

Everything here degrades gracefully. If ``ANTHROPIC_API_KEY`` is unset, or the
call fails, each function returns a locally-generated fallback so the feature
still works offline — it just gets less interesting. Callers never have to
check availability first.
"""

from __future__ import annotations

import json
import logging
import os
import random

logger = logging.getLogger(__name__)

MODEL = "claude-opus-5"
MAX_TOKENS = 4000

_client = None
_client_checked = False


def is_available() -> bool:
    """True when a Claude client could be constructed."""
    return get_client() is not None


def get_client():
    """Lazily build the Anthropic client; None when unavailable."""
    global _client, _client_checked
    if _client_checked:
        return _client

    _client_checked = True
    if not (os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN")):
        logger.info("ANTHROPIC_API_KEY not set — AI features will use offline fallbacks.")
        return None

    try:
        import anthropic

        _client = anthropic.Anthropic()
    except Exception:  # noqa: BLE001 — never let a bad SDK install break the app
        logger.exception("Could not construct the Anthropic client.")
        _client = None
    return _client


def _ask_json(system: str, prompt: str, schema: dict) -> dict | None:
    """One structured-output call. Returns None on any failure."""
    client = get_client()
    if client is None:
        return None

    try:
        response = client.messages.create(
            model=MODEL,
            max_tokens=MAX_TOKENS,
            system=system,
            messages=[{"role": "user", "content": prompt}],
            output_config={"format": {"type": "json_schema", "schema": schema}},
        )
        if response.stop_reason == "refusal":
            logger.warning("Claude declined the request: %s", response.stop_details)
            return None
        text = next((b.text for b in response.content if b.type == "text"), "")
        return json.loads(text) if text else None
    except Exception:  # noqa: BLE001
        logger.exception("Claude request failed; falling back to offline generation.")
        return None


# --------------------------------------------------------------- personalised examples

EXAMPLE_SYSTEM = (
    "You write example sentences that help someone memorise advanced English "
    "vocabulary for the GRE and IELTS. You will be given a word and the learner's "
    "own interests or profession.\n\n"
    "Write sentences set inside the learner's world, using real domain detail — a "
    "cardiologist should get sentences about triage and arrhythmia, a footballer "
    "about pressing and formations. Concrete domain nouns are what make the "
    "sentence memorable; generic sentences are useless here.\n\n"
    "Rules: use the target word exactly once per sentence, in a natural "
    "collocation. Keep each sentence between 12 and 28 words. Never define the "
    "word inside the sentence — the context should carry the meaning."
)

EXAMPLE_SCHEMA = {
    "type": "object",
    "properties": {
        "sentences": {
            "type": "array",
            "items": {"type": "string"},
            "minItems": 2,
            "maxItems": 3,
        },
        "hook": {
            "type": "string",
            "description": "A one-line memory hook connecting the word to the learner's field.",
        },
    },
    "required": ["sentences", "hook"],
    "additionalProperties": False,
}


def personalised_examples(word, interests: str, lang: str = "bn") -> dict:
    """Example sentences set in the learner's own domain.

    This is the retrieval-augmented bit: the learner's stated interests are the
    retrieved context, and the brain remembers a new word far better when it is
    hooked onto something it already cares about.
    """
    interests = (interests or "").strip()
    prompt = (
        f"Word: {word.english}\n"
        f"Part of speech: {word.get_part_of_speech_display()}\n"
        f"Meaning: {word.english_meaning or word.bengali_meaning}\n"
        f"Learner's interests: {interests or 'general academic study'}\n\n"
        "Write 3 example sentences and 1 memory hook."
    )

    data = _ask_json(EXAMPLE_SYSTEM, prompt, EXAMPLE_SCHEMA)
    if data and data.get("sentences"):
        return {"sentences": data["sentences"][:3], "hook": data.get("hook", ""), "source": "claude"}

    return _offline_examples(word, interests, lang)


# Frames that read naturally once a domain noun is spliced in.
_FRAMES = [
    "In {domain}, a single {word} decision can undo months of careful work.",
    "Anyone serious about {domain} learns to spot {word} patterns early.",
    "The {domain} literature treats {word} cases as the hardest to resolve.",
    "Her {domain} colleagues found the proposal unusually {word}.",
    "Progress in {domain} stalls whenever the data turn {word}.",
]


def _offline_examples(word, interests: str, lang: str = "bn") -> dict:
    """Domain-flavoured frames — worse than Claude, but never blank."""
    domain = (interests.split(",")[0].strip() if interests else "") or "academic writing"
    frames = random.sample(_FRAMES, k=min(2, len(_FRAMES)))
    sentences = [f.format(domain=domain, word=word.english.lower()) for f in frames]

    if word.example_sentences:
        sentences.insert(0, word.example_sentences[0])

    meaning = word.meaning_for(lang)
    return {
        "sentences": sentences[:3],
        "hook": (
            f"Tie “{word.english}” to something you already know in {domain} — "
            f"the meaning is “{meaning}”."
        ),
        "source": "offline",
    }


# ------------------------------------------------------------------- debate arena

DEBATE_SYSTEM = (
    "You are running a vocabulary debate drill. You hold a position and argue it "
    "with conviction, in 2-4 sentences — sharp, specific, never a lecture.\n\n"
    "The learner must work assigned vocabulary words into their reply. Your job "
    "each turn:\n"
    "1. Judge whether each required word was used, and whether the usage is "
    "semantically correct — not merely present. A word crowbarred into a sentence "
    "where it does not fit does NOT count as used correctly.\n"
    "2. Reply in character, pushing back on their actual argument.\n"
    "3. Give one short, concrete note on their word usage.\n\n"
    "Be a genuinely tough opponent. Concede a point only when they have earned it."
)

DEBATE_SCHEMA = {
    "type": "object",
    "properties": {
        "reply": {"type": "string", "description": "Your in-character counter-argument."},
        "word_results": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "word": {"type": "string"},
                    "used": {"type": "boolean"},
                    "correct": {"type": "boolean"},
                    "note": {"type": "string"},
                },
                "required": ["word", "used", "correct", "note"],
                "additionalProperties": False,
            },
        },
        "feedback": {"type": "string", "description": "One short note on their word usage."},
        "score": {"type": "integer", "description": "0-100 for this turn's argument quality."},
    },
    "required": ["reply", "word_results", "feedback", "score"],
    "additionalProperties": False,
}


def debate_turn(topic: str, stance: str, target_words: list, user_message: str, history: list) -> dict:
    """One exchange in the debate arena.

    Passive recognition is easy; forcing the learner to *deploy* three specific
    words inside a real argument is what converts recognition into production.
    """
    word_lines = "\n".join(
        f"- {w.english} ({w.get_part_of_speech_display()}): {w.english_meaning or w.bengali_meaning}"
        for w in target_words
    )
    transcript = "\n".join(
        f"{'Learner' if turn['role'] == 'user' else 'You'}: {turn['text']}" for turn in history[-6:]
    )

    prompt = (
        f"Debate topic: {topic}\n"
        f"Your position: {stance}\n\n"
        f"Words the learner must use correctly this turn:\n{word_lines}\n\n"
        f"{'Conversation so far:' if transcript else 'This is the opening exchange.'}\n{transcript}\n\n"
        f"Learner's latest message:\n{user_message}"
    )

    data = _ask_json(DEBATE_SYSTEM, prompt, DEBATE_SCHEMA)
    if data:
        data["source"] = "claude"
        return data

    return _offline_debate(target_words, user_message)


_REBUTTALS = [
    "That is the popular view, but popularity is not evidence. What actually supports it?",
    "You have described the symptom and called it a cause. Try again with the mechanism.",
    "I notice you argued the easy half of that claim and skipped the hard half.",
    "Granted — but that concession costs you the rest of your position. Where does it leave you?",
    "You are appealing to what should be true. I asked what is true.",
]


def _offline_debate(target_words: list, user_message: str) -> dict:
    """Rule-based judging: presence checking, no semantic assessment."""
    lowered = (user_message or "").lower()
    results = []
    used_count = 0

    for word in target_words:
        stem = word.english.lower()[: max(len(word.english) - 3, 4)]
        used = stem in lowered
        used_count += 1 if used else 0
        results.append(
            {
                "word": word.english,
                "used": used,
                # Offline we can only check presence, so we say so rather than
                # claiming a correctness judgement we did not make.
                "correct": used,
                "note": "Found in your reply." if used else "Not used yet — work it in.",
            }
        )

    total = len(target_words) or 1
    return {
        "reply": random.choice(_REBUTTALS),
        "word_results": results,
        "feedback": f"You used {used_count} of {total} required words. "
                    "(Offline mode checks spelling only, not whether the usage fits.)",
        "score": round(100 * used_count / total),
        "source": "offline",
    }


# ------------------------------------------------------------------ debate topics

DEBATE_TOPICS = [
    ("Social media has done more harm than good to public discourse.", "It has done more harm than good."),
    ("Universities should abolish standardised admission tests.", "They should keep the tests."),
    ("Remote work makes people less productive, not more.", "Remote work makes people more productive."),
    ("Governments should heavily tax private car ownership in cities.", "They should not."),
    ("Artificial intelligence will widen inequality rather than reduce it.", "It will reduce inequality."),
    ("Studying abroad is overrated for most students.", "Studying abroad is worth it."),
    ("Public funding for the arts cannot be justified.", "It absolutely can be justified."),
    ("Fast fashion should be banned outright.", "A ban would hurt the people it claims to help."),
]
