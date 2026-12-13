"""Copied unchanged from Mentis (thevidocq/mentis, backend/app/services/answer_check/values.py, commit 50f51d2):
the level-1 value check of Mentis's answer check, used by Nexum's verdict check. Keep it identical to Mentis's (the one
change: ABBREVIATION is imported from check_units): change it there and copy it again.

Level 1: critical values of the answer must be in the passages the model was given.

Contacts and times are what hurts when wrong: phone numbers, e-mail addresses, IP addresses (with
their port), clock times (24 h, AM/PM, "9.30"), durations, percentages, dates, ticket and
vulnerability codes (INC-123456, INC0012345, CVE-2024-1234, T1059.001) and file hashes. Also MAC
addresses, URLs and domains, Windows paths and registry keys, event IDs, ports, extensions and plain
numbers (a count, a threshold). They are compared in a normalised form, so "+39 085 111 2233" matches
"085 1112233", "9:00 PM" matches "21:00", "90 min" matches "1 hour 30 minutes", "30 minuti" matches
"30 min" and a defanged "10[.]0[.]0[.]1" matches "10.0.0.1". Both texts are normalised first (compatibility forms,
Unicode dashes and spaces, soft hyphens), as the model read them. No model is involved: always on,
no cost. It is a safety net, not a proof: level 2 judges the statements.
"""

import re
import unicodedata
from dataclasses import dataclass

_UNITS = [
    (r"sec(?:ond[io]?s?|s)?|s", 1),
    (r"min(?:ut[eoi]s?|s)?|m(?=\b)", 60),
    (r"h(?:ours?|rs?)?|or[ae]", 3600),
    (r"days?|giorn[oi]|gg", 86400),
    (r"weeks?|settiman[ae]", 604800),
    (r"months?|mes[ei]", 2592000),
    (r"years?|ann[oi]", 31536000),
]
_UNIT_RE = "|".join(f"(?:{u})" for u, _ in _UNITS)
_WORDS = {w: n for n, ws in {
    1: "one uno una un", 2: "two due", 3: "three tre", 4: "four quattro", 5: "five cinque", 6: "six sei",
    7: "seven sette", 8: "eight otto", 9: "nine nove", 10: "ten dieci", 11: "eleven undici", 12: "twelve dodici",
    15: "fifteen quindici", 20: "twenty venti", 24: "twenty-four ventiquattro", 30: "thirty trenta",
    45: "forty-five quarantacinque", 48: "forty-eight quarantotto", 60: "sixty sessanta", 72: "seventy-two settantadue",
}.items() for w in ws.split()}
_WORD_RE = "|".join(sorted(map(re.escape, _WORDS), key=len, reverse=True))
_TLD = ("com|net|org|io|info|biz|gov|edu|mil|int|co|uk|de|it|fr|es|nl|eu|ru|cn|ch|at|be|se|no|dk|fi|pl|pt|cz|"
        "us|ca|au|jp|in|br|xyz|top|online|site|app|dev|cloud|tech|local|corp|lan|internal|onion|arpa")
# Domains in values: any top-level domain (IOCs use .shop, .live, .icu...), but not a file name.
_FILE_EXT = ("pdf|docx?|xlsx?|pptx?|txt|md|csv|tsv|json|ya?ml|xml|html?|exe|dll|ps1|psm1|bat|cmd|sh|py|js|ts|log|"
             "zip|rar|7z|gz|tgz|tar|iso|img|msi|jar|bin|cfg|conf|ini|sys|tmp|dat|bak|eml|msg|png|jpe?g|gif|svg|"
             "evtx|pcap|vbs|lnk|hta|scr|rtf|odt|ods|key|pem|crt|cer|pfx|db|sqlite|vmdk|ova")
_CODE_PREFIXES = r"INC|RITM|REQ|CHG|PRB|TASK|SCTASK|SIR|KB|CS|SR|TKT|WO"
_MONTHS = {m: i for i, names in enumerate([
    "january jan gennaio gen", "february feb febbraio", "march mar marzo", "april apr aprile",
    "may maggio mag", "june jun giugno giu", "july jul luglio lug", "august aug agosto ago",
    "september sep sept settembre set", "october oct ottobre ott", "november nov novembre",
    "december dec dicembre dic"], start=1) for m in names.split()}
_MONTH_RE = "|".join(sorted(_MONTHS, key=len, reverse=True))
# Durations written as words: "un'ora", "mezz'ora", "half an hour", "a quarter of an hour".
_WORD_DURATIONS = [
    (r"un\s+quarto\s+d['’]\s?ora|a\s+quarter\s+of\s+an\s+hour|quarter\s+of\s+an\s+hour", 900),
    (r"un['’]\s?ora\s+e\s+mezz[ao]|an\s+hour\s+and\s+a\s+half|one\s+and\s+a\s+half\s+hours?", 5400),
    (r"mezz['’]\s?ora|mezz[ao]\s+ora|half\s+an\s+hour|half\s+hour", 1800),
    (r"un['’]\s?ora|una\s+ora|an\s+hour|one\s+hour", 3600),
    (r"mezza\s+giornata|half\s+a\s+day", 43200),
    (r"un\s+giorno|a\s+day|one\s+day", 86400),
]
_WORD_DURATION_RE = re.compile(r"(?<![\w'’])(?:" + "|".join(f"({p})" for p, _ in _WORD_DURATIONS) + r")(?![\w'’])", re.I)
# A path: segments may contain spaces when another "\" follows ("Windows NT\CurrentVersion"); the
# last one stops at the first space.
_SEG = r"""(?:(?>[^\\\s"'<>|*?]+(?: [^\\\s"'<>|*?:]+){0,3})\\)*[^\\\s"'<>|*?]+"""

