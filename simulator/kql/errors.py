"""The one error of the KQL emulation: the Sentinel emulator answers it with the API's 400 `BadArgumentError`."""


class KqlError(Exception):
    pass


def unresolved(name: str) -> KqlError:
    """A name that is not a column of the table at that point of the query (Log Analytics' own wording)."""
    return KqlError(f"Failed to resolve scalar expression named '{name}'")


def unsupported_operator(name: str) -> KqlError:
    return KqlError(f"operator not supported by the simulator: {name}")
