from tools.xl_timing import breakdown_word, load_dictionary, sung_breakdown

WORDS, MAP = load_dictionary()


def test_long_word_holds_the_stressed_vowel_and_passes_through_consonants():
    out = sung_breakdown(31800, 34400, "finest", WORDS, MAP)           # F AY1 N AH0 S T
    shapes = [p for p, _, _ in out]
    assert shapes == ["FV", "AI", "etc", "AI", "etc"]
    held = max(out, key=lambda x: x[2] - x[1])
    assert held[0] == "AI" and held == out[1] and held[2] - held[1] >= 2000
    assert out[0][2] - out[0][1] <= 100                                  # F/V only briefly


def test_short_words_match_xlights():
    assert sung_breakdown(1000, 1150, "the", WORDS, MAP) == breakdown_word(1000, 1150, "the", WORDS, MAP)
    assert sung_breakdown(5000, 5400, "finest", WORDS, MAP) == breakdown_word(5000, 5400, "finest", WORDS, MAP)


def test_covers_the_whole_word():
    out = sung_breakdown(126800, 128300, "Mary", WORDS, MAP)
    assert out[0][1] == 126800 and out[-1][2] == 128300
    assert all(a[2] == b[1] for a, b in zip(out, out[1:]))


def test_mouth_lead_moves_every_layer_earlier():
    from tools import xl_timing as xt
    data = {"segments": [{"text": "la", "start_time": 1.0, "end_time": 2.0,
                          "words": [{"text": "la", "start_time": 1.0, "end_time": 2.0}]}]}
    words, mapping = xt.load_dictionary()
    a = xt.track_layers(data, words, mapping, sung=True)
    b = xt.track_layers(data, words, mapping, sung=True, lead_ms=100)
    for la, lb in zip(a, b):
        assert [(l, s - 100, e - 100) for l, s, e in la] == lb


def test_lead_times_and_sync_file():
    from tools import arrange_song as ars
    assert ars.lead_times([(0.05, 1.0), (2.0, 3.0)], 100) == [(0.0, 0.9), (1.9, 2.9)]
    assert ars.mouth_lead_ms() % ars.FRAME_MS == 0