PATTERNS = [
    ("url", re.compile(r"\b(?:https?|ftp)://[^\s<>()\[\]\"'`|]+")),
    ("email", re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),  # starts at a word edge: linear
    ("path", re.compile(r"\b(?:HKLM|HKCU|HKCR|HKU|HKCC|HKEY_[A-Z_]+):?\\" + _SEG + r"|\b[A-Za-z]:\\" + _SEG
                        + r"|\\\\[\w.$-]+\\" + _SEG)),
    ("mac", re.compile(r"\b[0-9A-Fa-f]{2}([:-])[0-9A-Fa-f]{2}(?:\1[0-9A-Fa-f]{2}){4}\b")),
    # Any long hex run is a hash or a key: a 63-character "SHA-256" is a wrong one, not a word.
    ("hash", re.compile(r"\b[a-fA-F0-9]{30,130}\b")),
    ("ip", re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}(?:/\d{1,2}|:\d{1,5})?\b")),
    ("ip", re.compile(r"(?<![\w:])(?:[0-9a-fA-F]{1,4}:){1,7}:?(?:[0-9a-fA-F]{1,4})?(?:/\d{1,3})?(?![\w:])")),
    ("code", re.compile(rf"\b(?:[A-Z]{{2,10}}(?:-\d{{2,}}){{1,3}}|(?i:cve|cwe|ghsa)-[\w-]{{4,}}|(?i:{_CODE_PREFIXES})\d{{5,}}"
                        r"|T\d{4}(?:\.\d{3})?)\b")),
    ("domain", re.compile(rf"(?<![@\w.-])(?:[A-Za-z0-9](?:[A-Za-z0-9-]{{0,61}}[A-Za-z0-9])?\.)+(?!(?i:{_FILE_EXT})\b)[a-z]{{2,24}}\b(?![.-]?\w)")),
    ("time", re.compile(r"(?<![\d.:])([01]?\d|2[0-3])[:.]([0-5]\d)(?::[0-5]\d)?(?:\s*([AaPp])\.?\s?[Mm]\.?(?![a-z]))?(?![.:]?\d)")),
    ("trange", re.compile(r"(?<![\d.:])(1[0-2]|0?[1-9])\s*[-–]\s*(1[0-2]|0?[1-9])\s*([AaPp])\.?\s?[Mm]\.?(?![a-z])")),
    ("time", re.compile(r"(?<![\d.:])(1[0-2]|0?[1-9])()\s*([AaPp])\.?\s?[Mm]\.?(?![a-z])")),
    ("date", re.compile(rf"(?i)\b(?:\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?(?:{_MONTH_RE})\.?,?\s+\d{{4}}"
                        rf"|(?:{_MONTH_RE})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{4}})\b")),
    ("date", re.compile(r"\b(?:\d{1,2}[./-]\d{1,2}[./-](?:\d{4}|\d{2})|\d{4}-\d{2}-\d{2})\b")),
    ("wduration", _WORD_DURATION_RE),
    # Business days are not days: "2 business days" never matches "2 days" or "48 hours".
    ("bdays", re.compile(rf"(?<![\d.,])(\d+(?:[.,]\d+)?|\b(?:{_WORD_RE}))\s*(?:business|working)\s*days?\b"
                         rf"|(?<![\d.,])(\d+(?:[.,]\d+)?|\b(?:{_WORD_RE}))\s*giorn[oi]\s*lavorativ[oi]\b", re.I)),
    ("range", re.compile(rf"(?:\b(?:between|tra|fra)\s+)?(?<![\d.,])(\d+(?:[.,]\d+)?)\s*(?:-|to|and|a|e|fino a)\s*(\d+(?:[.,]\d+)?)\s*({_UNIT_RE})\b", re.I)),
    ("hm", re.compile(r"(?<![\d.,])(\d{1,3})\s*h\s*(\d{1,2})(?:\s*(?:m|min|minutes?|minuti))?\b", re.I)),
    ("duration", re.compile(rf"(?<![\d.,])(\d+(?:[.,]\d+)?|\b(?:{_WORD_RE}))(?:\s*|-)({_UNIT_RE})\b", re.I)),
    ("percent", re.compile(r"(?<![\d.,])(\d+(?:[.,]\d+)?)(?:\s?%|\s+(?:percent|per\s?cent[oi]?)\b)", re.I)),
    # Priority and severity codes: "P1", "SEV-2", "Sev 3". A wrong one changes the whole procedure.
    ("priority", re.compile(r"\b(?:P|SEV|Sev|sev)[- ]?([0-5])\b")),
    ("event", re.compile(r"\b(?:event\s*id|eventid|event\s*code|id\s+evento|evento)\s*[:#]?\s*(\d{1,6})\b", re.I)),
    ("port", re.compile(r"\b(?:port[ae]?|tcp|udp)\s*[:/#]?\s*(\d{1,5})\b", re.I)),
    ("extension", re.compile(r"\b(?:ext\.?|extension|interno|int\.)\s*[:#]?\s*(\d{2,6})\b", re.I)),
    ("phone", re.compile(r"(?<![\w.])(?:\+|00)?\d(?:[\d ()\-]|\.(?!\s)){5,}\d(?![\w])")),  # ". " ends it: "6946992939. 25 euro" (0.9.16)
    # Any other number (a count, a threshold, a step): it must be in the passages too.
    ("number", re.compile(r"(?<![\w.,:\\-])\d{1,3}(?:,\d{3})+(?![\w:\\]|[.,]\d)|(?<![\w.,:\\-])\d+(?:[.,]\d+)?(?![\w:\\]|[.,]\d)")),
]

