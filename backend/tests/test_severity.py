from app.domain.severity import SEVERITIES, rank


def test_ranks_go_up_with_the_severity():
    assert rank("critical") > rank("high") > rank("medium") > rank("low") > 0 and len(SEVERITIES) == 4
