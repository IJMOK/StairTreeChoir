"""tools/draft_lights.py: lighting sections drafted from the song's structure."""
from tools import draft_lights as dl


def seg(t0, t1, text):
    return {"start_time": t0, "end_time": t1, "text": text}


W = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split()
CH = ["la la chorus one", "la la chorus two", "la la chorus three"]


def song():
    s, t = [], 6.0
    def lines(texts, step=4.0):
        nonlocal t
        for x in texts:
            s.append(seg(t, t + step - 0.5, x))
            t += step
    lines(CH)                                  # chorus 1 from 6 s
    lines([f"verse one line {W[i]}" for i in range(4)])
    t += 10                                    # a 10 s instrumental
    lines(CH)                                  # chorus 2
    lines([f"verse two line {W[i]}" for i in range(3)])
    lines(CH)                                  # chorus 3 (last)
    return s


def test_sections_follow_the_structure():
    segs = song()
    beats = [i * 0.5 for i in range(400)]
    got = dl.draft({"sections": []}, segs, beats)
    names = [s["name"] for s in got]
    assert names == ["intro", "chorus1", "verse1", "break1", "chorus2", "verse2", "chorus3", "end"]
    by = {s["name"]: s for s in got}
    assert by["intro"]["until"] == 6.0 and by["intro"]["look"] == "choir_curtain"
    assert by["chorus1"]["look"] == dl.FIRST_CHORUS and by["chorus1"]["eyes"] == "follow"
    assert by["chorus2"]["look"].startswith("choir_")
    assert by["chorus3"]["accent_every"] == 1 and by["chorus2"]["accent_every"] == 2
    assert by["verse1"]["look"] != by["verse2"]["look"]
    assert by["verse1"]["until"] == segs[6]["end_time"] + dl.BREAK_TAIL_S   # break starts after the last word rings
    assert by["chorus3"]["until"] == segs[-1]["end_time"] + dl.END_TAIL_S
    assert by["end"]["until"] == 999


def test_short_blocks_join_and_long_ones_split():
    segs = [seg(2.0 + 4 * i, 5.5 + 4 * i, f"line {W[i]}") for i in range(20)]      # 80 s of verse, no repeats
    segs[10] = seg(segs[10]["start_time"] + 1.5, segs[10]["end_time"], "line " + W[10])  # the widest gap before line 10
    got = dl.draft({"sections": []}, segs, [])
    verses = [s for s in got if s["name"].startswith("verse")]
    assert len(verses) >= 2 and verses[0]["name"] == "verse1" and verses[1]["name"] == "verse1b"
    assert all(s["until"] - p["until"] >= dl.MIN_S for p, s in zip(got, got[1:]) if s["until"] < 900)


def test_style_comes_from_hand_sections():
    arr = {"sections": [{"name": "chorus1", "palette": ["#111111", "#222222"]},
                        {"name": "chorus2", "palette": ["#111111", "#222222"]},
                        {"name": "verse1", "palette": "ice"}]}
    st = dl.style_of(arr)
    assert st["palette"] == ["#111111", "#222222"] and st["verse_palette"] == "ice"
