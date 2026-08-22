"""The procedural backdrop library (FR-3).

Pins the count FR-3.2 asks for, and the properties that make a preset usable
rather than merely present: it renders, it belongs to a graph, it is
deterministic, and it is not so dark that `relight` can afford almost none of
the correction it wants.
"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
import numpy as np
from imgaug import backgrounds as bg

SIZE = (200, 160)


def test_fr_3_2_minimum_preset_count():
    """FR-3.2: 'Minimum 12 presets at Phase 1.'"""
    assert len(bg.PRESETS) >= 12, f"only {len(bg.PRESETS)} presets; FR-3.2 asks for 12"


def test_every_preset_belongs_to_a_graph():
    """A preset no graph offers is invisible in the UI and dead in the CLI."""
    for name, p in bg.PRESETS.items():
        assert p.graphs, f"{name} is assigned to no graph"
        for g in p.graphs:
            assert g in {"flat_lay", "decor", "bangle_stack"}, f"{name}: unknown graph {g}"


def test_both_live_graphs_have_a_real_choice():
    """One backdrop is not a library, and R1's variation set needs somewhere
    to go — a set of four with two backdrops repeats itself."""
    for graph in ("flat_lay", "decor"):
        assert len(bg.presets_for(graph)) >= 4, f"{graph} has too few backdrops"


def test_every_preset_renders():
    for name in bg.PRESETS:
        im = bg.render(name, SIZE)
        assert im.size == SIZE, f"{name} rendered at {im.size}"
        a = np.asarray(im, dtype=np.float32)
        assert not np.isnan(a).any(), f"{name} produced NaN"
        assert a.std() > 0.5, f"{name} is a flat fill — the falloff did nothing"


def test_render_is_deterministic():
    """A catalogue should look like a catalogue, not like 37 different rooms."""
    for name in list(bg.PRESETS)[:6]:
        a = np.asarray(bg.render(name, SIZE, seed=5))
        b = np.asarray(bg.render(name, SIZE, seed=5))
        assert np.array_equal(a, b), f"{name} is not deterministic for a fixed seed"


def test_seed_changes_the_grain_but_not_the_colour():
    """R1 varies the seed. It must produce a different image without turning
    the backdrop into a different backdrop."""
    a = np.asarray(bg.render("ivory_studio", SIZE, seed=1), dtype=np.float32)
    b = np.asarray(bg.render("ivory_studio", SIZE, seed=2), dtype=np.float32)
    assert not np.array_equal(a, b), "the seed did nothing"
    assert abs(a.mean() - b.mean()) < 2.0, "the seed shifted the overall colour"


def test_no_preset_is_so_dark_that_relight_cannot_work():
    """`relight` solves its strength against the delta-E budget, so a very dark
    backdrop buys almost no correction. Presets are allowed to be dark — but
    the floor stops one being added that is dark by accident."""
    for name in bg.PRESETS:
        lum = bg.key_luminance(name)
        assert 0.02 <= lum <= 0.95, f"{name} key luminance {lum:.3f} is out of range"


def test_the_registers_are_actually_covered():
    """FR-3.2 asks for a spread across registers, not twelve creams. Checked as
    a spread of luminance, which is the part a machine can see."""
    lums = sorted(bg.key_luminance(n) for n in bg.presets_for("flat_lay"))
    assert lums[-1] - lums[0] > 0.35, f"flat-lay backdrops are all alike: {lums}"


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print("pass", fn.__name__)
    print(f"all {len(fns)} backdrop tests pass")