# Calling codes that can stand before a national number ("+39 085…" = "085…"); anything else in
# front of a number makes it another number.
_COUNTRY = set("1 7 20 27 30 31 32 33 34 36 39 40 41 43 44 45 46 47 48 49 51 52 53 54 55 56 57 58 60 61 62 63 64 "
               "65 66 81 82 84 86 90 91 92 93 94 95 98 212 213 216 351 352 353 354 355 356 357 358 359 370 371 372 "
               "373 374 375 376 377 378 380 381 382 385 386 387 389 420 421 423 852 961 962 965 966 971 972 973 974".split())

# Numbers that look like phones but are not: ranges ("2023-2024", "1000 - 2000") and amounts with
# thousands separators ("1.000.000", "1,250,000", "10 000 000").
_RANGE = re.compile(r"\d+\s*[-–]\s*\d+")
_AMOUNT = re.compile(r"\d{1,3}(?:([.,  ])\d{3})(?:\1\d{3})*")
_SPACES = re.compile(r"[   -   　]")
_DASHES = re.compile(r"[‐-―−﹘﹣－]")
_INVISIBLE = re.compile(r"[\u00ad\u180e\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff]")
_FRACTIONS = {"½": ".5", "¼": ".25", "¾": ".75"}
_FRACTION = re.compile(r"(\d+)?\s?([½¼¾])")
_DEFANG = [(re.compile(r"\[\.\]|\(\.\)|\{\.\}|\[dot\]", re.I), "."), (re.compile(r"\[:\]"), ":"),
           (re.compile(r"\bhxxp", re.I), "http"), (re.compile(r"\[@\]|\[at\]", re.I), "@")]


_GLUED_LABEL = re.compile(r"(?i)\b(tel\.?|telefono:?|phone:?|fax\.?|cell\.?|cellulare:?|mob\.?|mobile:?)(?=\+?\d)")
_GLUED_UNIT = re.compile(r"(?i)(?<=\d)(km|cm|mm|kg|mq|kb|mb|gb|tb)\b")


def normalize(text: str) -> str:
    """The text as the model read it (NFKC), with Unicode spaces and dashes made plain and soft
    hyphens or zero-width characters removed, so "085 111 2233" with no-break spaces is a phone."""
    # Vulgar fractions first: NFKC would turn "1½" into "11⁄2".
    text = _FRACTION.sub(lambda m: (m.group(1) or "0") + _FRACTIONS[m.group(2)], text or "")
    text = unicodedata.normalize("NFKC", text)
    text = _INVISIBLE.sub("", _DASHES.sub("-", _SPACES.sub(" ", text)))
    for rx, plain in _DEFANG:  # defanged indicators ("10[.]0[.]0[.]1", "hxxps://") are the same value
        text = rx.sub(plain, text)
    # A value glued to its label or unit in a document ("Tel.2241022741", "Tel0030-22410 22469",
    # "3km") is the same value as "Tel. 2241022741" or "3 km" (0.9.17).
    text = _GLUED_LABEL.sub(r"\1 ", text)
    return _GLUED_UNIT.sub(r" \1", text)


def _not_phone(raw: str) -> bool:
    if raw.startswith(("+", "00")):
        return False
    if _RANGE.fullmatch(raw):
        a, b = re.split(r"\s*[-–]\s*", raw)
        return len(a) == len(b) and len(a) <= 6  # 2023-2024; a real number is "02-1234567"
    m = _AMOUNT.fullmatch(raw)
    # "1.000.000" and "1,250,000" are amounts; groups split by spaces are a phone ("800 123 456"):
    # both texts are read the same way, so the same number still matches.
    return bool(m) and m.group(1) not in (" ", "\u00a0", "\u202f")


@dataclass
class Value:
    kind: str
    key: str
    text: str      # as written
    start: int


def _seconds(number: str, unit: str) -> float | None:
    n = _WORDS[number.lower()] if number.lower() in _WORDS else float(number.replace(",", "."))
    for pattern, factor in _UNITS:
        if re.fullmatch(pattern, unit, re.I):
            return n * factor
    return None


