from impl import is_eligible


def test_underage() -> None:
    assert is_eligible(16) is False


def test_adult() -> None:
    assert is_eligible(25) is True
