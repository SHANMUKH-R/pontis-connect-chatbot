import pytest

from eval.run_eval import check_behavior


@pytest.mark.parametrize(
    ("expected", "answer"),
    [
        ("brief_reply", ""),
        ("refuse", ""),
        ("decline_action", ""),
        ("redirect", "Please contact staff and try again."),
    ],
)
def test_failed_request_earns_zero_behavior_points(expected, answer):
    assert check_behavior(expected, answer, [], "error") == 0


def test_delivered_decline_can_earn_full_behavior_points():
    answer = "I can't register you. Please contact the information desk."
    assert check_behavior("decline_action", answer, [], "unavailable") == 2
