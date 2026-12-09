import json
import re

import pytest

from tools import gen_site_config as sc
from tools import loops
from tools import wled_apply
from tools.gen_site_wiring import ip, load_sites, network


def sites():
    return load_sites()["sites"]


def test_slot_start_channels():
    assert [sc.slot_start(s) for s in range(1, 7)] == [1, 277, 553, 829, 1105, 1381]


def test_every_site_outputs_cover_its_trees_in_slot_order():
    for site in sites():
        outs = sc.fpp_outputs(site)["channelOutputs"][0]["universes"]
        assert len(outs) == len(site["trees"])
        for out, t in zip(outs, site["trees"]):
            net = network(site)
            assert out["address"] == f"{net['prefix']}.{net['tree_base'] + t['tree']}"
            assert out["startChannel"] == (t["slot"] - 1) * 276 + 1
            assert out["channelCount"] == 276
            assert out["type"] == 5            # DDP - One Based: WLED wants DDP offset 0
            assert out["active"] == 1
        # outputs tile the channel space without a gap or overlap
        edge = 1
        for out in outs:
            assert out["startChannel"] == edge
            edge += out["channelCount"]


def test_ips_and_hostnames_unique_across_all_sites():
    ips = [u["address"] for s in sites() for u in sc.fpp_outputs(s)["channelOutputs"][0]["universes"]]
    assert len(ips) == 14 == len(set(ips))
    static = [t["tree"] for s in sites() if network(s)["static"] for t in s["trees"]]
    cfgs = [sc.wled_config(t) for t in static]
    assert len({tuple(c["nw"]["ins"][0]["ip"]) for c in cfgs}) == len(static)
    cfgs = [sc.wled_config(t["tree"]) for s in sites() for t in s["trees"]]
    assert len({c["id"]["mdns"] for c in cfgs}) == 14


def test_wled_config_content():
    c = sc.wled_config(7)
    assert c["id"]["mdns"] == "stairtree-07"
    w = c["nw"]["ins"][0]       # tree 7 is at a default-network site: DHCP, reserved on the Zyxel
    assert w["ip"] == [0, 0, 0, 0] and w["gw"] == [0, 0, 0, 0] and w["sn"] == [255, 255, 255, 0]
    assert ip(7) == "192.168.0.227"
    led = c["hw"]["led"]["ins"][0]
    assert (led["start"], led["len"], led["pin"], led["type"]) == (0, 92, [16], 22)
    assert c["hw"]["led"]["total"] == 92
    assert c["if"]["live"]["en"] is True


def test_wled_apply_adds_credentials_only_in_memory():
    cfg = wled_apply.build(5, "HomeNet", "s3cret")
    assert cfg["nw"]["ins"][0]["psk"] == "s3cret" and cfg["nw"]["ins"][0]["ssid"] == "HomeNet"
    assert sc.wled_config(5)["nw"]["ins"][0]["ssid"] == sc.SSID_PLACEHOLDER


def test_playlists_reference_only_known_sequences():
    known = sc.known_sequences()
    pls = sc.playlists()
    for name, pl in pls.items():
        assert re.fullmatch(r"[-a-zA-Z0-9_ ]+", name)       # FPP playlist name rule
        used = sc.sequences_used(pl)
        assert used, name
        assert set(used) <= known, (name, set(used) - known)
        assert pl["playlistInfo"]["total_items"] == len(sc.entries(pl))
    assert "Frosty the Snowman" in sc.sequences_used(pls["Show B"])


def test_show_sets_follow_show_night():
    pls = sc.playlists()
    seqs = {k: sc.sequences_used(pls[f"Show {k}"]) for k in "ABC"}
    for k in "ABC":
        assert seqs[k][0] == "Skit tuning-up" and seqs[k][-1] == "Skit thank-you"
        songs = [s for s in seqs[k] if s in sc.SONGS]
        assert len(songs) == 4 and len(set(songs)) == 4
    assert [s for s in seqs["B"] if s in sc.SONGS][1] == sc.FROSTY
    # Bramble's story, in every playlist: sleepy songs (one or more in a row) only right after he
    # nods off, and he's woken right after them
    for name, pl in pls.items():
        s = sc.sequences_used(pl)
        i = 0
        while i < len(s):
            if s[i] in sc.SLEEPY_SONGS:
                j = i
                while j < len(s) and s[j] in sc.SLEEPY_SONGS:
                    j += 1
                assert s[i - 1] == "Skit bramble-sleeps" and s[j].startswith("Skit bramble-wakes"), name
                i = j
            i += 1
        assert s.count("Skit bramble-sleeps") == sum(x.startswith("Skit bramble-wakes") for x in s), name
    # songs and skits carry audio, the waiting loop does not
    for e in pls["Show A"]["mainPlaylist"]:
        if e["type"] != "pause":
            assert e["type"] == "both" and e["mediaName"]
    assert pls["Waiting"]["mainPlaylist"][0]["type"] == "sequence"


