from tools.vocal_snap import snap


def timing():
    return {"segments": [
        {"text": "Hey ching", "start_time": 6.2, "end_time": 7.8,
         "words": [{"text": "Hey", "start_time": 6.2, "end_time": 6.8}, {"text": "ching", "start_time": 7.1, "end_time": 7.8}]},
        {"text": "(Hee-haw, hee-haw)", "start_time": 7.8, "end_time": 8.5,
         "words": [{"text": "Hee-haw", "start_time": 7.8, "end_time": 8.1}, {"text": "hee-haw", "start_time": 8.1, "end_time": 8.5}]},
    ]}


def test_backing_line_reaches_further_and_previous_line_gives_way():
    new, moves = snap(timing(), [7.6])
    w = new["segments"][1]["words"][0]
    assert w["start_time"] == 7.6 and new["segments"][1]["start_time"] == 7.6
    assert new["segments"][0]["end_time"] <= 7.6           # tidy(): lines never overlap
    assert moves == [(2, "Hee-haw", 7.8, 7.6)]


def test_lead_line_only_snaps_close_onsets():
    _, moves = snap(timing(), [6.0])                       # 0.2 s from "Hey": too far for a lead line
    assert moves == []


def test_never_passes_a_neighbour():
    _, moves = snap(timing(), [8.05])                      # nearer hee-haw 2 than leaves room for word 1
    assert all(new <= 8.0 or word == "hee-haw" for _, word, _, new in moves)


def test_squeezed_backing_pair_takes_one_onset_each():
    """Dominick line 5: two hee-haws squeezed into 0.38 s; the brays start at 11.99 and 12.28."""
    data = {"segments": [
        {"text": "Chingedy ching", "start_time": 10.9, "end_time": 11.9,
         "words": [{"text": "Chingedy", "start_time": 10.9, "end_time": 11.2}, {"text": "ching", "start_time": 11.2, "end_time": 11.9}]},
        {"text": "(Hee-haw, hee-haw)", "start_time": 12.28, "end_time": 12.66,
         "words": [{"text": "Hee-haw", "start_time": 12.28, "end_time": 12.38}, {"text": "hee-haw", "start_time": 12.38, "end_time": 12.66}]},
    ]}
    new, _ = snap(data, [11.99, 12.28])
    assert [w["start_time"] for w in new["segments"][1]["words"]] == [11.99, 12.28]


def test_fallback_lines_are_the_evenly_spread_ones():
    from tools.vocal_snap import fallback_lines
    even = {"text": "Our finest gifts we bring", "start_time": 28.75, "end_time": 30.75,
            "words": [{"text": w, "start_time": 28.75 + 0.4 * k, "end_time": 29.15 + 0.4 * k}
                      for k, w in enumerate("Our finest gifts we bring".split())]}
    sung = timing()["segments"][0]
    assert fallback_lines({"segments": [sung, even]}) == [2]
