"""The comment for the source carries no reference number of the investigation."""

import pytest

from app.investigation.agent import _for_source


@pytest.mark.parametrize(("comment", "sent"), [
    ("Escalate to L2 [1, 2, 3].", "Escalate to L2."),
    ("High criticality [2]. Tell IT first [1][3].", "High criticality. Tell IT first."),
    ("Steps [2-5] show it.", "Steps show it."),
    ("Port [443] and 10.0.0[.]1, event [4625].", "Port [443] and 10.0.0[.]1, event [4625]."),
    ("[INC-12] Contained.", "[INC-12] Contained."),
])
def test_reference_numbers_are_dropped(comment, sent):
    assert _for_source(comment, 12) == sent