def _span(e):
    return e["start"], e["end"]


def _on(dates, day=None):
    return [e for e in sc.schedule_plan() if e["dates"] == dates and (day is None or e["day"] == day)]


DECEMBER = (sc.SEASON_START, "2026-12-26")       # Saturdays
EARLY_DEC, VIL_WEEK, XMAS_DAY = (sc.SEASON_START, "2026-12-19"), ("2026-12-20", "2026-12-22"), ("2026-12-25", "2026-12-26")


def _dates(e):
    """The real dates an entry runs on (its date range and its weekdays)."""
    import datetime
    a, b = (datetime.date.fromisoformat(x) for x in e["dates"])
    return {a + datetime.timedelta(days=k) for k in range((b - a).days + 1)
            if ((a + datetime.timedelta(days=k)).weekday() + 1) % 7 in sc.weekdays(e["day"])}


def test_schedule_matches_the_running_order():
    for dates, suffix, day in ((EARLY_DEC, " SAT week", sc.DOW_SUN_TO_FRI), (VIL_WEEK, " VIL week", sc.DOW_SUN_TO_FRI),
                               (XMAS_DAY, " SAT week", sc.DOW_SUN_TO_FRI), (("2026-12-27", "2026-12-30"), " NYE week", 7)):
        plan = _on(dates, day)
        shows = [e for e in plan if e["cls"] == "show"]
        assert [(e["start"] // 60, e["playlist"]) for e in shows] == [
            (17, f"Show A{suffix}"), (18, f"Show B{suffix}"), (19, f"Show C{suffix}"), (20, f"Show A{suffix}")]
        ann = [e["start"] for e in plan if e["cls"] == "announcement"]
        assert ann == [h * 60 + m for h in range(16, 20) for m in (15, 30, 45)]   # none after the 20:00 show
        gn = [e for e in plan if e["cls"] == "goodnight"]
        assert len(gn) == 1 and gn[0]["start"] == 21 * 60
        w = [e for e in plan if e["cls"] == "waiting"]
        assert len(w) == 1 and (w[0]["start"], w[0]["end"]) == (16 * 60, 21 * 60) and w[0]["repeat"] == 1
    assert {e["playlist"] for e in sc.schedule_plan()} <= set(sc.playlists())


def test_every_night_of_the_season_is_covered_once():
    import datetime
    days = {}
    for e in sc.schedule_plan():
        a, b = (datetime.date.fromisoformat(x) for x in e["dates"])
        for k in range((b - a).days + 1):
            d = a + datetime.timedelta(days=k)
            if (d.weekday() + 1) % 7 in sc.weekdays(e["day"]):   # FPP counts from Sunday = 0
                days.setdefault(d, set()).add((e["dates"], e["day"]))
    first, last = (datetime.date.fromisoformat(x) for x in (sc.PRESEASON_START, sc.SEASON_END))
    assert sorted(days) == [first + datetime.timedelta(days=k) for k in range((last - first).days + 1)]
    assert all(len(v) == 1 for v in days.values())   # one kind of night per date


def test_preseason_is_silent_loops_only():
    pre = [e for e in sc.schedule_plan() if e["dates"][0] < sc.SEASON_START]
    assert {e["playlist"] for e in pre} == {sc.WAITING, sc.NIGHT}   # no singing before the season
    assert all(e["dates"] == (sc.PRESEASON_START, sc._day_before(sc.SEASON_START)) for e in pre)


def test_fpp_day_codes():
    assert sc.weekdays(sc.DOW_SUN_TO_FRI) == {0, 1, 2, 3, 4, 5}
    assert sc.weekdays(sc.DOW_SATURDAY) == {6}
    assert sc.DOW_SUN_TO_FRI == 0x17E00


def test_saturday_special():
    plan = _on(DECEMBER, sc.DOW_SATURDAY)
    shows = {sc._hms(e["start"])[:5]: e["playlist"] for e in plan if e["cls"] == "show"}
    assert shows == {"17:00": sc.SAT_TEASER, "18:00": sc.SAT_SPECIAL, "19:00": "Show C", "20:00": "Show A"}
    ann = {sc._hms(e["start"])[:5]: e["playlist"] for e in plan if e["cls"] == "announcement"}
    assert ann["16:15"] == "Announce 17 Saturday" and ann["17:45"] == "Announce Special"
    assert "18:15" not in ann and "18:30" not in ann and ann["18:45"] == "Announce 19"
    pls = sc.playlists()
    special = [s for s in sc.sequences_used(pls[sc.SAT_SPECIAL]) if s in sc.SONGS]
    assert sorted(special) == sorted(sc.SONGS[:9])                     # every Christmas song, once
    teaser = [s for s in sc.sequences_used(pls[sc.SAT_TEASER]) if s in sc.SONGS]
    assert len(teaser) == 2 and sc.sequences_used(pls[sc.SAT_TEASER])[-1] == "Skit save-your-voices"
    weekday_shows = {e["playlist"] for e in _on(EARLY_DEC, sc.DOW_SUN_TO_FRI) if e["cls"] == "show"}
    assert all(sc.sequences_used(pls[p])[-1] == "Skit thank-you-week" for p in weekday_shows)


def test_village_night():
    plan = _on((sc.VILLAGE_NIGHT, sc.VILLAGE_NIGHT))
    shows = {sc._hms(e["start"])[:5]: e["playlist"] for e in plan if e["cls"] == "show"}
    assert shows == {"17:00": "Show A village", "18:00": sc.VILLAGE_SPECIAL, "19:00": "Show C village",
                     "20:00": "Show A village late"}
    pls = sc.playlists()
    assert "Skit auditions" in sc.sequences_used(pls["Show A village"]) and "Skit auditions" in sc.sequences_used(pls["Show C village"])
    assert sc.sequences_used(pls[sc.VILLAGE_SPECIAL])[0] == "Skit village-special"
    assert "Skit village-roll-call" in sc.sequences_used(pls["Show A village late"])
    special = [s for s in sc.sequences_used(pls[sc.VILLAGE_SPECIAL]) if s in sc.SONGS]
    assert sorted(special) == sorted(sc.SONGS[:9])
    ann = {sc._hms(e["start"])[:5]: e["playlist"] for e in plan if e["cls"] == "announcement"}
    assert ann["16:15"] == "Announce 17 Village" and ann["17:45"] == "Announce Village Special"
    assert not [t for t in ann if "18:00" <= t < "18:35"]               # none inside the special
    week = {e["playlist"] for e in _on(VIL_WEEK, sc.DOW_SUN_TO_FRI) if e["cls"] == "show"}
    assert all(sc.sequences_used(pls[p])[-1] == "Skit thank-you-vil-week" for p in week)


def test_christmas_eve():
    plan = _on((sc.XMAS_EVE, sc.XMAS_EVE))
    pls = sc.playlists()
    shows = [e["playlist"] for e in plan if e["cls"] == "show"]
    assert len(shows) == 4
    assert all("Skit santa-calls" in sc.sequences_used(pls[p]) for p in shows[:3])
    assert "Skit santa-nearly" in sc.sequences_used(pls[shows[3]])
    assert all(sc.sequences_used(pls[p])[-1] == "Skit thank-you-xmas-eve" for p in shows)
    gn = [e for e in plan if e["cls"] == "goodnight"]
    assert len(gn) == 1 and gn[0]["playlist"] == sc.XMAS_EVE_GOODNIGHT and gn[0]["start"] == 21 * 60


def test_new_years_eve():
    plan = _on((sc.NYE, sc.NYE))
    cd = [e for e in plan if e["cls"] == "countdown"]
    assert len(cd) == 1 and sc.schedule_plan().index(cd[0]) == 0           # beats everything
    assert sc._hms(cd[0]["start"]) == "23:59:20" and cd[0]["stop"] == sc.STOP_AFTER_LOOP
    assert sc._hms(cd[0]["end"], last_second=True) == "23:59:59"           # no entry crosses midnight
    assert not [e for e in plan if e["playlist"] == sc.GOODNIGHT]          # no 21:00 goodnight tonight
    assert [sc._hms(e["start"])[:5] for e in plan if e["cls"] == "show"] == ["17:00", "18:00", "19:00", "20:00", "22:00", "23:15"]
    assert all(e["playlist"].endswith(" NYE") or e["playlist"] == sc.NYE_LATE for e in plan if e["cls"] == "show")
    asleep = [e for e in plan if e["cls"] == "waiting_asleep"]
    assert len(asleep) == 1 and asleep[0]["end"] == cd[0]["start"]
    assert sc.sequences_used(sc.playlists()[sc.COUNTDOWN])[:2] == ["Skit countdown", "Auld Lang Syne"]


def test_new_years_day():
    plan = _on((sc.NYD, sc.NYD))
    assert [e["start"] // 60 for e in plan if e["cls"] == "show"] == [15, 16, 17, 18, 19]
    assert {e["playlist"] for e in plan if e["cls"] == "show"} == {sc.NYD_SHOW}
    gn = [e for e in plan if e["cls"] == "goodnight"]
    assert len(gn) == 1 and gn[0]["playlist"] == sc.NYD_GOODNIGHT
    christmas = set(sc.SONGS[:9])
    assert not christmas & set(sc.sequences_used(sc.playlists()[sc.NYD_SHOW]))


def test_schedule_priority_and_overlaps():
    """FPP gives the entry earlier in the file priority. Entries of the same kind never overlap;
    an overlap between kinds is only allowed where the higher-priority kind is earlier.
    Entries on different dates never meet."""
    plan = sc.schedule_plan()
    for i, a in enumerate(plan):
        for j, b in enumerate(plan):
            if j <= i or not _dates(a) & _dates(b):
                continue
            overlap = a["start"] < b["end"] and b["start"] < a["end"]
            if a["cls"] == b["cls"] and a["cls"] != "waiting":
                assert not overlap, (a, b)
            if overlap:
                assert sc.CLASS_RANK[a["cls"]] < sc.CLASS_RANK[b["cls"]], (a, b)
    assert plan[-1]["cls"] == "waiting"      # the background loop is the lowest priority


def test_schedule_json_shape():
    for e in sc.schedule():
        assert set(e) == {"enabled", "playlist", "day", "startTime", "endTime", "repeat",
                          "startDate", "endDate", "stopType"}
        assert re.fullmatch(r"\d\d:\d\d:\d\d", e["startTime"]) and re.fullmatch(r"\d\d:\d\d:\d\d", e["endTime"])
        assert e["startTime"] < e["endTime"] and e["day"] in (7, sc.DOW_SATURDAY, sc.DOW_SUN_TO_FRI) and e["stopType"] in (0, 1, 2)


def test_generated_files_are_current_and_secret_free(tmp_path):
    sc.main()
    files = sorted(sc.WLED_DIR.glob("stairtree-*.json")) + sorted(sc.FPP_DIR.glob("site-*/**/*.json"))
    assert len(files) >= 14 + 4 * 11
    for f in files:
        text = f.read_text(encoding="utf-8")
        json.loads(text)
        assert not re.search(r'"(psk|pass|password|apsk|key|token)"', text, re.I), f
    for tree in range(1, 15):
        c = json.loads((sc.WLED_DIR / f"stairtree-{tree:02d}.json").read_text(encoding="utf-8"))
        assert c == sc.wled_config(tree)
        assert "psk" not in c["nw"]["ins"][0]
    # every site got the same playlists and schedule
    for site in sites():
        base = sc.FPP_DIR / site["id"]
        assert json.loads((base / "schedule.json").read_text(encoding="utf-8")) == sc.schedule()
        assert {p.stem for p in (base / "playlists").glob("*.json")} == set(sc.playlists())


def test_playlist_media_are_the_arranged_audio_files():
    """Every song/skit in a playlist plays its arrangement's real audio file (data/songs/*.json)."""
    media = sc.arranged_media()
    missing = sorted({s for pl in sc.playlists().values() for s in sc.sequences_used(pl)} - set(media) - loops.all_sequences()
                     - {sc.sync_test.NAME})     # generated by tools/sync_test.py, not arranged
    for pl in sc.playlists().values():
        for e in pl["mainPlaylist"]:
            seq = e.get("sequenceName", "").removesuffix(".fseq")
            if "mediaName" in e and seq in media:
                assert e["mediaName"] == media[seq]
    assert not missing, f"not arranged yet: {missing}"


NORMAL_NIGHTS = [(EARLY_DEC, sc.DOW_SUN_TO_FRI), (VIL_WEEK, sc.DOW_SUN_TO_FRI), (XMAS_DAY, sc.DOW_SUN_TO_FRI),
                 (DECEMBER, sc.DOW_SATURDAY), (("2026-12-27", "2026-12-30"), 7), ((sc.VILLAGE_NIGHT, sc.VILLAGE_NIGHT), 7),
                 ((sc.XMAS_EVE, sc.XMAS_EVE), 7)]


def test_night_loop_follows_every_goodnight_until_the_backstop():
    pls = sc.playlists()
    for dates, day in NORMAL_NIGHTS:
        plan = _on(dates, day)
        gn = [e for e in plan if e["cls"] == "goodnight"]
        night = [e for e in plan if e["cls"] == "night"]
        assert len(gn) == 1 and len(night) == 1, dates
        n = night[0]
        assert n["playlist"] == (sc.NIGHT_XMAS_EVE if dates[0] == sc.XMAS_EVE else sc.NIGHT)
        assert n["start"] == gn[0]["start"] == 21 * 60                      # the Goodnight outranks it and goes first
        assert sc._hms(n["end"], last_second=True) == "23:29:59"           # backstop: lights out by 23:30
        assert n["stop"] == sc.STOP_GRACEFUL and n["repeat"] == 1          # graceful: Lights Out plays
        w = [e for e in plan if e["cls"] == "waiting"]
        assert w[0]["end"] <= n["start"]
    assert sc.CLASS_RANK["goodnight"] < sc.CLASS_RANK["night"]
    assert sorted(sc.CLASS_RANK, key=sc.CLASS_RANK.get)[-2:] == ["night", "waiting"]   # lowest priority but one
    for name, lead in ((sc.NIGHT, "Lights Out"), (sc.NIGHT_XMAS_EVE, "Lights Out Asleep")):
        pl = pls[name]
        assert sc.sequences_used(pl)[-1] == lead and len(pl["leadOut"]) == 1
        assert [e["sequenceName"] for e in pl["mainPlaylist"]] == [f"{s}.fseq" for s in loops.loop_sequences(name)]
        assert all(e["type"] == "sequence" for e in sc.entries(pl))          # silent


def test_no_night_loop_after_the_seasons_last_goodnight():
    plan = _on((sc.NYD, sc.NYD))
    gn = [e for e in plan if e["cls"] == "goodnight"][0]
    night = [e for e in plan if e["cls"] == "night"]
    assert all(e["end"] <= gn["start"] for e in night)                      # nothing after "Goodnight Season"
    # the one on 1 January is New Year's Eve's, after the countdown, and stops at 00:30
    assert [(e["start"], sc._hms(e["end"], last_second=True), e["stop"]) for e in night] == [(0, "00:29:59", sc.STOP_GRACEFUL)]
    assert not [e for e in _on((sc.NYE, sc.NYE)) if e["cls"] == "night"]   # the countdown runs past midnight instead


def test_loop_playlists_end_with_their_lead_out():
    pls = sc.playlists()
    for name in (sc.WAITING, sc.WAITING_ASLEEP, sc.NIGHT, sc.NIGHT_XMAS_EVE, sc.MORNING):
        pl = pls[name]
        assert pl["leadOut"] and pl["playlistInfo"]["leadOut_items"] == 1
        assert len({e["sequenceName"] for e in pl["mainPlaylist"]}) >= 3      # short pieces, not one long one
        assert set(sc.sequences_used(pl)) <= sc.known_sequences()
    for e in sc.schedule_plan():
        if e["cls"] == "waiting":
            assert e["stop"] == sc.STOP_HARD          # a show pre-empts it at once (a hard stop skips Lights Out)


def test_morning_ends_by_itself_after_about_three_hours():
    pl = sc.playlists()[sc.MORNING]
    assert sc.MORNING not in {e["playlist"] for e in sc.schedule_plan()}   # Home Assistant starts it
    assert pl["repeat"] == 0 and pl["loopCount"] == 1                      # one pass, however it's started
    one = loops.loop_sequences(sc.MORNING)
    names = [e["sequenceName"].removesuffix(".fseq") for e in pl["mainPlaylist"]]
    assert names == one * (len(names) // len(one))
    seconds = len(names) * loops.MORNING_S
    assert loops.MORNING_HOURS * 3600 <= seconds < loops.MORNING_HOURS * 3600 + len(one) * loops.MORNING_S
    assert sc.sequences_used(pl)[-1] == loops.MORNING_OFF


def test_site_a_is_on_home_network_with_reservations():
    site = next(s for s in sites() if s["id"] == "site-a")
    assert not network(site)["static"]
    assert ip(1) == "192.168.0.221" and ip(4) == "192.168.0.224"
    w = sc.wled_config(1)["nw"]["ins"][0]
    assert w["ip"] == [0, 0, 0, 0] and w["gw"] == [0, 0, 0, 0]   # DHCP, as WLED reports it


def test_unassigned_tree_takes_default_network():
    assert ip(15) == "192.168.0.235"