def _time_key(m: re.Match) -> str:
    h, mm, half = int(m.group(1)), m.group(2) or "00", (m.group(3) or "").lower()
    if half and h <= 12:
        h = h % 12 + (12 if half == "p" else 0)
    seconds = re.match(r"[:.]\d\d(:\d\d)", m.group(0)[len(m.group(1)):])
    return f"{h}:{mm}" + (seconds.group(1) if seconds and seconds.group(1) != ":00" else "")


def _date_key(raw: str) -> str:
    """Day/month/year: "2026-10-14", "14/10/2026", "14 October 2026", "October 14, 2026" and the US
    "10/14/2026" (a month cannot be 14) are the same date; "05/06/2026" is read day first."""
    words = re.findall(r"[A-Za-z]+", raw)
    month = next((_MONTHS[w.lower()] for w in words if w.lower() in _MONTHS), None)
    if month is not None:
        nums = [int(n) for n in re.findall(r"\d+", raw)]
        day, year = (nums[0], nums[1]) if nums[0] < 100 else (nums[1], nums[0])
        return f"{day}/{month}/{year}"
    parts = re.split(r"[./-]", raw)
    if len(parts[0]) == 4:  # ISO 2024-03-01 -> 1/3/2024
        parts = [parts[2], parts[1], parts[0]]
    d, m, y = (int(p) for p in parts)
    if m > 12 >= d:  # month first (US): 10/14/2026
        d, m = m, d
    if y < 100:
        y += 2000
    return f"{d}/{m}/{y}"


def _ip_key(raw: str) -> str:
    """One form per address: "2001:0db8:0000::17" = "2001:db8::17"; the port or prefix length kept."""
    import ipaddress

    text, tail = raw.lower(), ""
    m = re.fullmatch(r"(.+?)(/\d{1,3})", text)
    if m:
        text, tail = m.group(1), m.group(2)
    elif text.count(".") == 3 and text.count(":") == 1:
        text, tail = text.split(":")[0], ":" + str(int(text.split(":")[1]))
    try:
        return ipaddress.ip_address(text).compressed + tail
    except ValueError:
        return raw.lower()


def _phones(text: str, a: int, b: int) -> list[tuple[int, int]]:
    """A phone match cleaned up: an unclosed "(" ends it ("0851112233 (24/7)"), and two numbers
    joined by " - " or " / " are two numbers."""
    raw = text[a:b]
    k = raw.rfind("(")
    if k > 0 and ")" not in raw[k:]:
        raw = raw[:k].rstrip(" -.")
    out, pos = [], 0
    for piece in re.split(r"(\s[-–/]\s)", raw):
        if piece and not re.fullmatch(r"\s[-–/]\s", piece):
            out.append((a + pos, a + pos + len(piece)))
        pos += len(piece)
    return out


def _num(raw: str) -> str:
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+", raw):  # "1,000" = 1000
        raw = raw.replace(",", "")
    return f"{float(raw.replace(',', '.')):g}"


# Numbers that name the answer's own structure ("Step 1", "Option 2", "the 2 steps below").
_LABEL_BEFORE = re.compile(r"(?i)\b(?:step|option|phase|stage|tier|level|round|passo|fase|opzione|livello|punto)\s*#?\s*$")
_LABEL_AFTER = re.compile(r"(?i)^\s*(?:steps?|options?|phases?|stages?|passi|fasi|opzioni|punti)\b")
_ALWAYS = re.compile(r"(?<!\d)24\s*[/x]\s*7(?!\d)", re.I)
# Every number of a passage, wherever it is written (a date, a time, an address, a range, a phone):
# a plain number of the answer matches any of them. Not digits inside a word or a hash.
_TOKEN = re.compile(r"(?<![\w.,])\d{1,3}(?:,\d{3})+(?!\w)|(?<![^\W\d_])\d+(?:[.,]\d+)?(?![^\W\d_])")


def _tokens(text: str) -> set[str]:
    out = set()
    for m in _TOKEN.finditer(normalize(text)):
        try:
            out.add(_num(m.group()))
        except ValueError:
            continue
    return out


_JOIN = re.compile(r"\s*(?:,|and|e|ed)?\s*$", re.I)


def _compound(text: str, out: list[Value]) -> list[Value]:
    """"1 hour 30 minutes" / "1 ora e 30 minuti" is one duration (90 minutes), so it matches "90 min"."""
    durs = sorted((v for v in out if v.kind == "duration" and not v.key.startswith(("R", "B"))), key=lambda v: v.start)
    merged, skip = [], set()
    for a, b in zip(durs, durs[1:]):
        if id(a) in skip:
            continue
        gap = text[a.start + len(a.text):b.start]
        if len(gap) <= 6 and _JOIN.fullmatch(gap) and float(a.key) > float(b.key):
            merged.append(Value("duration", f"{float(a.key) + float(b.key):g}", text[a.start:b.start + len(b.text)], a.start))
            skip.update((id(a), id(b)))
    return [v for v in out if id(v) not in skip] + merged


