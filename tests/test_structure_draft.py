from tools.draft_arrange import draft
from tools.structure import analyse


def seg(text, t):
    return {"text": text, "start_time": t, "end_time": t + 1.5, "words": [{"text": w, "start_time": t, "end_time": t + 1.5} for w in text.split()]}


CHORUS = ["Hey ching", "(Hee-haw, hee-haw)", "It's the donkey.", "(La la la la)"]
SONG = [seg(x, 2 * k) for k, x in enumerate(CHORUS + ["Santa's got a friend,", "His name is Dom.", "The cutest donkey,",
                                                     "You never see him kick."] + CHORUS + ["Buon Natale!"] + ["(Hee-haw)"] * 3)]


def test_structure_finds_choruses_verse_and_tag():
    lines = analyse(SONG)["lines"]
    assert [l["kind"] for l in lines[:4]] == ["chorus"] * 4 and lines[0]["occurrence"] == 1
    assert lines[8]["kind"] == "chorus" and lines[8]["occurrence"] == 2
    assert {l["kind"] for l in lines[4:8]} == {"verse"}
    assert {l["kind"] for l in lines[12:]} == {"tag"}


def test_draft_follows_robs_rules():
    g = draft(SONG)
    assert g[0] == [1, 2, 5, 6] and g[1] == [3, 4]          # first chorus: lead vs backing answering it
    assert g[3] == [1, 2, 3, 4, 5, 6]                       # closing la-la: everyone
    assert g[4] == g[5] and g[6] == g[7] and len(g[4]) == 2 and g[6] == [1, 2, 3, 4, 5, 6]   # sentence by sentence, pairs building to everyone
    assert all(x == [1, 2, 3, 4, 5, 6] for x in g[8:12])    # later chorus: everyone
    assert g[12] == [5] and [x[0] for x in g[13:]] == [1, 2, 3]   # solo shout, then the repeats pass along


def test_asleep_trees_sing_nothing():
    from tools import draft_arrange as da
    segs = [{"start_time": float(i * 4), "end_time": i * 4 + 3.0, "text": t}
            for i, t in enumerate(["one thing.", "two things.", "three things.", "four things."])]
    got = da.draft(segs, set(), [{"tree": 5, "from": None, "until": None}])
    assert all(5 not in g and g for g in got)
