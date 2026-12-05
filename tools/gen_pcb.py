"""Milled tree controller PCB (Rob, 25 Nov 2026): the protoboard circuit on single-sided 1.5mm FR4,
cut 6-up on the PrintNC from copper clad held down with double-sided tape, with ONE 1.0mm FLAT END
MILL (Rob: "going to have to do it all with a 1mm bit in one pass") and, since Rob has only the one
end mill (30 Nov 2026), a 1.0mm twist drill for the small holes and a 2mm end mill for the cut-out. The job runs in the order that
spends the 1mm end mill least on risky cuts: isolation while it's fresh, then the drill, its two bigger
holes, and the 2mm cut-out.

  python -m tools.gen_pcb          (make all runs it too)

writes electronics/pcb/:
  cam/0_air_frame.nc          spindle off, traces the job's footprint 5mm above the sheet (placement check)
  cam/1_isolation_1mm.nc      end mill: one pass round every copper area, and the label
  cam/2_drill_1mm_twist.nc    twist drill: every 1.0 hole, plus 1.0 pilots for JD and the fixing holes
  cam/3_bore_1mm.nc           end mill: opens the pilots out to JD 1.4 and the fixing holes 2.2
  cam/4_outline_2mm.nc        2mm end mill: cuts the 6 boards out, no tabs (the tape holds them)
  cam/5_clear_component_copper_6mm.nc  double-sided clad only, last: 6mm end mill skims the component
                              side's copper off one cut-out board at a time, placed by eye
  gerber/                     the board as Gerber + Excellon, for a viewer or other CAM
  board-*.svg, panel.svg      drawings; checks.md: the design and the G-code checked against the netlist

Isolation is one pass of the 1mm cutter round every signal track, every pad and every unused pad,
0.5mm out, so nets are exactly 1.0mm apart; all the copper that's left is one GND pour. That rule
sets the pads: 1.5mm wide where pins are 2.54 apart (oval, longer the other way), so the board is
re-routed, not the protoboard's wiring.

Kept from the 5 x 7cm protoboard: the 70 x 50 outline, the 4 fixing holes (2.0 in from each edge, the
tree box's pb_hole_in) and the holes of the ESP32, U1 and the Mini560, so the box and its fit checks
don't change. R1, R2, C1, C2 and JD sit wherever the 1mm rules let the tracks through.

Frames: "component view" = the protoboard drawing (component side, antenna end left, x right, y up,
origin at the board's bottom-left corner). The copper is milled face up, so the CNC sees it mirrored:
x_cnc = BOARD_W - x. G-code zero: X0 Y0 = the panel's bottom-left corner (board A's corner),
Z0 = the top of the copper.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from shapely import affinity
from shapely.geometry import LineString, MultiPolygon, Point, Polygon, box
from shapely.ops import unary_union

from tools.gen_controller import COLS, J2, J3, PITCH, ROWS, U1_PINS, esp_hole, u1_hole
from tools.tree_layout import ROOT

OUT = ROOT / "electronics" / "pcb"

# ---- board (identical to the protoboard and to the box's params: pb_w, pb_h, pb_hole_in) ----
BOARD_W, BOARD_H = 70.0, 50.0
HOLE_IN = 2.0            # fixing hole centres in from both edges (tree-box params pb_hole_in)
FIX_HOLE_D = 2.2         # M2 x 6 into the standoffs' heat-set inserts; 2.2 clears an M2
INSERT_KEEP = 2.5        # no signal copper this close to a fixing hole's centre (brass insert, screw)
THICK = 1.5              # FR4 sheet (Rob, 30 Nov 2026: the clad to be used is 1.5mm)
GRID_X0 = (BOARD_W - (COLS - 1) * PITCH) / 2    # the hole grid is centred, as in tools/cad_components.grid()
GRID_Y0 = (BOARD_H - (ROWS - 1) * PITCH) / 2

# ---- the one tool and how it cuts (PrintNC, 18,000 rpm like the tread job) ----
EM_D = 1.0                         # flat 2-flute carbide end mill: isolation, label, JD and fixing holes
R = EM_D / 2
CLEAR = EM_D                       # copper to copper between nets = one pass of the cutter
# v2 (Rob, 5 Dec 2026, first panel: "some of the fine tracks were very slim so milled poorly and copper
# flaked off"): no copper narrower than MIN_CU anywhere. Pour narrower than that is cleared completely
# (pocketed), not left as a finger, and tracks are drawn at least that wide with margin.
MIN_CU = 1.0
SLIVER = MIN_CU                    # pour narrower than this is cleared out, not kept
POCKET_STEP = 0.45                 # between pocket passes (under the cutter radius, so they overlap)
# v2: without a solder mask the GND pads, sitting in the pour, let the solder run off into it (and the
# pour sinks the iron's heat). Each GND pad gets a thermal relief: a trench round it with up to
# SPOKES spokes, SPOKE_W wide, joining it to the pour, so the pad has a defined edge.
SPOKE_W = 1.2
SPOKES = 2
ISO_DEPTH = 0.20                   # through 35um copper; a flat cutter's width doesn't change with depth
ISO_FEED, ISO_PLUNGE = 350, 60
EM_DEPTH = THICK + 0.3             # holes and cut-out: through the board, into the tape
EM_PECK = 0.75
EM_PLUNGE, EM_HELIX_FEED, EM_FEED = 60, 150, 300
EM_STEPDOWN = 0.5                  # cut-out passes (4 to 1.8)
RPM = 18000

# ---- the 1.0 holes: a 1mm twist drill (Rob, 30 Nov 2026: only one 1mm end mill, so it does the
# isolation while it's fresh, a drill does the small holes, and the end mill's deep cuts come last)
DR_D = 1.0
DR_TIP = 0.3                       # a 118 degree point is 0.5 / tan(59) = 0.3 long
DR_DEPTH = THICK + 0.3 + DR_TIP    # full diameter right through the board, into the tape
DR_PECK = 0.5                      # then out above the copper to clear the chips
DR_FEED = 100                      # 0.01mm a turn at DR_RPM
DR_RPM = 10000                     # suits HSS or carbide

# ---- the cut-out: a 2mm end mill (Rob, 30 Nov 2026: the tool's changing anyway, and a 2mm cutter
# doesn't snap at 1.8 deep). The boards are 4mm apart, so neighbouring cuts just meet.
CUT_D = 2.0
CUT_R = CUT_D / 2
CUT_STEPDOWN = 1.0                 # two passes: 1.0, then 1.8
CUT_FEED, CUT_PLUNGE = 450, 60
Z_SAFE, Z_CLEAR = 3.0, 15.0
Z_HOP, HOP_MAX = 1.0, 20.0         # short hops between isolation loops stay 1mm up
Z_APPROACH = 0.3                   # rapids stop this far above the copper

# ---- panel: 2 across x 3 up, 4mm between boards (the cut-out paths leave a 2mm web) ----
PANEL_COLS, PANEL_ROWS, PANEL_GAP = 2, 3, 4.0

X_DATA3, Y_DATA5 = 16.1, 7.85   # DATA3's run down past R2, DATA5's run under U1
W_5V, W_SIG = 1.2, 1.2   # track widths (v2: were 0.8 and 0.6, too thin to survive milling)


def cut_width() -> float:
    return EM_D


# ------------------------------------------------------------------ geometry in the component view
def gxy(col: float, row: float) -> tuple[float, float]:
    """Protoboard grid (col 0 = A, row 0 = 1) -> component-view mm."""
    return GRID_X0 + col * PITCH, BOARD_H - (GRID_Y0 + row * PITCH)


@dataclass
class Pad:
    ref: str            # e.g. "U1.14 VCC"
    net: str
    x: float            # hole centre, component view
    y: float
    w: float = 2.0      # copper across (x) and along (y); equal = round, else a stadium
    h: float = 2.0
    dy: float = 0.0     # copper centre offset from the hole (ovals reach inwards, away from the next row)
    hole: float = 1.0

    @property
    def xy(self) -> tuple[float, float]:
        return self.x, self.y

    def shape(self) -> Polygon:
        cx, cy = self.x, self.y + self.dy
        if abs(self.w - self.h) < 1e-9:
            return Point(cx, cy).buffer(self.w / 2, quad_segs=16)
        r = min(self.w, self.h) / 2
        if self.h > self.w:
            seg = LineString([(cx, cy - self.h / 2 + r), (cx, cy + self.h / 2 - r)])
        else:
            seg = LineString([(cx - self.w / 2 + r, cy), (cx + self.w / 2 - r, cy)])
        return seg.buffer(r, quad_segs=16)

    def ring(self) -> float:
        """Thinnest copper between the hole and the pad's edge."""
        sx, sy = self.w / 2, self.h / 2
        return min(sx, sy - abs(self.dy)) - self.hole / 2


