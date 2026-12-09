from tools.apply_review import group_for


def test_reuses_matching_group():
    groups = {"A": [1, 2, 3], "all": [1, 2, 3, 4, 5, 6]}
    assert group_for(groups, [3, 1, 2]) == "A"
    assert len(groups) == 2


def test_new_group_named_after_slots():
    groups = {"A": [1, 2, 3]}
    assert group_for(groups, [5, 1, 3]) == "135"
    assert groups["135"] == [1, 3, 5]