def extract(text: str, passage: bool = False) -> list[Value]:
    """Values of `text`. For a passage (`passage=True`) a range also gives its two bounds, so an
    answer may state either end ("up to 4 hours" from "2-4 hours")."""
    # Citation markers ("[2]") are not values; blanked, so positions stay those of the text.
    text = re.sub(r"\[\d{1,3}\](?!\()", lambda c: " " * len(c.group()), normalize(text))
    out: list[Value] = []
    bounds: list[Value] = []
    taken: list[tuple[int, int]] = []

    def free(a: int, b: int) -> bool:
        return all(b <= x or a >= y for x, y in taken)

    for kind, rx in PATTERNS:
        for m in rx.finditer(text):
            a, b = m.span()
            # The kind of the value found: some patterns give another one ("bdays", "wduration" and
            # "hm" are durations). Never assigned to `kind`, the pattern's own, or the next match of
            # the same pattern would be read as the wrong kind (0.11.3: "un'ora … mezz'ora" broke level 1).
            found = kind
            if kind == "phone":
                # A number written right before a time or a date ("0851112233 08:00-20:00") keeps
                # the part before them.
                stops = [x for x, y in taken if a < x < b]
                if stops:
                    b = min(stops)
                    while b > a and not text[b - 1].isdigit():
                        b -= 1
                for pa, pb in _phones(text, a, b):
                    raw = text[pa:pb].strip()
                    digits = re.sub(r"\D", "", raw)
                    if not free(pa, pb) or len(digits) < 7 or len(digits) > 15 or _not_phone(raw):
                        continue
                    key = digits[2:] if raw.startswith("00") else digits
                    out.append(Value(kind, key, raw, pa))
                    taken.append((pa, pb))
                continue
            if not free(a, b):
                continue
            raw = m.group(0)
            if kind in ("email", "hash", "domain"):
                key = raw.lower()
            elif kind == "url":
                raw = raw.rstrip(".,;:!?")
                b = a + len(raw)
                key = raw.lower().rstrip("/")
            elif kind == "path":
                raw = raw.rstrip(".,;:!?")
                b = a + len(raw)
                key = raw.lower()
            elif kind == "mac":
                key = raw.lower().replace("-", ":")
            elif kind == "priority":
                key = ("p" if raw.strip()[0] in "Pp" and not raw.lower().startswith("sev") else "sev") + m.group(1)
            elif kind in ("event", "port", "extension"):
                key = str(int(m.group(1)))
            elif kind == "number":
                if _LABEL_BEFORE.search(text[max(0, a - 12):a]) or _LABEL_AFTER.match(text[b:b + 12]):
                    continue
                if _ALWAYS.search(text[max(0, a - 3):b + 3]):  # "24/7", "24x7": an availability, not numbers
                    continue
                key = _num(raw)
            elif kind == "range":
                unit = m.group(3)
                lo, hi = _seconds(m.group(1), unit), _seconds(m.group(2), unit)
                if lo is None or hi is None:
                    continue
                out.append(Value("duration", f"R{lo:g}-{hi:g}", raw.strip(), a))
                if passage:
                    bounds += [Value("duration", f"{lo:g}", raw, a), Value("duration", f"{hi:g}", raw, a)]
                taken.append((a, b))
                continue
            elif kind == "bdays":
                n = m.group(1) or m.group(2)
                n = _WORDS[n.lower()] if n.lower() in _WORDS else float(n.replace(",", "."))
                found, key = "duration", f"B{n:g}"
            elif kind == "trange":  # "9-11 PM": two times, both with the half of the day
                half = m.group(3).lower()
                for h in (int(m.group(1)), int(m.group(2))):
                    out.append(Value("time", f"{h % 12 + (12 if half == 'p' else 0)}:00", raw.strip(), a))
                taken.append((a, b))
                continue
            elif kind == "hm":
                found, key = "duration", f"{int(m.group(1)) * 3600 + int(m.group(2)) * 60:g}"
            elif kind == "ip":
                if ":" in raw and "." not in raw and (raw.count(":") < 2 or not re.search(r"[a-fA-F]|::|\d{4}:", raw)):
                    continue  # "12:30:45" is a time, not IPv6
                key = _ip_key(raw)
            elif kind == "time":
                key = _time_key(m)
            elif kind == "duration":
                secs = _seconds(m.group(1), m.group(2))
                if secs is None:
                    continue
                key = f"{secs:g}"
            elif kind == "percent":
                key = f"{float(m.group(1).replace(',', '.')):g}"
            elif kind == "date":
                try:
                    key = _date_key(raw)
                except (ValueError, IndexError):
                    continue
            elif kind == "wduration":
                secs = next(f for (_, f), g in zip(_WORD_DURATIONS, m.groups()) if g)
                found, key = "duration", f"{secs:g}"
            else:
                key = raw.upper()
            out.append(Value(found, key, raw.strip(), a))
            taken.append((a, b))
    out = _compound(text, out) + bounds
    if passage:  # a number written as a word in the passage ("five attempts") matches "5"
        out += [Value("number", f"{_WORDS[w.lower()]:g}", w, m.start())
                for m in re.finditer(rf"\b({_WORD_RE})\b", text, re.I) for w in [m.group(1)]]
    return out


