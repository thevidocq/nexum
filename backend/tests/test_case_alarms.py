"""The alarms of a case in its classification (app.investigation.case_alarms)."""

from app.ai.prompts.catalog import GUIDED
from app.investigation import case_alarms
from app.investigation.mentis_questions import CATEGORY_WORDS
from app.investigation.tools import CATEGORIES, TOOLS

MAIN = {"alarm_id": "m", "ref": "#1365", "title": "Audit"}
ANALYSED = [{"alarm_id": "a", "ref": "#1381", "title": "Binary", "outcome": "true_positive_malicious", "summary": "By r.colombo.",
             "with": [{"ref": "#1382", "title": "Binary again"}]}]
OTHERS = [{"alarm_id": x, "ref": r, "title": "T"} for x, r in (("a", "#1381"), ("b", "#1382"), ("c", "#13"), ("d", None))]


def test_every_alarm_has_one_line():
    alarms = case_alarms.listed(MAIN, ANALYSED, OTHERS)
    assert [a["alarm_id"] for a in alarms] == ["m", "a", "c", "d"]  # the one investigated with another is on its line
    given = case_alarms.reasons(alarms, [{"incident": "#1365", "why": "Audit off."}, {"incident": "Alarm #13", "why": "Same."},
                                         {"incident": "#999", "why": "Not of the case."}, {"incident": "#1381", "why": ""}, "x"])
    assert given == {"m": "Audit off.", "c": "Same."}
    lines = case_alarms.lines(alarms, given)
    assert [x["why"] for x in lines] == ["Audit off.", "By r.colombo.", "Same.", None]
    assert all("summary" not in x for x in lines)


def test_the_tool_asks_for_the_alarms_only_of_a_case():
    alone = case_alarms.tool(TOOLS["classify_alarm"], [])["parameters"]
    assert "rationale" in alone["properties"] and "alarms" not in alone["properties"]
    case = case_alarms.tool(TOOLS["classify_alarm"], case_alarms.listed(MAIN, ANALYSED, []))["parameters"]
    assert "rationale" not in case["properties"] and "alarms" in case["required"]
    assert case["properties"]["alarms"]["items"]["properties"]["incident"]["enum"] == ["#1365", "#1381"]


def test_every_category_has_its_guidance_and_its_words():
    assert set(CATEGORIES) == {*GUIDED, "other"} == set(CATEGORY_WORDS["it"])