PIN_W, PIN_L, PIN_IN = 1.5, 2.3, 0.4    # 2.54-pitch pins: 1.5 wide, 2.3 long, reaching 0.4 inwards

# Where the parts the 1mm rules moved now sit (component view, mm). The ESP32, U1 and Mini560 are on
# the protoboard grid (tools/gen_controller.py).
POS = {
    "R1.1": (44.5, 10.5), "R1.2": (54.66, 10.5),        # 33R lying, 10.16 pitch
    "R2.1": (16.2, 20.5), "R2.2": (13.66, 20.5),        # 10k standing, 2.54 pitch, below the Mini560's end
    "C1.+": (49.0, 3.81), "C1.-": (49.0, 6.35),         # 100uF, 2.54 pitch, on the 5V run (6.3 can clears R1)
    "C2.5V": (41.5, 3.81), "C2.GND": (41.5, 11.43),     # 0.1uF, 7.62 pitch (bend the leads), clear of U1's body
    "JD.DATA": (58.5, 10.5), "JD.GND": (63.58, 10.5),   # 5.08 screw terminal, wire entries to the bottom edge
    # v2 (5 Dec 2026): wire link, 6.0 pitch (a resistor-lead offcut), joining the GND pour by the Mini560 to
    # the pour under the ESP32, across DATA3. The 5V loop, DATA3 and U1's rows fence that pour in (it holds
    # U1.1, C1-, C2-, JD.GND and J2.14) and at 1mm rules no copper path in survives: v1 reached it only
    # through a 0.84mm strip by U1.14 (or the ESP32's own GND pins).
    "W1.a": (13.3, 24.2), "W1.b": (19.3, 24.2),
}
JUMPERS = [("W1.a", "W1.b")]           # wire links: copper on either end is joined


def pads() -> list[Pad]:
    out = []
    for header, names in (("J3", J3), ("J2", J2)):
        for i, name in enumerate(names, 1):
            if name == "GND":
                net = "GND"
            elif (header, i) == ("J3", 12):
                net = "DATA3"
            elif (header, i) == ("J2", 19):
                net = "5V"
            else:
                net = f"nc:{header}.{i}"
            x, y = gxy(*esp_hole(header, i))
            out.append(Pad(f"{header}.{i} {name}", net, x, y, PIN_W, PIN_L, -PIN_IN if header == "J3" else PIN_IN))
    u1_net = {1: "GND", 2: "DATA3", 3: "DATA5", 4: "GND", 5: "GND", 7: "GND", 9: "GND", 10: "GND",
              12: "GND", 13: "GND", 14: "5V"}
    for p, name in U1_PINS.items():
        x, y = gxy(*u1_hole(p))
        out.append(Pad(f"U1.{p} {name}", u1_net.get(p, f"nc:U1.{p}"), x, y, PIN_W, PIN_L, -PIN_IN if p <= 7 else PIN_IN))
    # Mini560 on its 90 degree header, both pins of each pair (electronics/README.md: C4+C5, C8+C9)
    for ref, net, row in (("M.OUT+a", "5V", 3), ("M.OUT+b", "5V", 4), ("M.OUT-a", "GND", 7), ("M.OUT-b", "GND", 8)):
        out.append(Pad(ref, net, *gxy(2, row)))
    nets = {"R1.1": "DATA5", "R1.2": "DATAOUT", "R2.1": "DATA3", "R2.2": "GND", "C1.+": "5V", "C1.-": "GND",
            "C2.5V": "5V", "C2.GND": "GND", "JD.DATA": "DATAOUT", "JD.GND": "GND", "W1.a": "GND", "W1.b": "GND"}
    for ref, (x, y) in POS.items():
        if ref.startswith("R2"):
            out.append(Pad(ref, nets[ref], x, y, PIN_W, PIN_L))          # pair along x: narrow in x
        elif ref.startswith("C1"):
            out.append(Pad(ref, nets[ref], x, y, PIN_L, PIN_W))          # pair along y: narrow in y
        elif ref.startswith("JD"):
            out.append(Pad(ref, nets[ref], x, y, 2.6, 2.6, hole=1.4))
        else:
            out.append(Pad(ref, nets[ref], x, y))
    return out


def pad(ref: str) -> Pad:
    return next(p for p in pads() if p.ref.split()[0] == ref)


def pc(ref: str) -> tuple[float, float]:
    """A pad's copper centre (where a track should end)."""
    p = pad(ref)
    return p.x, p.y + p.dy


# net -> [(width, [(x, y), ...]), ...], component view mm
TRACKS = {
    # v2 (5 Dec 2026): tracks 1.2 wide, so the right-hand run moved out to x 66.6 (clear of J3.19 and
    # JD.GND) and turns down at y 45.0 to keep 2.5 off the top-right fixing hole
    "5V": [(W_5V, [pc("M.OUT+a"), pc("M.OUT+b")]),
           # up from the Mini560, along the top edge, down the USB end to J2.19, then along the bottom to U1.14
           (W_5V, [pc("M.OUT+a"), (10.87, 45.0), (66.6, 45.0), (66.6, 6.5), (64.5, 3.81), pc("U1.14")]),
           (W_5V, [(66.6, pc("J2.19")[1]), pc("J2.19")])],
    # IO16: down under the ESP32, round its antenna end (past R2), along under J2 and down into U1.2 (1A)
    "DATA3": [(W_SIG, [pc("J3.12"), (pc("J3.12")[0], 34.5), (X_DATA3, 34.5), (X_DATA3, 13.57),
                       (pc("U1.2")[0], 13.57), pc("U1.2")]),
              (W_SIG, [(X_DATA3, pc("R2.1")[1]), pc("R2.1")])],
    # U1.3 (1Y) down between U1's rows and out past U1.1/U1.14 to R1
    "DATA5": [(W_SIG, [pc("U1.3"), (pc("U1.3")[0], Y_DATA5), (pc("R1.1")[0], Y_DATA5), pc("R1.1")])],
    "DATAOUT": [(W_SIG, [pc("R1.2"), pc("JD.DATA")])],
}

# Grooved into the pour, reading the right way from the copper side (CNC view), 1mm strokes, no
# closed shapes (they'd leave floating copper): "ANT ---->" pointing at the ESP32's antenna end.
LABEL_STROKES = [
    [(12, 23), (14, 28), (16, 23)],                       # A (no bar)
    [(18.5, 23), (18.5, 28), (22.5, 23), (22.5, 28)],     # N
    [(25, 28), (29.5, 28)], [(27.25, 28), (27.25, 23)],   # T
    [(33, 25.5), (47, 25.5)], [(44, 28), (47, 25.5), (44, 23)],   # arrow
]


def fix_holes() -> list[tuple[float, float]]:
    i = HOLE_IN
    return [(i, i), (BOARD_W - i, i), (i, BOARD_H - i), (BOARD_W - i, BOARD_H - i)]


def track_shapes(net: str):
    return unary_union([LineString(pts).buffer(w / 2, quad_segs=16) for w, pts in TRACKS.get(net, [])])


def nets_copper() -> dict:
    """Every net's pads + tracks, before the pour. Unused pads are nets of their own."""
    by_net: dict[str, list] = {}
    for p in pads():
        by_net.setdefault(p.net, []).append(p.shape())
    return {net: unary_union(shapes + [track_shapes(net)]) for net, shapes in by_net.items()}