def _distance(a: str, b: str) -> int:
    """Levenshtein distance (short strings)."""
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def _same(a: Value, b: Value) -> bool:
    """Whether `a` (from the answer) states the value `b` (from a passage)."""
    if a.kind == "number":
        # A plain number in the answer matches the same number written as a number, an event ID, a
        # port or an extension in the passage ("4625" for "Event ID 4625"); never digits taken from
        # inside a phone, an address or a hash.
        return b.kind in ("number", "event", "port", "extension") and b.key == a.key
    if {a.kind, b.kind} == {"duration", "time"}:
        # "21h" is a clock time too: it matches 21:00.
        d, t = (a, b) if a.kind == "duration" else (b, a)
        m = re.fullmatch(r"(\d{1,2})\s*h", d.text.strip(), re.I)
        return bool(m) and int(m.group(1)) < 24 and t.key == f"{int(m.group(1))}:00"
    if a.kind != b.kind:
        return False
    if a.kind == "phone":
        if a.key == b.key:
            return True
        # The same national number with and without its international prefix: "+39 085…" = "085…".
        # Never a number missing digits ("331234567" is not "+39 333 1234567").
        (short, s), (long_, l) = sorted(((a.key, a), (b.key, b)), key=lambda x: len(x[0]))
        prefix = long_[: len(long_) - len(short)]
        international = l.text.startswith(("+", "00"))
        # Only the passage may carry the prefix: an answer adding one ("+44 085…" for "085…") invents it.
        return l is b and international and long_.endswith(short) and prefix in _COUNTRY and len(short) >= 8
    if a.kind == "ip" and a.key != b.key:
        # "10.0.0.5" written without the port the source gives ("10.0.0.5:8080") is the same host;
        # a different port is a different value.
        host = lambda k: k.rsplit(":", 1)[0] if k.count(".") == 3 and ":" in k else k  # noqa: E731
        return a.key == host(a.key) and host(b.key) == a.key and "." in a.key  # a: the answer's value
    return a.key == b.key


def _host(v: Value) -> str | None:
    if v.kind == "url":
        m = re.match(r"[a-z]+://([^/:?#]+)", v.key)
        return m.group(1).lower() if m else None
    if v.kind == "email":
        return v.key.rsplit("@", 1)[-1]
    return None


_STOP = set("""the a an and or of to in on for with by at from is are be as this that it its into than then when
who what which how where your you not no do does any all can will must should may per via via also only each
il lo la gli le un una di da del della dei delle degli al alla ai alle e o per con su tra fra che chi cosa come
quando dove non nel nella nei nelle sul sulla sono deve devono essere viene vengono entro within call chiama""".split())
_WORD = re.compile(r"[^\W\d_]{3,}")


def _stems(text: str) -> set[str]:
    return {w[:6] for w in (x.lower() for x in _WORD.findall(text)) if w not in _STOP}


def _sentences(line: str) -> list[str]:
    from app.investigation.check_units import ABBREVIATION

    out: list[str] = []
    for part in re.split(r"(?<=[.!?])\s+", line):
        if out and ABBREVIATION.search(out[-1]):
            out[-1] = f"{out[-1]} {part}"
        else:
            out.append(part)
    return out


def segments(text: str) -> list[str]:
    """A passage cut into the pieces a value belongs to: table rows, then sentences, then clauses
    ("acknowledge within 15 minutes, escalate within 30 minutes" is two)."""
    out = []
    for line in normalize(text).split("\n"):
        if not line.strip():
            continue
        if line.count("|") >= 2:
            out.append(line)
            continue
        for sentence in _sentences(line):
            parts: list[str] = []
            for c in re.split(r";\s+|,\s+|\s+(?:and|but|while|e|ma|mentre|oppure|or)\s+", sentence):
                # A piece with hardly any words of its own ("phone +39 085…") belongs to the one before.
                if parts and len(_stems(c)) < 2:
                    parts[-1] = f"{parts[-1]}, {c}"
                elif c.strip():
                    parts.append(c)
            out += parts
    return out


def _binding(v: Value, statement_stems: set[str], pieces: list[tuple[str, set[str], list[Value]]]) -> Value | None:
    """A value the passage gives for ANOTHER fact than the statement's: the value expected there, or
    None when the value sits where the statement's own words are (or nothing can be told).

    The passage piece most like the statement (shared words, without values) must be the one that
    holds the value; a value found only in a piece about something else ("P2" from the P2 line when
    the statement repeats the P1 line, Marco's phone given to Laura) is an issue."""
    if len(statement_stems) < 2:
        return None  # too few words of its own to tell where it belongs
    def sim(stems):
        return len(statement_stems & stems) / len(statement_stems)
    scored = [(sim(st), text, vals) for text, st, vals in pieces]
    best = max((s for s, _, _ in scored), default=0)
    if best < 0.4:
        return None
    holding = [(s, st) for (s, _, vals), (_, st, _) in zip(scored, pieces) if any(_same(v, k) or _same_number(v, k) for k in vals)]
    if not holding or max(s for s, _ in holding) >= 0.6 * best:
        return None
    top_stems = next(st for (s, _, _), (_, st, _) in zip(scored, pieces) if s == best)
    near = max(holding, key=lambda h: h[0])[1]
    if (near - top_stems) & statement_stems:
        # The statement also names what the value's own piece is about ("escalated within 4 hours"
        # after "acknowledged within 1 hour" in the same sentence): the value is in its place.
        return None
    # Only when the piece the statement is about gives ANOTHER value of the same kind (15 minutes
    # there, 30 minutes taken from the next clause): then the answer took a value from elsewhere.
    for s, _, vals in scored:
        if s == best:
            for k in vals:
                if k.kind == v.kind and not k.key.startswith("R") and not _same(v, k):
                    return k
    return None


