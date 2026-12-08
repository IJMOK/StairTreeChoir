import pytest

pytest.importorskip("shapely")

from tools import gen_controller as gc  # noqa: E402
from tools import gen_pcb as gp  # noqa: E402


def pcb_lookup():
    """(part, pin) as gen_controller names them -> the PCB pads' nets."""
    out = {}
    for p in gp.pads():
        part, pin = p.ref.split()[0].split(".", 1)
        if part in ("J2", "J3", "U1"):
            pin = int(pin)
        elif part == "M":
            pin = pin.rstrip("ab")
        out.setdefault((part, pin), []).append(p.net)
    return out


def test_esp32_u1_and_mini560_in_the_protoboard_holes():
    # These set the box's fit (tall parts, the Mini560 standing at the column A edge); R1, R2, C1, C2
    # and JD are placed for the 1mm isolation rules.
    pcb = {p.ref.split()[0]: (round(p.x, 3), round(p.y, 3)) for p in gp.pads()}
    for header, names in (("J2", gc.J2), ("J3", gc.J3)):
        for i in range(1, len(names) + 1):
            assert pcb[f"{header}.{i}"] == tuple(round(v, 3) for v in gp.gxy(*gc.esp_hole(header, i)))
    for p in gc.U1_PINS:
        assert pcb[f"U1.{p}"] == tuple(round(v, 3) for v in gp.gxy(*gc.u1_hole(p)))
    for ref, row in (("M.OUT+a", 3), ("M.OUT+b", 4), ("M.OUT-a", 7), ("M.OUT-b", 8)):
        assert pcb[ref] == tuple(round(v, 3) for v in gp.gxy(2, row))


def test_same_circuit_as_the_protoboard():
    look = pcb_lookup()
    seen = {}
    for net, members in gc.NETS.items():
        pcb_nets = {n for m in members for n in look[m]}
        assert len(pcb_nets) == 1, (net, pcb_nets)
        seen[net] = pcb_nets.pop()
    assert len(set(seen.values())) == len(seen)       # different nets stay apart


def test_fixings_match_the_box():
    assert (gp.BOARD_W, gp.BOARD_H, gp.HOLE_IN) == (70.0, 50.0, 2.0)  # tree-box params pb_w, pb_h, pb_hole_in


def test_no_tool_changes_inside_a_file():
    # one tool per file (Z is touched off again after each change): V-bit, drill, 1mm end mill, 2mm cut-out
    for text in gp.gcode_job().values():
        assert "M06" not in text and "M6 " not in text
    assert gp.EM_D == gp.DR_D == 1.0
    assert "V-BIT" in gp.gcode_isolation().splitlines()[2]
    assert "2MM" in gp.gcode_outline().splitlines()[2]


def test_job_order_spares_the_end_mill():
    # Rob has one 1mm end mill: isolation first, then the drill, the end mill's deep cuts last
    job = gp.gcode_job()
    assert list(job) == list(gp.JOB)
    assert "TWIST DRILL" in job["cam/2_drill_1mm_twist.nc"]
    assert "TWIST DRILL" not in job["cam/1_isolation_vbit.nc"] + job["cam/3_bore_1mm.nc"] + job["cam/4_outline_2mm.nc"]


def test_milled_copper_matches_the_netlist():
    cu = gp.copper()
    report, fails = gp.checks(cu, gp.gcode_all())
    assert not fails, "\n".join(report)


def test_component_side_face_covers_a_board_placed_by_eye():
    assert gp.face_check(gp.gcode_face()).startswith("- PASS")


def test_no_nested_comments():
    for text in (*gp.gcode_job().values(), gp.gcode_face(), gp.gcode_frame()):
        for line in text.splitlines():
            if "(" in line:
                inner = line[line.index("(") + 1:line.rindex(")")]
                assert "(" not in inner and ")" not in inner, line


def test_v2_no_thin_copper_drawn():
    # Rob, 5 Dec 2026: slim tracks flaked off the first panel. Tracks keep a margin over the minimum.
    assert gp.MIN_CU >= 1.0 and gp.SLIVER >= gp.MIN_CU
    for net, runs in gp.TRACKS.items():
        for w, _ in runs:
            assert w >= gp.MIN_CU + 0.2, (net, w)
    assert gp.SPOKE_W > gp.MIN_CU


def test_v3_gnd_pour_is_one_piece_without_a_wire_link():
    # v2 needed W1 into the pour fenced in under the ESP32; v3's 0.45 gaps leave a copper path in
    nets, _, _ = gp.design()
    assert gp.JUMPERS == []
    assert len(gp.components(nets["GND"])) == 1


def test_v3_vbit_passes_meet_with_the_sheet_low():
    # Rob has no probing: the two passes in each gap must still meet when the V-bit cuts ISO_TOL shallow
    assert gp.GAP - 2 * gp.R_EDGE < gp.W_MIN
    assert gp.ISO_STEP < gp.W_MIN
    assert gp.ISO_DEPTH - gp.ISO_TOL > 0.035          # still through 1oz copper


def test_v3_sheet_low_still_isolates():
    report, fails = gp.checks(gp.copper(), gp.gcode_all(), gp.ISO_DEPTH - gp.ISO_TOL)
    nets = [f for f in fails if f.startswith(("milled copper", "the isolation"))]
    assert not nets, "\n".join(report)


def test_v3_rings_and_test_points():
    assert min(p.ring() for p in gp.pads()) >= 0.45
    tps = {p.ref: p.net for p in gp.pads() if p.ref.startswith("TP.")}
    assert tps == {"TP.5V": "5V", "TP.GND": "GND", "TP.IO16": "DATA3", "TP.OUT": "DATAOUT"}


def test_v3_font_has_no_closed_letters():
    # a closed counter would leave a floating island of copper inside the letter
    for ch, strokes in gp.FONT.items():
        for st in strokes:
            assert st[0] != st[-1], ch


def test_flatness_check_pauses_above_the_sheet():
    text = gp.gcode_flatness()
    assert sum(l.strip() == "M00" for l in text.splitlines()) == 9
    assert "M03" not in text
