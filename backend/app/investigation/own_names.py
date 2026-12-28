"""Nexum's own names in a text of the verdict. The prompt asks for plain words, but a model sometimes writes the name of a
tool ("related_alarms found nothing") or a code (identity_access): the customer who reads the comment knows neither."""

import re
from typing import Any

from app.investigation.mentis_questions import CATEGORY_WORDS

WORDS = {
    "en": {**{k: k.replace("_", " ") for k in CATEGORY_WORDS["it"]},
           "query_source": "log queries", "describe_table": "table schema", "related_alarms": "search for related alarms",
           "integration_lookup": "integration lookup", "threat_guidance": "threat guidance",
           "propose_verdict": "verdict", "classify_alarm": "classification", "chain_candidates": "candidate alarms",
           "true_positive_malicious": "malicious true positive", "true_positive_authorized": "authorized activity",
           "false_positive": "false positive"},
    "it": {**CATEGORY_WORDS["it"],
           "query_source": "query sui log", "describe_table": "schema della tabella",
           "related_alarms": "ricerca degli allarmi correlati", "integration_lookup": "consultazione delle integrazioni",
           "threat_guidance": "guida per la minaccia", "propose_verdict": "verdetto", "classify_alarm": "classificazione",
           "chain_candidates": "allarmi candidati", "true_positive_malicious": "vero positivo malevolo",
           "true_positive_authorized": "attività autorizzata", "false_positive": "falso positivo"},
}
# Only names no one writes in a sentence: "exfiltration" and "other" are words.
WORDS = {lang: {k: v for k, v in names.items() if "_" in k} for lang, names in WORDS.items()}
NAME = re.compile(r"(?<![\w./\\-])(`?)(" + "|".join(sorted(WORDS["en"], key=len, reverse=True)) + r")\1(?![\w/\\-])")
STARTS = re.compile(r"(?:^|[.!?]\s+|\n\s*(?:[-*]\s+)?)$")
CODE = re.compile(r"(```.*?```|`[^`\n]*`)", re.DOTALL)  # a command, a query: as it was run


def plain(value: Any, language: str) -> Any:
    """The texts of a verdict in plain words. A field that is only a code (the category) keeps it."""
    if isinstance(value, dict):
        return {k: plain(v, language) for k, v in value.items()}
    if isinstance(value, list):
        return [plain(v, language) for v in value]
    if not isinstance(value, str) or value.strip() in WORDS["en"]:
        return value
    words = WORDS.get(language, WORDS["en"])
    out = ""
    for part in CODE.split(value):
        if CODE.fullmatch(part) and not NAME.fullmatch(part):
            out += part
            continue
        at = 0
        for m in NAME.finditer(part):
            out += part[at:m.start()]
            word = words[m[2]]
            out += word[0].upper() + word[1:] if STARTS.search(out) else word
            at = m.end()
        out += part[at:]
    return out