# What a value is about, read next to it: the words just before it and the noun just after it, in
# its own sentence ("locked after [5] failed attempts", "unlocked automatically after [30 minutes]").
_SENTENCE_END = re.compile(r"[.!?;](?:\s|$)|\n|\|")
_ADJ_KINDS = {"number", "duration", "percent", "time", "date", "port", "extension", "event", "phone", "email", "ip"}


def _context(text: str, start: int, end: int) -> tuple[list[str], list[str], str]:
    """(stems before, stems after, the sentence) of the value at text[start:end]."""
    left_edge = max((m.end() for m in _SENTENCE_END.finditer(text, 0, start)), default=0)
    m = _SENTENCE_END.search(text, end)
    right_edge = m.start() if m else len(text)
    before = [w[:6] for w in (x.lower() for x in _WORD.findall(text[left_edge:start])) if w not in _STOP]
    after = [w[:6] for w in (x.lower() for x in _WORD.findall(re.split(r"[,(]", text[end:right_edge], maxsplit=1)[0]))
             if w not in _STOP]
    return before[-3:], after[:2], text[left_edge:right_edge]


def _cell(text: str, at: int) -> tuple[list[str], str] | None:
    """For a value in a Markdown table cell: (the stems of its column header, the whole row), so the
    cell is read with what its column is about ("Prima notifica al cliente") and its row's codes
    ("P1"), not as a bare "entro 30 minuti" (since 0.9.18). None outside a table."""
    start = text.rfind("\n", 0, at) + 1
    end = text.find("\n", at)
    row = text[start:end if end >= 0 else len(text)]
    if row.count("|") < 2:
        return None
    col = row[:at - start].count("|") - (1 if row.lstrip().startswith("|") else 0)
    lines = text[:start].split("\n")
    block = []
    for ln in reversed(lines[:-1] if lines and lines[-1] == "" else lines):
        if ln.count("|") < 2:
            break
        block.append(ln)
    if len(block) < 2:
        return [], row  # no header row above (the row is the header, or a table without one)
    header = block[-1]
    cells = [c for c in header.strip().strip("|").split("|")]
    title = cells[col] if 0 <= col < len(cells) else ""
    return [w[:6] for w in (x.lower() for x in _WORD.findall(title)) if w not in _STOP], row


def _occurrences(text: str, v: Value) -> list[tuple[int, int, Value]]:
    """Where a passage states v (as a value, or as a number inside one: "10" in "10 minutes")."""
    norm = re.sub(r"\[\d{1,3}\](?!\()", lambda c: " " * len(c.group()), normalize(text))
    out = [(k.start, k.start + len(k.text), k) for k in extract(text, passage=True) if _same(v, k)]
    if v.kind in ("number", "event", "port", "extension"):
        for m in _TOKEN.finditer(norm):
            try:
                if _num(m.group()) == v.key:
                    out.append((m.start(), m.end(), v))
            except ValueError:
                continue
    return out


def _codes(sentence: str) -> set[str]:
    """Priority and ticket codes of a sentence: what tells "P1 within 15 minutes" from "P2 within 2 hours"."""
    return {f"{k.kind}:{k.key}" for k in extract(sentence) if k.kind in ("priority", "code")}


def _adjacent(answer: str, v: Value, passages: list[str]) -> Value | None:
    """A value the passages give, but next to other words: the answer's words around it are those of
    another value of the same kind ("locked after 10 failed attempts" where the source says "locked
    after 5 failed attempts within 10 minutes"; "P2 ... 15 minuti" where 15 minuti is the P1 time).
    Returns that other value, or None. It must fit the answer's words clearly better (by two words)."""
    if v.kind not in _ADJ_KINDS:
        return None
    norm = re.sub(r"\[\d{1,3}\](?!\()", lambda c: " " * len(c.group()), normalize(answer))
    before, after, sentence = _context(norm, v.start, v.start + len(v.text))
    if len(before) + len(after) < 2:
        return None
    codes = _codes(sentence)

    def fit(text: str, a: int, b: int) -> int:
        pb, pa, psent = _context(text, a, b)
        cell = _cell(text, a)
        if cell is not None:
            pb, psent = pb + cell[0], cell[1]  # a table cell: its column's title and its row's codes
        score = len(set(before) & set(pb)) + len(set(after) & set(pa))
        return score + 2 * len(codes & _codes(psent))

    same, rival, rival_v = -1, -1, None
    for p in passages:
        norm_p = re.sub(r"\[\d{1,3}\](?!\()", lambda c: " " * len(c.group()), normalize(p))
        for a, b, _ in _occurrences(p, v):
            same = max(same, fit(norm_p, a, b))
        for k in extract(p, passage=True):
            if k.kind == v.kind and not k.key.startswith(("R", "B")) and not _same(v, k) and k.text in norm_p[k.start:k.start + len(k.text)]:
                f = fit(norm_p, k.start, k.start + len(k.text))
                if f > rival:
                    rival, rival_v = f, k
    if rival_v is not None and rival >= 2 and rival >= same + 2:
        return rival_v
    return None


