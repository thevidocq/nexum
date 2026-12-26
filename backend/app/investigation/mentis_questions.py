"""The questions the investigation asks Mentis, written in the tenant's language (Mentis answers in the language it is
asked in): plain words, no alarm payload, shown to the analyst as asked. The texts are prompts
(app.ai.prompts, group "mentis")."""

from typing import Any

from app.ai.prompts import ORIGINAL, Prompts
from app.ai.prompts.catalog import MENTIS_LANGUAGES
from app.models import Alarm, AlarmEntity

CATEGORY_WORDS = {
    "it": {"identity_access": "identità e accessi", "phishing_email": "phishing ed email",
           "malware_execution": "esecuzione di malware", "ransomware_impact": "ransomware e impatto",
           "lateral_movement": "movimento laterale", "exfiltration": "esfiltrazione",
           "network_threat": "minaccia di rete", "defense_evasion": "elusione delle difese",
           "policy_violation": "violazione di policy", "other": "altro"},
}

NONE_LISTED = {"en": "none listed", "it": "nessuna indicata"}


def classification(alarm: Alarm, entities: list[AlarmEntity], triage: dict[str, Any], organization: str,
                   language: str, prompts: Prompts = ORIGINAL) -> str:
    """After the model's first reading: the organization's knowledge of the alarm and its entities."""
    lang = language if language in MENTIS_LANGUAGES else "en"
    category = CATEGORY_WORDS.get(lang, {}).get(triage["category"], triage["category"].replace("_", " "))
    items = "; ".join(f"{e.type} {e.value}" for e in entities[:12]) or NONE_LISTED[lang]
    return prompts.render(f"mentis.classification.{lang}", {
        "organization": organization, "title": alarm.title, "category": category,
        "hypothesis": triage["hypothesis"][:400], "items": items})


def rejection(alarm: Alarm, entities: list[AlarmEntity], triage: dict[str, Any], organization: str, reason: str,
              language: str, prompts: Prompts = ORIGINAL) -> str:
    """After an analyst rejected the verdict: what the organization knows of the points of their reason."""
    lang = language if language in MENTIS_LANGUAGES else "en"
    category = CATEGORY_WORDS.get(lang, {}).get(triage["category"], triage["category"].replace("_", " "))
    items = "; ".join(f"{e.type} {e.value}" for e in entities[:12]) or NONE_LISTED[lang]
    return prompts.render(f"mentis.rejection.{lang}", {
        "organization": organization, "title": alarm.title, "category": category,
        "hypothesis": triage["hypothesis"][:400], "items": items, "request": reason.strip()[:1500]})


def enrichment(organization: str, emerged: dict[str, list[str]], language: str, prompts: Prompts = ORIGINAL) -> str:
    """Before the verdict: what emerged from the queries (accounts, addresses, hosts)."""
    lang = language if language in MENTIS_LANGUAGES else "en"
    items = "; ".join(f"{k}: {', '.join(v)}" for k, v in emerged.items())
    return prompts.render(f"mentis.enrichment.{lang}", {
        "organization": organization, "items": items})


def final(organization: str, title: str, draft: str, emerged: dict[str, list[str]], language: str,
          prompts: Prompts = ORIGINAL, rejection_reason: str | None = None) -> str:
    """Before the verdict is final: the whole picture (what the logs show, the elements involved) and, after a
    rejection, its reason."""
    lang = language if language in MENTIS_LANGUAGES else "en"
    items = "; ".join(f"{k}: {', '.join(v)}" for k, v in emerged.items()) or NONE_LISTED[lang]
    return prompts.render(f"mentis.final.{lang}", {
        "organization": organization, "title": title, "draft": draft.strip()[:1500] or "—", "items": items,
        "request": (rejection_reason or "").strip()[:1500]}, {"rejected"} if rejection_reason else ())


def request(organization: str, title: str, text: str, language: str, prompts: Prompts = ORIGINAL) -> str:
    """An analyst's follow-up request, as a question on what the organization knows."""
    lang = language if language in MENTIS_LANGUAGES else "en"
    return prompts.render(f"mentis.request.{lang}", {
        "organization": organization, "title": title, "request": text.strip()[:1500]})
