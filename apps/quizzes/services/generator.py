import random

from apps.quizzes.models import QuizQuestion, QuizSession, QuizType
from apps.vocabulary.models import MeaningLanguage, Word


def _distractors(word: Word, field: str, count: int = 3, lang: str = MeaningLanguage.BENGALI) -> list[str]:
    others = Word.objects.filter(pack=word.pack).exclude(pk=word.pk)
    if field == "meaning":
        meaning_field = "english_meaning" if lang == MeaningLanguage.ENGLISH else "bengali_meaning"
        pool = list(others.values_list(meaning_field, flat=True))
    elif field == "synonym":
        pool = [s for w in others for s in w.synonyms if s]
    elif field == "antonym":
        pool = [a for w in others for a in w.antonyms if a]
    else:
        pool = list(others.values_list("english", flat=True))

    random.shuffle(pool)
    return pool[:count]


def _make_contextual(word: Word, lang: str = MeaningLanguage.BENGALI) -> dict:
    sentences = word.example_sentences or [f"I learned the word ____ today."]
    sentence = random.choice(sentences)
    blanked = sentence.replace(word.english, "____", 1)
    if blanked == sentence:
        blanked = sentence + " (Use: ____)"

    return {
        "prompt": blanked,
        "options": [],
        "correct_answer": word.english,
        "explanation": f"'{word.english}' fits this context. Meaning: {word.meaning_for(lang)}",
    }


def _make_active_recall(word: Word, lang: str = MeaningLanguage.BENGALI) -> dict:
    answer = word.meaning_for(lang)
    options = _distractors(word, "meaning", 3, lang=lang) + [answer]
    random.shuffle(options)
    return {
        "prompt": f"What is the meaning of '{word.english}'?",
        "options": options,
        "correct_answer": answer,
        "explanation": f"'{word.english}' means {answer}.",
    }


def _make_synonym(word: Word, lang: str = MeaningLanguage.BENGALI) -> dict | None:
    if not word.synonyms:
        return None
    correct = word.synonyms[0]
    options = _distractors(word, "synonym", 3)
    while correct in options:
        options.remove(correct)
    options = (options + [correct])[:4]
    random.shuffle(options)
    return {
        "prompt": f"Choose a synonym for '{word.english}':",
        "options": options,
        "correct_answer": correct,
        "explanation": f"Synonyms of '{word.english}': {', '.join(word.synonyms)}.",
    }


def _make_antonym(word: Word, lang: str = MeaningLanguage.BENGALI) -> dict | None:
    if not word.antonyms:
        return None
    correct = word.antonyms[0]
    options = _distractors(word, "antonym", 3)
    while correct in options:
        options.remove(correct)
    options = (options + [correct])[:4]
    random.shuffle(options)
    return {
        "prompt": f"Choose an antonym for '{word.english}':",
        "options": options,
        "correct_answer": correct,
        "explanation": f"Antonyms of '{word.english}': {', '.join(word.antonyms)}.",
    }


BUILDERS = {
    QuizType.ACTIVE_RECALL: _make_active_recall,
    QuizType.CONTEXTUAL: _make_contextual,
    QuizType.SYNONYM: _make_synonym,
    QuizType.ANTONYM: _make_antonym,
}


def build_pack_quiz(
    session: QuizSession, quiz_type: str | None = None, lang: str = MeaningLanguage.BENGALI
) -> list[QuizQuestion]:
    quiz_type = quiz_type or session.quiz_type
    builder = BUILDERS.get(quiz_type, _make_active_recall)
    words = list(session.pack.words.all())
    random.shuffle(words)

    questions = []
    order = 1
    for word in words:
        data = builder(word, lang)
        if data is None:
            continue
        q = QuizQuestion.objects.create(
            session=session,
            word=word,
            question_type=quiz_type,
            prompt=data["prompt"],
            options=data.get("options", []),
            correct_answer=data["correct_answer"],
            explanation=data.get("explanation", ""),
            order=order,
        )
        questions.append(q)
        order += 1

    session.total_questions = len(questions)
    session.save(update_fields=["total_questions"])
    return questions