def _same_number(v: Value, k: Value) -> bool:
    return v.kind in ("number", "event", "port", "extension") and k.kind == "_token" and k.key == v.key


def _piece_values(text: str) -> list[Value]:
    return extract(text, passage=True) + [Value("_token", t, t, 0) for t in _tokens(text)]


def _ip_port(v: Value, pieces) -> bool:
    """"185.220.101.47:443" for a passage saying "185.220.101.47 on port 443"."""
    if v.kind != "ip" or v.key.count(":") != 1 or v.key.count(".") != 3:
        return False
    host, port = v.key.split(":")
    return any(any(k.kind == "ip" and k.key == host for k in vals) and str(int(port)) in _tokens(text)
               for text, _, vals in pieces)


# People and places named in the answer: two or more capitalised words ("Paolo Gatti", "Anna De Luca").
_NAME = re.compile(r"(?<![\w.-])[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'’]+(?:\s+(?:(?:de|di|da|del|della|van|von|der|le|la)\s+)?[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'’]+)+(?![\w-])")


def _names(answer: str, passages: list[str]) -> list[dict]:
    """A name no cited passage gives: another customer's contact, an invented person. Only when a
    word of it is in none of them (a name the passages write in another order still passes)."""
    text = " ".join(" ".join(normalize(p).split()).lower() for p in passages)
    words = set(re.findall(r"[^\W\d_]+", text))
    out = []
    norm = normalize(answer)
    for m in _NAME.finditer(norm):
        found = m.group()
        from app.investigation.check_units import ABBREVIATION

        head = norm[:m.start()]
        if re.fullmatch(r"[\s>*_#(\[\-\d.)]*", head) or (re.search(r"[.!?:]\s*[*_(\[]*$", head)
                                                         and not ABBREVIATION.search(head.rstrip())):
            # At a sentence start the first word is capitalised anyway ("Call Laura Bianchi").
            found = found.split(None, 1)[1] if " " in found else ""
            if " " not in found.strip():
                continue
        name = " ".join(found.split())
        if name.lower() in text:
            continue
        if any(w.lower() not in words for w in re.findall(r"[^\W\d_]+", name) if len(w) > 2):
            out.append({"level": [1], "kind": "value", "text": found.strip(), "value_kind": "name"})
    return out


def check(answer: str, cited: dict[int, str], all_passages: list[str]) -> list[dict]:
    """Issues for values of `answer` that the passages do not give for what the statement says.

    A value must be in the passages, and in the piece of them (row, sentence, clause) that the
    statement is about. `cited`: passage number -> text, for the expected value ("the source says
    ...") only when the sources leave one candidate of the same kind.
    """
    known = [v for p in all_passages for v in extract(p, passage=True)]
    numbers = set().union(*(_tokens(p) for p in all_passages)) if all_passages else set()
    hosts = {k.key for k in known if k.kind == "domain"} | {
        h for k in known for h in [_host(k)] if h}
    pieces = [(s, _stems(s), _piece_values(s)) for p in all_passages for s in segments(p)]
    answer_values = extract(answer)
    own = _stems(answer)
    for v in answer_values:
        own -= _stems(v.text)
    issues = []
    for v in answer_values:
        found = (any(_same(v, k) for k in known)
                 or (v.kind in ("number", "event", "port", "extension") and v.key in numbers)
                 or (v.kind == "domain" and v.key in hosts)
                 or _ip_port(v, pieces))
        if found:
            other = _binding(v, own, pieces) or _adjacent(answer, v, all_passages)
            if other is None:
                continue
            issues.append({"level": [1], "kind": "value", "text": v.text, "value_kind": v.kind,
                           "expected": other.text, "elsewhere": True})
            continue
        source_values = [k for t in cited.values() for k in extract(t) if k.kind == v.kind and not k.key.startswith("R")]
        unused = [k for k in source_values if not any(_same(k, a) for a in answer_values)]
        keys = {k.key for k in unused}
        issue = {"level": [1], "kind": "value", "text": v.text, "value_kind": v.kind}
        if len(keys) == 1:
            issue["expected"] = unused[0].text
        elif v.kind in ("phone", "email", "ip", "code", "hash") and unused:
            # A typo-like difference (5656 vs 5566): the closest value, when clearly the closest.
            ranked = sorted({k.key: k for k in unused}.values(), key=lambda k: _distance(v.key, k.key))
            d = [_distance(v.key, k.key) for k in ranked]
            if d[0] <= 2 and (len(d) == 1 or d[1] > d[0]):
                issue["expected"] = ranked[0].text
        issues.append(issue)
    return issues + _names(answer, all_passages)
