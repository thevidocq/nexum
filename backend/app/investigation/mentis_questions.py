"""The questions the investigation asks Mentis, written in the tenant's language (Mentis answers in the language it is
asked in): plain words, no alarm payload, shown to the analyst as asked."""

from typing import Any

from app.models import Alarm, AlarmEntity

CATEGORY_WORDS = {
    "it": {"identity_access": "identità e accessi", "phishing_email": "phishing ed email",
           "malware_execution": "esecuzione di malware", "ransomware_impact": "ransomware e impatto",
           "lateral_movement": "movimento laterale", "exfiltration": "esfiltrazione",
           "network_threat": "minaccia di rete", "policy_violation": "violazione di policy", "other": "altro"},
}

CLASSIFICATION = {
    "en": ("Alarm of {org}: \"{title}\", classified as {category}: {hypothesis} Involved: {items}. What do our "
           "procedures, asset inventory, accounts and past tickets say about these entities and this kind of alarm: "
           "who or what they are, how critical they are, what to verify, what to do and whom to escalate to?"),
    "it": ("Allarme di {org}: \"{title}\", classificato come {category}: {hypothesis} Coinvolti: {items}. Cosa dicono "
           "le nostre procedure, l'inventario degli asset, gli account e i ticket passati su queste entità e su questo "
           "tipo di allarme: chi o cosa sono, quanto sono critici, cosa verificare, cosa fare e a chi fare escalation?"),
}

ENRICHMENT = {
    "en": ("During the investigation of an alarm of {org}, these elements emerged from the logs: {items}. For each, "
           "what do our asset inventory, accounts, procedures and past tickets say (owner, role, whether it is known "
           "or expected, earlier incidents)?"),
    "it": ("Durante l'indagine di un allarme di {org} sono emersi dai log questi elementi: {items}. Per ciascuno, "
           "cosa dicono l'inventario degli asset, gli account, le procedure e i ticket passati (responsabile, ruolo, "
           "se è noto o atteso, incidenti precedenti)?"),
}

FINAL = {
    "en": ("Investigation of an alarm of {org}: \"{title}\". What the logs show: {draft} Elements involved: {items}. "
           "On this whole picture, what do our procedures, asset inventory, accounts and past tickets say: is it known "
           "or expected, who owns what is involved, what to do and whom to escalate to?"),
    "it": ("Indagine su un allarme di {org}: \"{title}\". Cosa mostrano i log: {draft} Elementi coinvolti: {items}. "
           "Su questo quadro complessivo, cosa dicono le nostre procedure, l'inventario degli asset, gli account e i "
           "ticket passati: è noto o atteso, chi è responsabile di ciò che è coinvolto, cosa fare e a chi fare "
           "escalation?"),
}

REQUEST = {
    "en": ("About an alarm of {org}: \"{title}\". The analyst asks: {request} What do our procedures, asset "
           "inventory, accounts and past tickets say about it?"),
    "it": ("Su un allarme di {org}: \"{title}\". L'analista chiede: {request} Cosa dicono in merito le nostre "
           "procedure, l'inventario degli asset, gli account e i ticket passati?"),
}

NONE_LISTED = {"en": "none listed", "it": "nessuna indicata"}


def classification(alarm: Alarm, entities: list[AlarmEntity], triage: dict[str, Any], organization: str,
                   language: str) -> str:
    """After the model's first reading: the organization's knowledge of the alarm and its entities."""
    lang = language if language in CLASSIFICATION else "en"
    category = CATEGORY_WORDS.get(lang, {}).get(triage["category"], triage["category"].replace("_", " "))
    items = "; ".join(f"{e.type} {e.value}" for e in entities[:12]) or NONE_LISTED[lang]
    return CLASSIFICATION[lang].format(org=organization, title=alarm.title, category=category,
                                       hypothesis=triage["hypothesis"][:400], items=items)


def enrichment(organization: str, emerged: dict[str, list[str]], language: str) -> str:
    """Before the verdict: what emerged from the queries (accounts, addresses, hosts)."""
    lang = language if language in ENRICHMENT else "en"
    items = "; ".join(f"{k}: {', '.join(v)}" for k, v in emerged.items())
    return ENRICHMENT[lang].format(org=organization, items=items)


def final(organization: str, title: str, draft: str, emerged: dict[str, list[str]], language: str) -> str:
    """Before the verdict is final: the whole picture (what the logs show, the elements involved)."""
    lang = language if language in FINAL else "en"
    items = "; ".join(f"{k}: {', '.join(v)}" for k, v in emerged.items()) or NONE_LISTED[lang]
    return FINAL[lang].format(org=organization, title=title, draft=draft.strip()[:1500] or "—", items=items)


def request(organization: str, title: str, text: str, language: str) -> str:
    """An analyst's follow-up request, as a question on what the organization knows."""
    lang = language if language in REQUEST else "en"
    return REQUEST[lang].format(org=organization, title=title, request=text.strip()[:1500])
