import math

import pytest

from tools.tree_layout import GROUP_ORDER, Params, build_layout, dumps, load_blank


@pytest.fixture(scope="module")
def layout():
    return build_layout(load_blank())


def dist_to_segment(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy)))
    return math.dist(p, (a[0] + dx * t, a[1] + dy * t))


def test_node_count(layout):
    assert layout["node_count"] == 92
    assert [n["n"] for n in layout["nodes"]] == list(range(1, 93))


def test_groups_match_brief(layout):
    assert layout["groups"] == {
        "outline": [1, 59], "mouth_wide": [60, 68], "mouth_small": [69, 73],
        "lip": [74, 80], "eye_left": [81, 86], "eye_right": [87, 92],
    }
    assert list(layout["groups"]) == list(GROUP_ORDER)


def test_min_spacing(layout):
    pts = [(n["x"], n["y"]) for n in layout["nodes"]]
    closest = min(math.dist(a, b) for i, a in enumerate(pts) for b in pts[i + 1:])
    assert closest >= 24.0


def test_edge_clearance(layout):
    poly = layout["blank"]["polygon"]
    for n in layout["nodes"]:
        d = min(dist_to_segment((n["x"], n["y"]), a, b) for a, b in zip(poly, poly[1:] + poly[:1]))
        assert d >= 16.0, n


def test_outline_starts_base_right(layout):
    """Wired from the back, so node 1 is at the base-right as you face the tree (Rob, 9 Dec 2026)."""
    first = layout["nodes"][0]
    w, h = layout["blank"]["width"], layout["blank"]["height"]
    assert first["x"] > w * 0.8 and first["y"] > h * 0.9


def test_eyes_as_wired(layout):
    """Tree 10's marker test, 9 Dec 2026: 81 top of the viewer's left eye, 82 its upper-left, 85 lower-right."""
    nd = {n["n"]: n for n in layout["nodes"]}
    w = layout["blank"]["width"]
    assert nd[81]["x"] < w / 2 and nd[87]["x"] > w / 2
    assert nd[82]["x"] < nd[81]["x"] and nd[82]["y"] < nd[85]["y"] and nd[85]["x"] > nd[81]["x"]


def test_wired_order_keeps_every_hole(layout):
    """Renumbering for the wiring never moves a hole: every node has a mirror partner."""
    pts = [(n["x"], n["y"]) for n in layout["nodes"]]
    cx = layout["blank"]["width"] / 2
    assert all(min(math.dist((2 * cx - x, y), q) for q in pts) < 0.5 for x, y in pts)


def test_clear_of_existing_holes(layout):
    p = layout["params"]
    for hole in layout["blank"]["existing_holes"]:
        for n in layout["nodes"]:
            assert hole["depth"] < layout["blank"]["thickness"] - p["front_counterbore_depth"]
            wall =math.dist((n["x"], n["y"]), (hole["x"], hole["y"])) - p["clearance_dia"] / 2 - hole["dia"] / 2
            assert wall >= p["hole_wall"] - 0.1, (hole["name"], n)


def test_symmetric_blank_gives_symmetric_outline(layout):
    w = layout["blank"]["width"]
    xs = sorted(round(n["x"], 0) for n in layout["nodes"])
    mirrored = sorted(round(w - n["x"], 0) for n in layout["nodes"])
    assert max(abs(a - b) for a, b in zip(xs, mirrored)) <= 1.0


def test_deterministic():
    assert dumps(build_layout(load_blank())) == dumps(build_layout(load_blank()))


def test_concave_blank_rejected():
    blank = {"polygon": [(0, 0), (100, 0), (50, 20), (100, 100), (0, 100)], "corners": [True] * 5}
    with pytest.raises(ValueError):
        build_layout(blank, Params())