def board_outline() -> Polygon:
    return box(0, 0, BOARD_W, BOARD_H)


def mirror(g):
    """Component view <-> CNC view of one board (copper face up). Its own inverse."""
    return affinity.scale(g, xfact=-1, yfact=1, origin=(BOARD_W / 2, 0))


def label_paths_cnc() -> list[list[tuple[float, float]]]:
    return [list(s) for s in LABEL_STROKES]


def thermals(nets: dict, raw) -> tuple[list, list]:
    """Thermal reliefs for the GND pads: (cutter centre lines, component view; [(pad ref, spoke count)]).
    The cutter runs round each GND pad half a cutter out, broken where a spoke crosses, and never
    within a cutter radius of any other pad or of signal copper."""
    pad_list = pads()
    signal = unary_union([g for n, g in nets.items() if n != "GND"])
    lines, report = [], []
    for p in pad_list:
        if p.net != "GND":
            continue
        shape = p.shape()
        others = unary_union([q.shape() for q in pad_list if q is not p])
        avoid = unary_union([others.buffer(R + 0.02, quad_segs=16), signal.buffer(R + 0.02, quad_segs=16)])
        cx, cy = p.x, p.y + p.dy
        reach = max(p.w, p.h) / 2 + EM_D + 0.8
        good = []
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            spoke = LineString([(cx, cy), (cx + dx * reach, cy + dy * reach)]).buffer(SPOKE_W / 2, cap_style=2)
            outside = spoke.difference(shape)
            # copper all the way along it (pour or merged pads), and not crossing another net's keep-out
            if outside.area > 0 and raw.intersection(outside).area > 0.98 * outside.area:
                good.append(((dx, dy), spoke))
        # prefer an opposite pair along the pad's long axis, then any pair, then one
        long_y = p.h >= p.w
        good.sort(key=lambda t: (t[0][1] == 0) if long_y else (t[0][0] == 0))
        pick = good[:1]
        for d, sp in good[1:]:
            if len(pick) < SPOKES and (d[0] == -pick[0][0][0] and d[1] == -pick[0][0][1]):
                pick.append((d, sp))
        for d, sp in good[1:]:
            if len(pick) < SPOKES and (d, sp) not in pick:
                pick.append((d, sp))
        report.append((p.ref, len(pick)))
        if not pick:
            continue                      # no room for a spoke: left joined to the pour
        ring = shape.buffer(R, quad_segs=16).exterior
        cut = ring.difference(unary_union([avoid] + [sp.buffer(R, quad_segs=16) for _, sp in pick]))
        for part in ([cut] if cut.geom_type == "LineString" else getattr(cut, "geoms", [])):
            if part.length > 0.05:
                lines.append(list(part.coords))
    return lines, report


def raw_pour(nets: dict):
    """Everything that isn't signal copper or within CLEAR of it, less the label: the pour before any
    thermal reliefs or clearing."""
    keepout = unary_union([g.buffer(CLEAR, quad_segs=16) for n, g in nets.items() if n != "GND"])
    raw = board_outline().difference(keepout)
    return raw.difference(mirror(unary_union([LineString(s).buffer(R, quad_segs=8) for s in label_paths_cnc()])))


def design() -> tuple[dict, list, list]:
    """(final copper per net in the component view, pour pieces narrower than MIN_CU that get cleared
    out, the GND pads' thermal-relief cutter lines)."""
    nets = nets_copper()
    raw = raw_pour(nets)
    therm, _ = thermals(nets, raw)
    if therm:
        raw = raw.difference(unary_union([LineString(t).buffer(R, quad_segs=16) for t in therm]))
    opened = raw.buffer(-SLIVER / 2, quad_segs=16).buffer(SLIVER / 2, quad_segs=16).intersection(raw)
    # thin bits of pour are cleared out, kept a cutter's radius off the GND pads
    protect = unary_union([p.shape() for p in pads() if p.net == "GND"]).buffer(R + 0.02, quad_segs=16)
    slivers = [g for g in components(raw.difference(opened).difference(protect)) if g.area > 0.02]
    pour = raw.difference(unary_union(slivers)) if slivers else raw
    gnd = unary_union([pour, nets["GND"]])
    gnd_pads = [p.shape() for p in pads() if p.net == "GND"]
    nets["GND"] = unary_union([g for g in components(gnd) if any(g.intersects(s) for s in gnd_pads)])
    return nets, slivers, therm


def copper() -> dict:
    return design()[0]


# ------------------------------------------------------------------ toolpaths (CNC frame of one board)
def ring_coords(g) -> list[list[tuple[float, float]]]:
    out = []
    for p in components(g):
        out.append(list(p.exterior.coords))
        out += [list(r.coords) for r in p.interiors]
    return out


def pocket_loops(region, keep) -> list[list[tuple[float, float]]]:
    """Cutter centre loops that clear `region` without touching `keep` (both component view): rings
    POCKET_STEP apart, from the outside in."""
    allowed = board_outline().buffer(3).difference(keep.buffer(R + 0.02, quad_segs=16))
    t = allowed.intersection(region.buffer(R - 0.02, quad_segs=16))
    loops = []
    while not t.is_empty and t.area > 1e-4:
        loops += ring_coords(t)
        t = t.buffer(-POCKET_STEP, quad_segs=16)
    return loops


def isolation_loops() -> list[list[tuple[float, float]]]:
    """One pass 0.5 out round every piece of signal copper (each net, each unused pad), the GND pads'
    thermal reliefs, and pocket passes clearing any pour too thin to keep; CNC view of one board."""
    nets, slivers, therm = design()
    loops = []
    for net, g in nets_copper().items():
        if net == "GND":
            continue
        for piece in components(g):
            loops += ring_coords(mirror(piece.buffer(R, quad_segs=16)).simplify(0.003))
    loops += [list(mirror(LineString(t)).simplify(0.003).coords) for t in therm]
    if slivers:
        keep = unary_union(list(nets.values()))
        for l in pocket_loops(unary_union(slivers), keep):
            loops.append(list(mirror(LineString(l)).simplify(0.003).coords))
    return loops


def drill_list() -> list[tuple[float, float, float]]:
    """(x, y, diameter) in the CNC view of one board."""
    out = [(BOARD_W - p.x, p.y, p.hole) for p in pads()]
    out += [(BOARD_W - x, y, FIX_HOLE_D) for x, y in fix_holes()]
    return out


def panel_offsets() -> list[tuple[str, float, float]]:
    out = []
    for r in range(PANEL_ROWS):
        for c in range(PANEL_COLS):
            out.append((chr(ord("A") + r * PANEL_COLS + c), c * (BOARD_W + PANEL_GAP), r * (BOARD_H + PANEL_GAP)))
    return out


def panel_size() -> tuple[float, float]:
    return (PANEL_COLS * BOARD_W + (PANEL_COLS - 1) * PANEL_GAP,
            PANEL_ROWS * BOARD_H + (PANEL_ROWS - 1) * PANEL_GAP)


# ------------------------------------------------------------------ G-code
def f(v: float) -> str:
    s = f"{v:.3f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


TOOL = f"{EM_D:g}MM FLAT 2-FLUTE CARBIDE END MILL"
DRILL = f"{DR_D:g}MM TWIST DRILL"
CUT_TOOL = f"{CUT_D:g}MM FLAT 2-FLUTE CARBIDE END MILL"


