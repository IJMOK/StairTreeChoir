from tools import arrange_song as ars
from tools.backing import answer_groups, is_backing_text
from tools.lyric_timing import tidy


def test_detects_brackets_and_vocables_not_lead_lines():
    assert is_backing_text("(Hee-haw, hee-haw)")
    assert is_backing_text("Pa rum pum pum pum")
    assert is_backing_text("Rum pum pum pum")
    assert not is_backing_text("Me and my drum")
    assert not is_backing_text("Hey! Chingedy ching,")


def test_backing_goes_to_every_tree_not_on_the_lead():
    arr = {"groups": {"two": [2], "all": [1, 2, 3, 4, 5, 6]}, "lines": {"1": "two", "2": "two", "3": "all", "4": "all"}}
    g = answer_groups(arr, 4, [2, 4])
    assert g[2] == [1, 3, 4, 5, 6]
    assert g[4] == [1, 2, 3, 4, 5, 6]          # lead is everyone: everyone answers


ARR = {"lyrics_track": "L", "backing_track": "LB", "groups": {"one": [1], "rest": [2, 3, 4, 5, 6]},
       "lines": {"1": "one", "2": "rest"}, "backing": [2], "sections": []}
LINES = [(1.0, 3.0), (2.5, 4.0)]                 # the backing line overlaps the lead


def test_backing_may_overlap_the_lead_on_its_own_track():
    assert ars.singing_windows(ARR, LINES, 1) == [(900, 3150)]
    assert ars.track_windows(ARR, LINES, 2) == [(2400, 4150, "LB")]


def test_tidy_keeps_tracks_apart_only_from_their_own_kind():
    data = {"segments": [{"text": "a", "start_time": 1.0, "end_time": 3.0, "words": [{"text": "a", "start_time": 1.0, "end_time": 3.0}]},
                         {"text": "pa", "start_time": 2.5, "end_time": 4.0, "words": [{"text": "pa", "start_time": 2.5, "end_time": 4.0}]}]}
    tidy(data, backing={2})
    assert data["segments"][0]["end_time"] == 3.0
    tidy(data)
    assert data["segments"][0]["end_time"] == 2.5


def test_backing_trees_look_at_the_lead_they_answer():
    arr = {"lyrics_track": "L", "backing_track": "LB", "groups": {"two": [2], "rest": [1, 3, 4, 5, 6]},
           "lines": {"1": "two", "2": "rest"}, "backing": [2], "sections": []}
    lines = [(1.0, 3.0), (3.5, 5.0)]                    # tree 2 sings, then the rest answer
    sing = {t: ars.singing_windows(arr, lines, t) for t in ars.TREES}
    lead = {t: ars.singing_windows(arr, lines, t, "lead") for t in ars.TREES}
    during_backing = lambda t: [d for x, y, d in ars.gaze_pieces(3500, 5000, t, sing, lead)]
    assert during_backing(1) == ["left"]                # tree 2 is on tree 1's left (slot 1 is on the right)
    assert during_backing(6) == ["right"]
    assert during_backing(2) == ["left"]                # the silent lead looks at the backing (mostly to its left)
    assert ars.gaze_pieces(1000, 3000, 2, sing, lead) == []   # singing lead: eyes front
