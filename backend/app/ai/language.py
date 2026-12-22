"""The language of a question, so its answer is written in it (shared with Mentis: app/services/language.py there;
Nexum answers in the languages of its UI, `LANGUAGES`).

The prompts are in English and the passages are often half English (product names, field names,
CSV headers): a short Italian question ("Che EDR ha NTR-DC01?") was answered in English. The
language is now identified in code and given to the model with the question (prompts.user_message);
the answer check compares the answer's language with it (level 1, kind "language").

Identification: langid.py (Lui & Baldwin, "langid.py: An Off-the-shelf Language Identification
Tool", ACL 2012), a naive Bayes model over byte n-grams, in its maintained form py3langid. It is
restricted to the languages Mentis answers in (`MENTIS_ANSWER_LANGUAGES`), with normalised
probabilities. Identifiers (hosts, IP addresses, codes, addresses, commands) are taken out first:
they are the same in every language. A short question with a low probability is read together with
the user's earlier questions of the chat; still unsure, no language is given (the model then follows
the question, as before).
"""

import re
import threading
from functools import lru_cache

LANGUAGES = ("it", "en")  # Nexum's UI languages (frontend/src/i18n); Mentis reads them from MENTIS_ANSWER_LANGUAGES
NAMES = {"it": "Italian", "en": "English", "fr": "French", "de": "German", "es": "Spanish", "pt": "Portuguese",
         "nl": "Dutch", "pl": "Polish", "ro": "Romanian", "cs": "Czech", "sv": "Swedish", "da": "Danish",
         "fi": "Finnish", "el": "Greek", "hu": "Hungarian", "tr": "Turkish", "ru": "Russian", "uk": "Ukrainian"}
QUESTION_CONFIDENCE = 0.8  # below it the question alone does not tell its language
ANSWER_CONFIDENCE = 0.9    # the answer check flags a language only when it is clear ...
ANSWER_MIN_WORDS = 8       # ... and the answer has enough words of its own

# Words that are the same in every language: anything with a digit or joined by - _ . : / @ \ (NTR-DC01,
# 10.20.1.10, svc_backup, C:\Windows), addresses, inline code, and all-caps acronyms (EDR, VPN, SOC).
_SAME_EVERYWHERE = re.compile(r"`[^`]*`|\b\w+://\S+|\S+@\S+|\S*\d\S*|\S+[-_.:/@\\]\S+|\b[A-Z]{2,}s?\b")


_loading = threading.Lock()


def _identifier():
    """The identifier, loaded once per process. One load at a time: runs start in parallel threads, and each load
    unpacks the whole model (about 70 MB) in the temporary directory before reading it."""
    with _loading:
        return _load()


@lru_cache(maxsize=1)
def _load():
    from py3langid.langid import MODEL_DIR, MODEL_FILE, LanguageIdentifier

    ident = LanguageIdentifier.from_modelpath(MODEL_DIR / MODEL_FILE, norm_probs=True)
    ident.set_languages(languages())
    return ident


def languages() -> list[str]:
    return [c for c in LANGUAGES if c in NAMES]


def plain(text: str) -> str:
    return " ".join(_SAME_EVERYWHERE.sub(" ", text or "").split())


def detect(text: str) -> tuple[str, float] | None:
    """(language code, probability) of a text's own words, or None when it has none."""
    words = plain(text)
    if not re.search(r"[^\W\d_]{2,}", words):
        return None
    code, prob = _identifier().classify(words)
    return code, float(prob)


def of_question(question: str, earlier: list[str] | None = None) -> str | None:
    """The language to answer in: the question's, or the chat's questions' when the question is too
    short to tell ("SLA P1?"). None when unsure."""
    if len(languages()) == 1:
        return languages()[0]
    found = detect(question)
    if found and found[1] >= QUESTION_CONFIDENCE:
        return found[0]
    if earlier:
        found = detect("\n".join([*earlier[-4:], question]))
        if found and found[1] >= QUESTION_CONFIDENCE:
            return found[0]
    return None


def of_texts(texts: list[str]) -> str | None:
    """The language most of these texts are written in, when clear: the user's questions in other
    chats, else the passages found, for a first question too short to tell ("KRBTGT?", 0.9.21)."""
    found = detect("\n".join(t for t in texts if t)[:4000]) if any(texts) else None
    return found[0] if found and found[1] >= QUESTION_CONFIDENCE else None


def of_answer(text: str) -> str | None:
    """The answer's language, only when clear (enough words of its own, high probability)."""
    if len(plain(text).split()) < ANSWER_MIN_WORDS:
        return None
    found = detect(text)
    return found[0] if found and found[1] >= ANSWER_CONFIDENCE else None


def name(code: str | None) -> str | None:
    return NAMES.get(code or "")