class G:
    def __init__(self, title: str, notes: list[str], spindle: bool = True, tool: str = TOOL, rpm: int = RPM):
        def c(t: str) -> str:            # no brackets inside a comment: LinuxCNC rejects nested ones
            return "(" + t.replace("(", "[").replace(")", "]") + ")"
        self.lines = ["%", c(title), c(f"TOOL: {tool}")] + [c(n) for n in notes] + [
            "(ZERO: X0 Y0 = PANEL BOTTOM-LEFT CORNER, Z0 = TOP OF THE COPPER)",
            "G21 G90 G17 G40 G94 G54",
            f"G00 Z{f(Z_CLEAR)}"]
        if spindle:
            self.lines += [f"S{rpm} M03", "G04 P3"]
        self.x = self.y = None
        self.z = Z_CLEAR

    def rapid_to(self, x: float, y: float, hop: float = Z_SAFE) -> None:
        """Up to `hop` (Z_HOP for a short move over the flat taped sheet, else Z_SAFE), then across."""
        if self.x is not None and math.dist((self.x, self.y), (x, y)) > HOP_MAX:
            hop = Z_SAFE
        if self.z < hop:
            self.lines.append(f"G00 Z{f(hop)}")
            self.z = hop
        self.lines.append(f"G00 X{f(x)} Y{f(y)}")
        self.x, self.y = x, y

    def plunge(self, z: float, feed: float) -> None:
        if z < 0 < self.z and self.z > Z_APPROACH:
            self.lines.append(f"G00 Z{f(Z_APPROACH)}")     # rapid to just above the copper, then feed
        self.lines.append(f"G01 Z{f(z)} F{f(feed)}")
        self.z = z

    def lift(self, z: float = Z_SAFE) -> None:
        self.lines.append(f"G00 Z{f(z)}")
        self.z = z

    def line_to(self, x: float, y: float, feed: float | None = None) -> None:
        self.lines.append(f"G01 X{f(x)} Y{f(y)}" + (f" F{f(feed)}" if feed else ""))
        self.x, self.y = x, y

    def end(self) -> str:
        self.lines += [f"G00 Z{f(Z_CLEAR)}", "M05", "G00 X0 Y0", "M30", "%"]
        return "\n".join(self.lines) + "\n"


