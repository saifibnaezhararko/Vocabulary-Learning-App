"""Meaning-language filters: which gloss to show given a learner's preference.

Registered as a template ``builtin`` (see ``config/settings/base.py``), so
every template can use ``{{ word|meaning:meaning_lang }}`` without a
``{% load %}`` tag. Accepts a ``Word`` instance or a plain dict (several
services pass ``.values()`` rows instead of model instances).
"""

from django import template

from apps.vocabulary.models import MeaningLanguage

register = template.Library()


def _field(word, name: str) -> str:
    if isinstance(word, dict):
        return word.get(name) or ""
    return getattr(word, name, "") or ""


@register.filter
def meaning(word, lang):
    """The word's meaning in the learner's preferred language."""
    if not word:
        return ""
    primary, fallback = (
        ("english_meaning", "bengali_meaning")
        if lang == MeaningLanguage.ENGLISH
        else ("bengali_meaning", "english_meaning")
    )
    return _field(word, primary) or _field(word, fallback)


@register.filter
def other_meaning(word, lang):
    """The word's meaning in the language opposite the preference — a hint."""
    if not word:
        return ""
    field = "bengali_meaning" if lang == MeaningLanguage.ENGLISH else "english_meaning"
    return _field(word, field)
