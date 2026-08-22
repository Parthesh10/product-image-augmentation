"""R1 — the variation set, and the promise that defaults changed nothing.

The most important test here is the dull one: a `Variation()` with no
arguments must place, scale and shadow exactly as the hardcoded constants did
before this module existed. That is what made it safe to slide underneath two
working graphs, and it is the thing a later tidy-up is most likely to break.
"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
import numpy as np
from PIL import Image
from imgaug.config import Graph
from imgaug.variations import Variation, make_set, GRAPH_DEFAULTS
from imgaug import stages


def test_defaults_match_the_constants_they_replaced():
    """The literals lifted out of stages._place and stages.compose."""
    flat = Variation().for_graph(Graph.FLAT_LAY)
    assert flat.margin == 0.10
    assert flat.centre_y == 0.50
    assert flat.shadow_opacity == 0.38
    assert flat.shadow_blur == 0.018

    decor = Variation().for_graph(Graph.DECOR)
    assert decor.hang_height == 0.62
    assert decor.centre_y == 0.34
    assert decor.shadow_opacity == 0.30


def _scene(size=(200, 150)):
    alpha = np.zeros((size[1], size[0]), np.float32)
    alpha[40:110, 50:150] = 1.0
    product = Image.new("RGB", size, (180, 40, 60))
    return alpha, product


def test_absent_variation_places_identically_to_an_explicit_default():
    """`_place(..., None)` and `_place(..., Variation())` must agree."""
    alpha, product = _scene()
    for graph in (Graph.FLAT_LAY, Graph.DECOR):
        a = stages._place(alpha, product, (400, 400), graph, None)
        b = stages._place(alpha, product, (400, 400), graph, Variation())
        assert a[0].size == b[0].size, f"{graph}: size drifted"
        assert a[2] == b[2] and a[3] == b[3], f"{graph}: offset drifted"


def test_absent_variation_composites_identically():
    alpha, product = _scene()
    bg = Image.new("RGB", (400, 400), (240, 232, 214))
    a, _ = stages.compose(bg, product, alpha, Graph.FLAT_LAY, (-0.25, -0.45), None)
    b, _ = stages.compose(bg, product, alpha, Graph.FLAT_LAY, (-0.25, -0.45), Variation())
    assert np.array_equal(np.asarray(a), np.asarray(b)), "default variation changed the composite"


def test_margin_actually_changes_the_size():
    alpha, product = _scene()
    tight = stages._place(alpha, product, (400, 400), Graph.FLAT_LAY, Variation(margin=0.03))
    loose = stages._place(alpha, product, (400, 400), Graph.FLAT_LAY, Variation(margin=0.22))
    assert tight[0].size[0] > loose[0].size[0], "a smaller margin should render the product larger"


def test_shadow_opacity_changes_the_composite():
    alpha, product = _scene()
    bg = Image.new("RGB", (400, 400), (240, 232, 214))
    light, _ = stages.compose(bg, product, alpha, Graph.FLAT_LAY, (-0.25, -0.45), Variation(shadow_opacity=0.10))
    dark, _ = stages.compose(bg, product, alpha, Graph.FLAT_LAY, (-0.25, -0.45), Variation(shadow_opacity=0.55))
    assert np.asarray(light, np.float32).mean() > np.asarray(dark, np.float32).mean(), \
        "a heavier shadow should darken the frame"


def test_set_starts_with_the_job_as_configured():
    """The operator must be able to pick 'what I would have got' without a
    special case for it."""
    s = make_set(Graph.FLAT_LAY, ["ivory_studio", "teak_doorway", "marigold_cloth"], 4)
    assert len(s) == 4
    assert s[0].name == "as configured"
    assert s[0].backdrop is None and s[0].seed == 0


def test_set_members_are_actually_different():
    """Four near-identical candidates are worse than one."""
    s = make_set(Graph.FLAT_LAY, ["ivory_studio", "teak_doorway", "marigold_cloth"], 4)
    fingerprints = {(v.backdrop, v.seed, v.margin, v.shadow_opacity) for v in s}
    assert len(fingerprints) == 4, f"variation set collapsed: {fingerprints}"


def test_set_of_one_is_just_the_base():
    s = make_set(Graph.DECOR, ["teak_doorway"], 1)
    assert len(s) == 1 and s[0].name == "as configured"


def test_decor_varies_hang_height_and_flatlay_varies_margin():
    decor = make_set(Graph.DECOR, ["teak_doorway", "ivory_studio"], 3)
    flat = make_set(Graph.FLAT_LAY, ["teak_doorway", "ivory_studio"], 3)
    assert any(v.hang_height is not None for v in decor[1:]), "decor should move the hang height"
    assert any(v.margin is not None for v in flat[1:]), "flat-lay should move the margin"


def test_values_stay_inside_sane_bounds():
    s = make_set(Graph.FLAT_LAY, ["a", "b"], 7)
    for v in s[1:]:
        assert 0.03 <= v.margin <= 0.24, f"margin escaped: {v.margin}"
        assert 0.10 <= v.shadow_opacity <= 0.55, f"shadow escaped: {v.shadow_opacity}"


def test_empty_backdrop_pool_does_not_crash():
    s = make_set(Graph.FLAT_LAY, [], 3)
    assert len(s) == 3


def test_zero_is_refused():
    try:
        make_set(Graph.FLAT_LAY, ["a"], 0)
    except ValueError:
        return
    raise AssertionError("a variation set of zero should be refused")


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print("pass", fn.__name__)
    print(f"all {len(fns)} variation tests pass")
