"""The arguments of a tool call, read as the schema says whatever format the model mixed into them."""

from app.ai.tool_args import as_schema
from app.investigation.tools import TOOLS

CLASSIFY = TOOLS["classify_alarm"]["parameters"]
VERDICT = TOOLS["propose_verdict"]["parameters"]
Q = ["Did the user sign in from there?", "Is the address known?", "Was MFA passed?"]


def _questions(args: dict) -> list:
    return as_schema(args, CLASSIFY)["questions"]


def test_no_question_is_lost_whatever_the_model_writes_around_them():
    mark = '<parameter name="question_{}">'
    assert _questions({"questions": Q}) == Q
    # As seen with Claude Haiku: the first in its place with its sign, the others as arguments of their own.
    assert _questions({"questions": mark.format(1) + Q[0], "question_3": Q[2], "question_2": Q[1]}) == Q
    assert _questions({"question_1": Q[0], "question_2": Q[1], "question_3": Q[2]}) == Q
    block = "\n".join(mark.format(n) + q + "</parameter>" for n, q in enumerate(Q, 1))
    assert _questions({"questions": block}) == _questions({"questions": [block]}) == Q


def test_an_argument_written_inside_another_goes_back_to_its_place():
    out = as_schema({"category": "malware", "hypothesis": 'A dropper.</parameter>\n<parameter name="rationale">Unsigned file.'},
                    CLASSIFY)
    assert out["hypothesis"] == "A dropper." and out["rationale"] == "Unsigned file."
    kept = as_schema({"hypothesis": 'A.<parameter name="rationale">Inner.', "rationale": "Given."}, CLASSIFY)
    assert kept == {"hypothesis": "A.", "rationale": "Given."}  # one that was given stays


def test_ordinary_text_is_left_as_it_is():
    args = {"summary": "It ran <script> and param name=1; x < y > z.", "category": "malware", "unknown_1": "x",
            "source_update": {"comment": "Line one.\n\n- **a**"}}
    assert as_schema(args, VERDICT) == args


def test_the_comment_of_a_verdict_is_read_in_any_form():
    from app.investigation.tools import TOOLS
    schema = TOOLS["propose_verdict"]["parameters"]
    text = "First paragraph.\n\nSecond one."
    for given in ({"source_update": {"comment": text}}, {"source_update": text}, {"comment": text},
                  {"source_update.comment": text}, {"source_update": '{"comment": "First paragraph.\n\nSecond one."}'},
                  {"source_update": {}, "comment": text}):
        assert as_schema({"outcome": "benign", **given}, schema) == {"outcome": "benign", "source_update": {"comment": text}}
    both = as_schema({"source_update": {"comment": "Kept."}, "comment": "Other."}, schema)
    assert both["source_update"] == {"comment": "Kept."}
