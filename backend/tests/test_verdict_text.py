"""The texts of a verdict: clean, whole, and asked for in the words of the editable prompt."""

from app.ai.prompts.service import ORIGINAL
from app.connectors.base import plain_text
from app.investigation.agent import InvestigationRunner
from app.investigation.linked import LinkedAlarms
from app.investigation.tools import TOOLS
from app.investigation.verdict_text import text


def test_what_is_left_of_the_tool_call_is_removed():
    whole = "Più appropriata per l'organizzazione."
    assert text(whole + '", "steps": [6, 13, 15, 28]}', 2000) == whole
    assert text('It is critical.", "value": "critical"}}', 1000) == "It is critical."
    assert text({"reason": "Privileged account."}, 1000) == "Privileged account."
    assert text(None, 10) == ""
    # A log line quoted whole, and ordinary text, stay as they are.
    for whole in ('The log says {"user": "a.ferri", "result": [0]}', 'He ran "whoami", then left.', "Rate: 5}"):
        assert text(whole, 1000) == whole


def test_the_steps_in_brackets_are_not_for_who_reads():
    given = "Separate guessing (step 1, step 2, step 3). Nine changes (passi 23 e 27)."
    assert text(given, 500) == "Separate guessing. Nine changes."
    for whole in ("Rule T1078 (step-up MFA).", "It took a step (3 hosts).", "Sources [3]."):
        assert text(whole, 500) == whole


def test_a_long_text_ends_with_a_sentence_or_a_word():
    assert text("First sentence. Second sentence is longer than the limit.", 25) == "First sentence."
    cut = text("A single sentence with no end that goes on and on", 20)
    assert cut == "A single sentence…" and len(cut) <= 20


def test_a_missing_comment_is_asked_for_in_the_words_of_the_prompt():
    agent = InvestigationRunner.__new__(InvestigationRunner)
    agent.verdict_tool, agent.candidates, agent.seqs = ORIGINAL.tool(TOOLS["propose_verdict"]), {}, set()
    agent.triage, agent.analyst_questions, agent.answers_asked = None, [], False
    agent.linked, agent.reasons_asked, agent.ties_asked = LinkedAlarms([], False), False, False
    agent.case_analyses, agent.alarms_asked = [], False
    missing = agent._missing({})
    assert set(missing) == {"source_update.comment", "severity", "events"}
    assert "in prose" in missing["source_update.comment"] and "critical" in missing["severity"]


def test_a_source_without_markdown_gets_plain_text():
    comment = "**Malicious, critical.** The audit was disabled with `auditpol /set /category:*`.\n\n**Actions**\n\n- isolate it"
    assert plain_text(comment) == ("Malicious, critical. The audit was disabled with auditpol /set /category:*.\n\nActions\n\n"
                                   "- isolate it")


def test_steps_in_a_row_go_with_their_commas():
    assert text("Two allows prove no logon (step 4) (step 15).", 1000) == "Two allows prove no logon."
    assert text("Under Program Files (step 5), (step 6),(step 7), [step 8]. Next, a (step 2) b, c (step 3), and d.", 1000) \
        == "Under Program Files. Next, a b, c, and d."