def order_paths(paths, start=(0.0, 0.0)):
    """Nearest-neighbour order. Closed loops start at their vertex nearest the last point; open paths
    run from whichever end is nearer."""
    todo = [list(p) for p in paths]
    out, cur = [], start
    while todo:
        def cost(p):
            if p[0] == p[-1]:
                return min(math.dist(cur, q) for q in p[::max(1, len(p) // 24)])
            return min(math.dist(cur, p[0]), math.dist(cur, p[-1]))
        p = todo.pop(min(range(len(todo)), key=lambda i: cost(todo[i])))
        if p[0] == p[-1]:
            ring = p[:-1]
            k = min(range(len(ring)), key=lambda i: math.dist(cur, ring[i]))
            p = ring[k:] + ring[:k] + [ring[k]]
        elif math.dist(cur, p[-1]) < math.dist(cur, p[0]):
            p = p[::-1]
        out.append(p)
        cur = p[-1]
    return out


def cut_paths(g: G, paths, depth: float, feed: float, plunge: float) -> None:
    for path in order_paths(paths, (g.x or 0.0, g.y or 0.0)):
        g.rapid_to(*path[0], hop=Z_HOP)
        g.plunge(-depth, plunge)
        first = True
        for x, y in path[1:]:
            g.line_to(x, y, feed if first else None)
            first = False
        g.lift(Z_HOP)


def isolation_moves(g: G) -> None:
    loops, label = isolation_loops(), label_paths_cnc()
    for name, ox, oy in panel_offsets():
        g.lines.append(f"(BOARD {name}: ISOLATION + LABEL, Z-{f(ISO_DEPTH)})")
        cut_paths(g, [[(x + ox, y + oy) for x, y in l] for l in loops + label], ISO_DEPTH, ISO_FEED, ISO_PLUNGE)
    g.lift()


def helix(g: G, x: float, y: float, hole_d: float) -> None:
    """Helical bore: G02 full circles stepping down, then a flat circle at depth."""
    r = (hole_d - EM_D) / 2
    g.rapid_to(x + r, y)
    g.plunge(0.2, EM_PLUNGE * 2)
    z, step = 0.2, 0.3
    while z > -EM_DEPTH:
        z = max(z - step, -EM_DEPTH)
        g.lines.append(f"G02 X{f(x + r)} Y{f(y)} Z{f(z)} I{f(-r)} J0 F{f(EM_HELIX_FEED)}")
    g.lines.append(f"G02 X{f(x + r)} Y{f(y)} I{f(-r)} J0")
    g.lines.append(f"G01 X{f(x)} Y{f(y)}")
    g.z = z
    g.lift()


def board_holes(ox: float, oy: float, g: G, keep) -> list[tuple[float, float, float]]:
    """One board's holes that `keep(d)` picks, nearest-neighbour from where the tool is."""
    holes = [(x + ox, y + oy, d) for x, y, d in drill_list() if keep(d)]
    cur = (g.x if g.x is not None else ox, g.y if g.y is not None else oy)
    out = []
    while holes:
        i = min(range(len(holes)), key=lambda k: math.dist(cur, holes[k][:2]))
        out.append(holes.pop(i))
        cur = out[-1][:2]
    return out


def drill_moves(g: G) -> None:
    """Twist drill: every 1.0 hole, and a 1.0 pilot in the middle of each bigger one (the end mill
    then only opens them out). Pecks of DR_PECK, out above the copper after each to clear the chips."""
    for name, ox, oy in panel_offsets():
        g.lines.append(f"(BOARD {name}: HOLES, TWIST DRILL)")
        for x, y, _ in board_holes(ox, oy, g, lambda d: True):
            g.rapid_to(x, y, hop=Z_HOP)
            g.lines.append(f"G00 Z{f(Z_APPROACH)}")
            depth = 0.0
            while depth > -DR_DEPTH:
                if depth < 0:
                    g.lines.append(f"G00 Z{f(depth + 0.2)}")    # back down to just above the last peck
                depth = max(depth - DR_PECK, -DR_DEPTH)
                g.lines.append(f"G01 Z{f(depth)} F{f(DR_FEED)}")
                g.lines.append(f"G00 Z{f(Z_APPROACH)}")
            g.z = Z_APPROACH
    g.lift()


def bore_moves(g: G) -> None:
    """End mill: opens the drilled pilots out to JD's 1.4 and the fixing holes' 2.2, helically."""
    for name, ox, oy in panel_offsets():
        g.lines.append(f"(BOARD {name}: HOLES, OPENED OUT FROM THE PILOTS)")
        for x, y, d in board_holes(ox, oy, g, lambda d: d > DR_D + 0.05):
            helix(g, x, y, d)
    g.lift()


def outline_loop(ox: float, oy: float) -> list[tuple[float, float]]:
    """The cutter's centre round one board: outside the edge by its radius, corners stay square."""
    p = box(ox, oy, ox + BOARD_W, oy + BOARD_H).buffer(CUT_R, quad_segs=4)
    pts = list(p.exterior.coords)[:-1]
    # clockwise round the outside (board on the cutter's right: a climb cut with M03)
    if p.exterior.is_ccw:
        pts = pts[::-1]
    k = min(range(len(pts)), key=lambda i: math.dist(pts[i], (ox + BOARD_W / 2, oy - CUT_R)))
    pts = pts[k:] + pts[:k]
    return pts + [pts[0]]


def outline_moves(g: G) -> None:
    for name, ox, oy in panel_offsets():
        g.lines.append(f"(BOARD {name}: CUT OUT)")
        loop = outline_loop(ox, oy)
        g.rapid_to(*loop[0])
        g.plunge(0.2, CUT_PLUNGE * 4)
        z = 0.0
        while z > -EM_DEPTH:
            z = max(z - CUT_STEPDOWN, -EM_DEPTH)
            g.plunge(z, CUT_PLUNGE)
            first = True
            for x, y in loop[1:]:
                g.line_to(x, y, CUT_FEED if first else None)
                first = False
        g.lift()


NOTE_ISO = f"ISOLATION: ONE PASS ROUND EVERY COPPER AREA, Z-{f(ISO_DEPTH)}, F{ISO_FEED}"
NOTE_DRILL = (f"EVERY HOLE DRILLED 1.0 TO Z-{f(DR_DEPTH)} IN PECKS OF {f(DR_PECK)}, F{DR_FEED}: "
              f"THE 1.0 HOLES, AND PILOTS FOR JD 1.4 AND THE FIXING HOLES {f(FIX_HOLE_D)}")
NOTE_BORE = f"JD 1.4 AND FIXING {f(FIX_HOLE_D)} OPENED OUT FROM THE DRILLED PILOTS, HELICAL TO Z-{f(EM_DEPTH)}"
NOTE_CUT = f"CUT-OUT: OUTSIDE EACH 70 X 50 BOARD, {f(CUT_STEPDOWN)} PER PASS TO Z-{f(EM_DEPTH)}, F{CUT_FEED}, NO TABS"
TOUCH = "TOUCH OFF Z ON THE COPPER WITH THIS TOOL IN; X0 Y0 STAYS"


def gcode_isolation() -> str:
    g = G("STAIR TREE CONTROLLER PCB - 1 ISOLATION + LABEL, 6 BOARDS", [NOTE_ISO, "TOUCH OFF Z ON THE COPPER"])
    isolation_moves(g)
    return g.end()


def gcode_drill() -> str:
    g = G("STAIR TREE CONTROLLER PCB - 2 HOLES, 6 BOARDS, TWIST DRILL", [NOTE_DRILL, TOUCH], tool=DRILL, rpm=DR_RPM)
    drill_moves(g)
    return g.end()


def gcode_bore() -> str:
    g = G("STAIR TREE CONTROLLER PCB - 3 JD AND FIXING HOLES, 6 BOARDS", [NOTE_BORE, "AFTER 2: THE PILOTS MUST BE DRILLED", TOUCH])
    bore_moves(g)
    return g.end()


def gcode_outline() -> str:
    g = G("STAIR TREE CONTROLLER PCB - 4 CUT OUT, 6 BOARDS, 2MM END MILL", [NOTE_CUT, TOUCH], tool=CUT_TOOL)
    outline_moves(g)
    return g.end()


JOB = ("cam/1_isolation_1mm.nc", "cam/2_drill_1mm_twist.nc", "cam/3_bore_1mm.nc", "cam/4_outline_2mm.nc")


def gcode_job() -> dict[str, str]:
    """The job, one file per tool change, in the order they run."""
    return dict(zip(JOB, (gcode_isolation(), gcode_drill(), gcode_bore(), gcode_outline())))


def gcode_all() -> str:
    """The four job files back to back: what the checks re-read (not a file to run: Z is re-zeroed at each tool change)."""
    return "".join(gcode_job().values())


# ---- clearing the component side's copper (Rob's clad is double-sided): run LAST, one cut-out board
# at a time, component side up, with a 6mm end mill (Rob, 30 Nov 2026). Z0 on that board's top; X0 Y0
# at its bottom-left corner by eye: the face runs FACE_OVER past every edge, so sloppy placement and a
# few degrees of twist are still covered, and the cutter plunges in the air off the board.
FACE_D = 6.0
FACE_DEPTH = 0.12        # 35um copper + enough for a board that isn't dead flat
FACE_STEP = 4.5          # between raster lines (75% of the cutter)
FACE_FEED = 1200         # a 0.12 skim
FACE_PLUNGE = 300        # in the air, off the board
FACE_OVER = 10.0         # past the board's edges all round
FACE_TOOL = f"{FACE_D:g}MM FLAT END MILL"


def face_rect() -> tuple[float, float, float, float]:
    """The area faced: the board, FACE_OVER past it all round (X0 Y0 = its bottom-left corner)."""
    return -FACE_OVER, -FACE_OVER, BOARD_W + FACE_OVER, BOARD_H + FACE_OVER


def gcode_face() -> str:
    x0, y0, x1, y1 = face_rect()
    r = FACE_D / 2
    g = G("STAIR TREE CONTROLLER PCB - 5 CLEAR THE COMPONENT SIDE'S COPPER, ONE BOARD (RUN LAST)", [
        "DOUBLE-SIDED CLAD ONLY. AFTER THE CUT-OUT: ONE BOARD AT A TIME, COMPONENT SIDE UP, TAPED DOWN",
        f"ZERO: X0 Y0 = THE BOARD'S BOTTOM-LEFT CORNER, BY EYE, WITHIN {f(FACE_OVER - r)}MM; Z0 = TOP OF THAT BOARD",
        f"FACES {f(x1 - x0)} X {f(y1 - y0)}: THE BOARD + {f(FACE_OVER)} ALL ROUND, Z-{f(FACE_DEPTH)}, "
        f"LINES {f(FACE_STEP)} APART, F{FACE_FEED}"], tool=FACE_TOOL)
    g.lines[g.lines.index("(ZERO: X0 Y0 = PANEL BOTTOM-LEFT CORNER, Z0 = TOP OF THE COPPER)")] = "(ZERO FOR THIS FILE: SEE ABOVE)"
    ys, y, right = [], y0 + r, True
    while y < y1 - r + 1e-6:
        ys.append(y)
        y += FACE_STEP
    if ys[-1] < y1 - r - 1e-6:
        ys.append(y1 - r)                    # last line on the far edge
    # line ends run to the area's edge (the cutter a radius past it, in the air), so no scallops at the ends
    g.rapid_to(x0, ys[0])                   # off the board's corner, so the plunge is in the air
    g.plunge(-FACE_DEPTH, FACE_PLUNGE)
    for i, y in enumerate(ys):              # lines along the board's long side
        if i:
            g.line_to(g.x, y, FACE_FEED)
        g.line_to(x1 if right else x0, y, FACE_FEED if i == 0 else None)
        right = not right
    g.lift()
    return g.end()


def gcode_frame() -> str:
    w, h = panel_size()
    m = CUT_D  # the cut-out reaches 2mm past the panel
    g = G("STAIR TREE CONTROLLER PCB - 0 AIR FRAME (SPINDLE OFF)", [
        f"TRACES THE AREA THE JOB CUTS ({f(w + 2 * m)} X {f(h + 2 * m)}) 5MM ABOVE THE SHEET",
        "CHECK IT STAYS ON THE COPPER CLAD AND CLEAR OF THE TAPE EDGES"], spindle=False)
    g.rapid_to(-m, -m)
    g.lines.append("G00 Z5")
    g.z = 5
    for x, y in ((w + m, -m), (w + m, h + m), (-m, h + m), (-m, -m)):
        g.line_to(x, y, 2000)
    return g.end()


# ------------------------------------------------------------------ checks: simulate the G-code
MOVE = re.compile(r"([GXYZIJF])(-?\d+(?:\.\d+)?)")


def simulate(text: str, width: float, zmax: float = 0.0, zmin: float = -99.0):
    """Area cut by moves with the tool tip between zmin and zmax (below 0 = cutting), lines and arcs."""
    x = y = 0.0
    z = Z_CLEAR
    mode = 0
    paths = []
    cur: list[tuple[float, float]] = []

    def cutting(zz):
        return zmin <= zz < zmax

    for raw in text.splitlines():
        line = raw.split("(")[0].strip()
        if not line or line == "%":
            continue
        words = {}
        for k, v in MOVE.findall(line):
            if k == "G" and v in ("0", "00", "1", "01", "2", "02", "3", "03"):
                mode = int(v)
            elif k != "G":
                words[k] = float(v)
        nx, ny, nz = words.get("X", x), words.get("Y", y), words.get("Z", z)
        if mode in (2, 3) and ("I" in words or "J" in words):
            cx, cy = x + words.get("I", 0), y + words.get("J", 0)
            r = math.hypot(x - cx, y - cy)
            a0, a1 = math.atan2(y - cy, x - cx), math.atan2(ny - cy, nx - cx)
            if mode == 2:
                while a1 >= a0:
                    a1 -= 2 * math.pi
            else:
                while a1 <= a0:
                    a1 += 2 * math.pi
            n = max(8, int(abs(a1 - a0) / (math.pi / 32)))
            pts = [(cx + r * math.cos(a0 + (a1 - a0) * t / n), cy + r * math.sin(a0 + (a1 - a0) * t / n),
                    z + (nz - z) * t / n) for t in range(1, n + 1)]
        else:
            pts = [(nx, ny, nz)]
        for px, py, pz in pts:
            if cutting(pz) and cutting(z) and mode != 0:
                if not cur:
                    cur = [(x, y)]
                cur.append((px, py))
            else:
                if len(cur) > 1:
                    paths.append(cur)
                cur = []
                if cutting(pz) and mode != 0:          # plunge: a hole as big as the tool
                    paths.append([(px, py)])
            x, y, z = px, py, pz
    if len(cur) > 1:
        paths.append(cur)
    geoms = [LineString(p).buffer(width / 2, quad_segs=8) if len(p) > 1 else Point(p[0]).buffer(width / 2, quad_segs=8)
             for p in paths]
    return unary_union(geoms)


def face_check(text: str) -> str:
    """The 6mm face covers everything within FACE_OVER of the board (it's placed by eye)."""
    cut = simulate(text, FACE_D)
    need = box(0, 0, BOARD_W, BOARD_H).buffer(FACE_OVER, quad_segs=16)
    missed = need.difference(cut).area
    ok = missed < 1e-3
    return (f"- {'PASS' if ok else '**FAIL**'}: the component-side face clears everything within {f(FACE_OVER)}mm of a "
            f"{f(BOARD_W)} x {f(BOARD_H)} board ({missed:.4f}mm2 missed), so it can be placed by eye")


def components(g) -> list[Polygon]:
    """The polygons in any shapely result (Polygon, MultiPolygon or a mixed collection)."""
    if g.is_empty:
        return []
    if isinstance(g, Polygon):
        return [g]
    if not hasattr(g, "geoms"):
        return []                      # lines and points left by an intersection
    return [p for part in g.geoms for p in components(part)]


def join_by_jumpers(groups: list[set]) -> list[set]:
    """Merge groups (sets of pad refs) that a wire link joins."""
    groups = [set(g) for g in groups]
    for a, b in JUMPERS:
        ga = next((g for g in groups if a in g), None)
        gb = next((g for g in groups if b in g), None)
        if ga is not None and gb is not None and ga is not gb:
            ga |= gb
            groups.remove(gb)
    return groups


def checks(cu: dict, job: str, width: float = EM_D, iso_job: str | None = None) -> tuple[list[str], list[str]]:
    """Design rules on the drawn copper, then the copper the G-code actually leaves on board A."""
    out, fails = [], []

    def check(ok: bool, text: str) -> None:
        out.append(f"- {'PASS' if ok else '**FAIL**'}: {text}")
        if not ok:
            fails.append(text)

    pad_list = pads()
    raw = nets_copper()
    names = sorted(raw)
    worst = min((raw[a].distance(raw[b]), a, b) for i, a in enumerate(names) for b in names[i + 1:] if "GND" not in (a, b))
    check(worst[0] >= CLEAR - 0.005, f"drawn clearance between signal nets and unused pads {worst[0]:.3f}mm "
                                     f"(min {CLEAR}; closest {worst[1]} / {worst[2]})")
    gnd_gap = min(raw["GND"].distance(g) for n, g in raw.items() if n != "GND")
    check(gnd_gap >= CLEAR - 0.005, f"GND pads {gnd_gap:.3f}mm from any other net (min {CLEAR})")
    sig = unary_union([g for n, g in raw.items() if n != "GND"])
    keep = min(Point(*h).distance(sig) for h in fix_holes())
    check(keep >= INSERT_KEEP - 0.005, f"signal copper {keep:.2f}mm from the fixing hole centres "
                                       f"(min {INSERT_KEEP}: the brass inserts touch the copper side)")
    inside = all(board_outline().buffer(-0.5).contains(g) for n, g in raw.items() if n != "GND")
    check(inside, "signal copper at least 0.5mm in from the board edge")
    ring = min(p.ring() for p in pad_list)
    check(ring >= 0.24, f"smallest annular ring {ring:.2f}mm")
    gnd_parts = components(cu["GND"])
    gnd_groups = join_by_jumpers([{p.ref.split()[0] for p in pad_list if p.net == "GND" and g.intersects(p.shape())}
                                  for g in gnd_parts])
    links = f", joined by {', '.join(a.split('.')[0] for a, _ in JUMPERS)}" if len(gnd_parts) > 1 else ""
    check(len(gnd_groups) == 1, f"GND pour is {len(gnd_parts)} piece(s){links}, reaching all "
                                f"{sum(p.net == 'GND' for p in pad_list)} GND pads")

    ox, oy = panel_offsets()[0][1:]
    board_a = box(ox, oy, ox + BOARD_W, oy + BOARD_H)
    # the isolation part of the job (the helical bores pass through the same depths on their way down)
    iso_part = iso_job if iso_job is not None else job.split("(BOARD A: HOLES")[0]
    iso = simulate(iso_part, width, zmin=-ISO_DEPTH - 0.01)
    # moves deeper: holes (the 1mm tools) and the cut-out (the 2mm end mill, scaled with `width`)
    before_cut, cut_part = job.split("(BOARD A: CUT OUT)", 1) if "(BOARD A: CUT OUT)" in job else (job, "")
    holes = unary_union([simulate(before_cut, width, zmax=-ISO_DEPTH - 0.01),
                         simulate("(BOARD A: CUT OUT)" + cut_part, width * CUT_D / EM_D, zmax=-ISO_DEPTH - 0.01)])
    left = mirror(board_a.difference(iso).difference(holes))
    pieces = components(left)
    piece_nets: dict[int, set] = {}
    for p in pad_list:
        hit = [i for i, g in enumerate(pieces) if g.intersects(p.shape().buffer(-0.05))]
        for i in hit:
            piece_nets.setdefault(i, set()).add(p.net)
        if len(hit) != 1:
            check(False, f"{p.ref}: its pad is in {len(hit)} copper pieces after milling")
    shorts = [nets for nets in piece_nets.values() if len(nets) > 1]
    check(not shorts, "milled copper: no piece joins two nets" + (f" (shorts: {shorts})" if shorts else ""))
    piece_refs: dict[int, set] = {}
    for p in pad_list:
        for i, g in enumerate(pieces):
            if g.intersects(p.shape().buffer(-0.05)):
                piece_refs.setdefault(i, set()).add(p.ref.split()[0])
    net_of = {p.ref.split()[0]: p.net for p in pad_list}
    joined = join_by_jumpers(list(piece_refs.values()))
    for net in sorted({p.net for p in pad_list if not p.net.startswith("nc:")}):
        n = sum(1 for refs in joined if any(net_of[r] == net for r in refs))
        linked = net == "GND" and sum(1 for refs in piece_refs.values() if any(net_of[r] == net for r in refs)) > 1
        check(n == 1, f"milled copper: {net} is {('one piece' + (' with the wire link' if linked else '')) if n == 1 else f'{n} pieces'} "
                      f"({sum(p.net == net for p in pad_list)} pads)")
    floating = [round(g.area, 2) for i, g in enumerate(pieces) if i not in piece_nets and g.area > 0.05]
    check(not floating, f"milled copper: {len(floating)} floating scraps over 0.05mm2 {floating if floating else ''}")
    if abs(width - EM_D) < 1e-9:
        undrilled = mirror(board_a.difference(iso))
        op = undrilled.buffer(-(MIN_CU - 0.02) / 2, quad_segs=16).buffer((MIN_CU - 0.02) / 2, quad_segs=16)
        thin = [g for g in components(undrilled.difference(op)) if g.area > 0.05]
        where = ", ".join(f"{g.area:.2f}mm2 at ({g.representative_point().x:.1f}, {g.representative_point().y:.1f})"
                          for g in sorted(thin, key=lambda g: -g.area)[:6])
        check(not thin, f"milled copper: nothing narrower than {MIN_CU:g}mm ({len(thin)} thin bits over 0.05mm2"
                        + (f": {where}" if thin else "") + "; component view, before drilling)")
        _, therm_rep = thermals(raw, raw_pour(raw))
        few = [f"{r} {n}" for r, n in therm_rep if n < 1]
        check(not few, f"every GND pad has a thermal relief with at least one {SPOKE_W:g}mm spoke "
                       f"({len(therm_rep)} pads, {sum(n for _, n in therm_rep)} spokes)" + (f": none on {few}" if few else ""))
    nicked = mirror(iso).intersection(unary_union([g.buffer(-0.02) for n, g in raw.items()])).area
    check(nicked < 0.01, f"the isolation pass never cuts drawn pads or tracks ({nicked:.4f}mm2 overlap)")
    keep_ring = min(left.intersection(p.shape()).area / (p.shape().area - math.pi * (p.hole / 2) ** 2) for p in pad_list)
    check(keep_ring > 0.97, f"every pad keeps {keep_ring:.0%} or more of its copper after drilling")
    drilled = mirror(holes.intersection(board_a.buffer(-0.01)))
    bad = []
    for p in pad_list:
        hole = drilled.intersection(Point(*p.xy).buffer(p.hole / 2 + 0.3))
        dia = 2 * math.sqrt(hole.area / math.pi) if not hole.is_empty else 0
        if abs(dia - p.hole) > 0.06:
            bad.append(f"{p.ref} {dia:.2f}")
    check(not bad, f"every part hole drilled to size ({len(pad_list)} holes)" + (f": {bad}" if bad else ""))
    fixes = [2 * math.sqrt(drilled.intersection(Point(*h).buffer(FIX_HOLE_D)).area / math.pi) for h in fix_holes()]
    check(all(abs(d - FIX_HOLE_D) < 0.06 for d in fixes), f"fixing holes drilled at {', '.join(f'{d:.2f}' for d in fixes)} "
                                                          f"(want {FIX_HOLE_D}), centres {HOLE_IN} in from both edges")
    slot = holes.intersection(box(ox - 3, oy - 3, ox + BOARD_W + 3, oy + BOARD_H + 3))
    outer = [g for g in components(slot) if g.interiors]
    if outer:
        inner = Polygon(max(outer, key=lambda g: g.area).interiors[0]).bounds
        check(abs(inner[2] - inner[0] - BOARD_W) < 0.05 and abs(inner[3] - inner[1] - BOARD_H) < 0.05,
              f"board A cuts out at {inner[2] - inner[0]:.2f} x {inner[3] - inner[1]:.2f} (want {BOARD_W:g} x {BOARD_H:g})")
    else:
        check(False, "board A's cut-out isn't a closed loop")
    check(len(re.findall(r"\(BOARD [A-F]: CUT OUT\)", job)) == PANEL_COLS * PANEL_ROWS, f"{PANEL_COLS * PANEL_ROWS} boards in the job")
    return out, fails


# ------------------------------------------------------------------ drawings
def svg_path(g, **attrs) -> str:
    d = []
    for p in components(g):
        for ring in [p.exterior] + list(p.interiors):
            d.append("M" + " L".join(f"{x:.3f},{-y:.3f}" for x, y in ring.coords) + " Z")
    a = " ".join(f'{k.replace("_", "-")}="{v}"' for k, v in attrs.items())
    return f'<path d="{" ".join(d)}" fill-rule="evenodd" {a}/>'


def board_svg(cu: dict, component_side: bool, loops=None) -> str:
    pad_list = pads()
    m = 4
    parts = []
    if component_side:
        title = "Component side: parts go in here (copper faint, seen through the board)"
        tf = lambda g: g  # noqa: E731
    else:
        title = "Copper side, as milled (mirror image); blue = the 1mm cutter's centre line"
        tf = mirror
    parts.append(svg_path(board_outline(), fill="#2f5d3a" if not component_side else "#d9c99a", stroke="#222", stroke_width=0.2))
    for net, g in cu.items():
        parts.append(svg_path(tf(g), fill="#c8803a", opacity=0.35 if component_side else 1))
    if loops and not component_side:
        for l in loops:
            parts.append('<polyline points="' + " ".join(f"{x:.3f},{-y:.3f}" for x, y in l)
                         + '" fill="none" stroke="#0af" stroke-width="0.08"/>')
    for p in pad_list:
        x = p.x if component_side else BOARD_W - p.x
        parts.append(f'<circle cx="{x:.3f}" cy="{-p.y:.3f}" r="{p.hole / 2}" fill="#111"/>')
    for hx, hy in fix_holes():
        x = hx if component_side else BOARD_W - hx
        parts.append(f'<circle cx="{x:.3f}" cy="{-hy:.3f}" r="{FIX_HOLE_D / 2}" fill="#fff" stroke="#222" stroke-width="0.15"/>')
    if component_side:
        def rect(a, b, label, colour="#a33", pad_=1.5, where="above"):
            (x1, y1), (x2, y2) = a, b
            parts.append(f'<rect x="{min(x1, x2) - pad_:.2f}" y="{-max(y1, y2) - pad_:.2f}" width="{abs(x2 - x1) + 2 * pad_:.2f}" '
                         f'height="{abs(y2 - y1) + 2 * pad_:.2f}" rx="0.6" fill="none" stroke="{colour}" stroke-width="0.25"/>')
            tx, ty, anchor = (x1 + x2) / 2, -max(y1, y2) - pad_ - 0.6, "middle"
            if where == "right":
                tx, ty, anchor = max(x1, x2) + pad_ + 0.5, -(y1 + y2) / 2 + 0.6, "start"
            elif where == "left":
                tx, ty, anchor = min(x1, x2) - pad_ - 0.5, -(y1 + y2) / 2 + 0.6, "end"
            elif where == "inside":
                ty = -(y1 + y2) / 2 + 0.6
            elif where == "below":
                ty = -min(y1, y2) + pad_ + 1.8
            parts.append(f'<text x="{tx:.2f}" y="{ty:.2f}" font-size="1.7" text-anchor="{anchor}" fill="{colour}">{label}</text>')
        (ax, ay), (bx, by) = pad("J2.1").xy, pad("J3.19").xy
        parts.append(f'<rect x="{ax - 1:.2f}" y="{-by - 1.3:.2f}" width="48.3" height="27.94" fill="#3a6ea5" fill-opacity="0.10" '
                     f'stroke="#3a6ea5" stroke-width="0.25" stroke-dasharray="1 0.6"/>')
        parts.append(f'<text x="{(ax + bx) / 2:.2f}" y="{-(ay + by) / 2 - 3:.2f}" font-size="2.4" text-anchor="middle" fill="#3a6ea5">'
                     f'ESP32-DevKitC-32U: antenna end left, USB right</text>')
        rect(pad("U1.7").xy, pad("U1.14").xy, "U1 74AHCT125, notch right", "#222", 1.4, "inside")
        rect(pad("R1.1").xy, pad("R1.2").xy, "R1 33Ω")
        rect(pad("R2.2").xy, pad("R2.1").xy, "R2 10k", where="below")
        rect(pad("C1.-").xy, pad("C1.+").xy, "C1 100µF, + down", where="right")
        rect(pad("C2.5V").xy, pad("C2.GND").xy, "C2 0.1µF", pad_=1.2, where="below")
        rect(pad("JD.DATA").xy, pad("JD.GND").xy, "JD: DATA | GND", pad_=1.6)
        rect(pad("M.OUT+a").xy, pad("M.OUT-b").xy, "", pad_=1.3)
        rect(pad("W1.a").xy, pad("W1.b").xy, "W1 wire link", pad_=1.2, where="above")
        x, y = pad("M.OUT+b").x, (pad("M.OUT+b").y + pad("M.OUT-a").y) / 2
        parts.append(f'<text x="{x - 2.2:.2f}" y="{-y:.2f}" font-size="1.6" fill="#a33" text-anchor="middle" '
                     f'transform="rotate(-90 {x - 2.2:.2f} {-y:.2f})">Mini560 OUT − | +</text>')
    w, h = BOARD_W + 2 * m, BOARD_H + 2 * m + 6
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w * 10:.0f}" height="{h * 10:.0f}" '
            f'viewBox="{-m} {-BOARD_H - m - 6} {w} {h}" font-family="sans-serif">'
            f'<rect x="{-m}" y="{-BOARD_H - m - 6}" width="{w}" height="{h}" fill="#fff"/>'
            f'<text x="0" y="{-BOARD_H - 2.5}" font-size="2.2">{title}</text>' + "".join(parts) + "</svg>\n")


def panel_svg(cu: dict) -> str:
    w, h = panel_size()
    m = 6
    cnc_cu = mirror(unary_union(list(cu.values())))
    parts = []
    for name, ox, oy in panel_offsets():
        parts.append(svg_path(affinity.translate(board_outline(), ox, oy), fill="#2f5d3a"))
        parts.append(svg_path(affinity.translate(cnc_cu, ox, oy), fill="#c8803a"))
        for x, y, d in drill_list():
            parts.append(f'<circle cx="{x + ox:.2f}" cy="{-(y + oy):.2f}" r="{d / 2}" fill="#111"/>')
        parts.append(f'<text x="{ox + BOARD_W / 2:.1f}" y="{-(oy + 12):.1f}" font-size="9" text-anchor="middle" '
                     f'fill="#fff" fill-opacity="0.6">{name}</text>')
    parts.append(f'<circle cx="0" cy="0" r="1.6" fill="none" stroke="#e00" stroke-width="0.5"/>'
                 f'<text x="2" y="4.5" font-size="3.5" fill="#e00">X0 Y0</text>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{(w + 2 * m) * 4:.0f}" height="{(h + 2 * m + 8) * 4:.0f}" '
            f'viewBox="{-m} {-h - m} {w + 2 * m} {h + 2 * m + 8}" font-family="sans-serif">'
            f'<rect x="{-m}" y="{-h - m}" width="{w + 2 * m}" height="{h + 2 * m + 8}" fill="#fff"/>'
            + "".join(parts) +
            f'<text x="0" y="{m + 3}" font-size="3.5">Panel as it sits on the PrintNC, copper up: {w:g} x {h:g}mm '
            f'(cut-out reaches 1mm further all round)</text></svg>\n')


# ------------------------------------------------------------------ Gerber / Excellon (component view = top view)
def gerber(geom, layer: str) -> str:
    def c(v):
        return f"{round(v * 1e6):d}"
    lines = ["%FSLAX46Y46*%", "%MOMM*%", f"G04 Stair Tree controller, {layer}, tools/gen_pcb.py*", "%LPD*%", "G01*"]
    for p in sorted(components(geom), key=lambda q: -q.area):   # containers first: LPC holes must not clear islands
        for i, ring in enumerate([p.exterior] + list(p.interiors)):
            lines.append("%LPD*%" if i == 0 else "%LPC*%")
            pts = list(ring.coords)
            lines += ["G36*", f"X{c(pts[0][0])}Y{c(pts[0][1])}D02*"] + [f"X{c(x)}Y{c(y)}D01*" for x, y in pts[1:]] + ["G37*"]
        lines.append("%LPD*%")
    lines.append("M02*")
    return "\n".join(lines) + "\n"


def gerber_outline() -> str:
    lines = ["%FSLAX46Y46*%", "%MOMM*%", "%ADD10C,0.100*%", "D10*", "G01*", "X0Y0D02*",
             f"X{int(BOARD_W * 1e6)}Y0D01*", f"X{int(BOARD_W * 1e6)}Y{int(BOARD_H * 1e6)}D01*",
             f"X0Y{int(BOARD_H * 1e6)}D01*", "X0Y0D01*", "M02*"]
    return "\n".join(lines) + "\n"


def excellon() -> str:
    holes = [(p.xy, p.hole) for p in pads()] + [(h, FIX_HOLE_D) for h in fix_holes()]
    sizes = sorted({d for _, d in holes})
    lines = ["M48", "METRIC,TZ"] + [f"T{i + 1}C{d:.3f}" for i, d in enumerate(sizes)] + ["%", "G05"]
    for i, d in enumerate(sizes):
        lines.append(f"T{i + 1}")
        lines += [f"X{x:.3f}Y{y:.3f}" for (x, y), dd in holes if dd == d]
    lines.append("M30")
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ main
def stats(text: str) -> tuple[float, float]:
    """(cutting length mm, rough minutes) from the G-code."""
    x = y = z = 0.0
    feed, length, minutes = 1000.0, 0.0, 0.0
    for raw in text.splitlines():
        line = raw.split("(")[0]
        w = dict(MOVE.findall(line))
        if "F" in w:
            feed = float(w["F"])
        nx, ny, nz = float(w.get("X", x)), float(w.get("Y", y)), float(w.get("Z", z))
        d = math.dist((x, y, z), (nx, ny, nz))
        if re.search(r"\bG0?[23]\b", line):
            d = max(d, 2 * math.pi * math.hypot(float(w.get("I", 0)), float(w.get("J", 0))))
        if re.search(r"\bG0?0\b", line):
            minutes += d / 5000
        elif d:
            length += d
            minutes += d / feed
        x, y, z = nx, ny, nz
    return length, minutes


def write() -> tuple[list[str], list[str]]:
    cu = copper()
    files = {"cam/5_clear_component_copper_6mm.nc": gcode_face(), "cam/0_air_frame.nc": gcode_frame(), **gcode_job()}
    job = "".join(files[n] for n in JOB)
    report, fails = checks(cu, job)
    robust = [face_check(files["cam/5_clear_component_copper_6mm.nc"])]
    if robust[0].startswith("- **FAIL**"):
        fails.append(robust[0])
    for wd in (0.95, 1.05):
        _, f2 = checks(cu, job, wd)
        f2 = [x for x in f2 if x.startswith(("milled copper", "U1.", "J", "R", "C", "M.", "GND pour"))]   # nets only
        robust.append(f"- {'PASS' if not f2 else '**FAIL**'}: the same G-code with a {wd}mm cutter: "
                      + ("same nets, no shorts, no breaks" if not f2 else "; ".join(f2)))
        fails += f2
    files["gerber/tree-controller-B_Cu.gbr"] = gerber(unary_union(list(cu.values())), "bottom copper, seen from the top")
    files["gerber/tree-controller-Edge_Cuts.gbr"] = gerber_outline()
    files["gerber/tree-controller.drl"] = excellon()
    files["board-component-side.svg"] = board_svg(cu, True)
    files["board-copper-side.svg"] = board_svg(cu, False, isolation_loops() + label_paths_cnc())
    files["panel.svg"] = panel_svg(cu)
    times = []
    for name in JOB:
        length, minutes = stats(files[name])
        times.append(f"| {name.split('/')[-1]} | {length / 1000:.1f} m | ~{minutes:.0f} min |")
    length, minutes = stats(job)
    times.append(f"| 1 to 4 together | {length / 1000:.1f} m | ~{minutes:.0f} min, plus three tool changes |")
    length, minutes = stats(files["cam/5_clear_component_copper_6mm.nc"])
    times.append(f"| 5_clear_component_copper_6mm.nc | {length / 1000:.1f} m | ~{minutes:.0f} min a board, {PANEL_COLS * PANEL_ROWS} boards |")
    pw, ph = panel_size()
    files["checks.md"] = "\n".join([
        "# Tree controller PCB: checks", "",
        "Generated by tools/gen_pcb.py; don't edit. The first block checks the drawn copper; the rest re-reads "
        "cam/1 to 4 in order, works out the copper and holes they actually leave on board A, and compares that "
        "with the netlist.", "", f"One {EM_D:g}mm flat end mill (isolation one pass, {ISO_DEPTH}mm deep; JD and fixing "
        f"holes), a {DR_D:g}mm twist drill (the 1.0 holes and the pilots) and a {CUT_D:g}mm end mill (the cut-out).", ""]
        + report + robust + ["", f"Panel {pw:g} x {ph:g}mm ({PANEL_COLS} x {PANEL_ROWS} boards, {PANEL_GAP:g}mm apart); "
                             f"the cut-out reaches {CUT_D:g}mm past it all round.", "",
                             "| File | Cutting | Time (feeds only, rough) |", "|---|---|---|"] + times + [""])
    for stale in (OUT / "cam").glob("*.nc"):
        if f"cam/{stale.name}" not in files:
            stale.unlink()
    for name, text in files.items():
        path = OUT / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    return report + robust, fails


def main() -> None:
    report, fails = write()
    print("\n".join(report))
    if fails:
        raise SystemExit(f"gen_pcb: {len(fails)} check(s) failed")


if __name__ == "__main__":
    main()
