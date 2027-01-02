"""What really happened behind a simulated alarm, for the kinds whose logs decide it: the logs are written from here, and
an evaluation of the investigations can compare its verdicts with it."""

from simulator import engine

MALICIOUS, AUTHORIZED = "malicious", "authorized"
BENIGN, FALSE_POSITIVE = "benign", "false_positive"  # of the companies at work only (simulator/enterprise/everyday.py)
DECIDED = ("impossible_travel", "anonymous_ip", "port_scan")


def of(seed: int, inc: engine.Incident) -> str | None:
    """None: the logs of this kind do not tell. An anonymising network is no way to work: always an attack."""
    if inc.expected:
        return inc.expected
    key = inc.template.key
    if key not in DECIDED:
        return None
    if key == "anonymous_ip":
        return MALICIOUS
    return AUTHORIZED if engine._rng(seed, "truth", inc.name).random() < 0.5 else MALICIOUS
