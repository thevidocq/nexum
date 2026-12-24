"""Text the database can hold. A log line or a model's reply may carry a NUL character or half of a surrogate pair: valid
JSON, but PostgreSQL refuses the whole record. Applied where text from outside enters an investigation."""

import re
from typing import Any

_REFUSED = re.compile("[\x00\ud800-\udfff]")


def storable(value: Any) -> Any:
    """`value` (a text, or lists and objects of them) with the characters PostgreSQL refuses replaced by U+FFFD."""
    if isinstance(value, str):
        return _REFUSED.sub("\ufffd", value) if _REFUSED.search(value) else value
    if isinstance(value, dict):
        return {storable(k): storable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [storable(v) for v in value]
    return value
