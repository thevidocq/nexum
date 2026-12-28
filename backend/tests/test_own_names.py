"""The names of Nexum's tools and codes never reach the texts of a verdict."""

from app.investigation import own_names, verdict_check


def test_tools_and_codes_are_written_in_the_language_of_the_report():
    given = {"category": "identity_access", "outcome": "true_positive_malicious",
             "source_update": {"comment": "Valutato. related_alarms non ha restituito allarmi; `related_alarms` è vuoto."},
             "reclassification_reason": "Da identity_access a ransomware_impact."}
    out = own_names.plain(given, "it")
    assert out["category"] == "identity_access" and out["outcome"] == "true_positive_malicious"
    assert out["source_update"]["comment"] == ("Valutato. Ricerca degli allarmi correlati non ha restituito allarmi; "
                                               "ricerca degli allarmi correlati è vuoto.")
    assert out["reclassification_reason"] == "Da identità e accessi a ransomware e impatto."
    assert own_names.plain("From identity_access.", "de") == "From identity access."


def test_commands_paths_and_words_stay():
    for text in ("Run `where x == \"identity_access\"` again", "C:\\Temp\\query_source.exe", "The exfiltration and other signs",
                 "```\nrelated_alarms | count\n```", "my_related_alarms_table"):
        assert own_names.plain(text, "en") == text


def test_a_quoted_statement_is_quoted_once():
    said = {"statement": "«Three alarms share the account».", "reason": "No step."}
    [issue], _ = verdict_check.judge_issues({"unsupported": [said]})
    assert issue["text"] == "«Three alarms share the account»: No step."
