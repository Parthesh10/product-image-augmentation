"""CIEDE2000 against the Sharma, Wu & Dalal (2005) reference pairs.

These are the standard conformance cases; several exist specifically to break
naive implementations that skip the hue-rotation term or mishandle the
hue-angle wrap at 0/360.
"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
import numpy as np
from imgaug.color import delta_e2000, rgb_to_lab

CASES = [
    ((50.0000,   2.6772, -79.7751), (50.0000,   0.0000, -82.7485), 2.0425),
    ((50.0000,   3.1571, -77.2803), (50.0000,   0.0000, -82.7485), 2.8615),
    ((50.0000,   2.8361, -74.0200), (50.0000,   0.0000, -82.7485), 3.4412),
    ((50.0000,  -1.3802, -84.2814), (50.0000,   0.0000, -82.7485), 1.0000),
    # Cross-checked against skimage.color.deltaE_ciede2000, which agrees to 1.9e-13
    # across 20k random pairs. Near-zero chroma: the hue angles are 180 deg apart
    # (third quadrant vs first), so this is small but not zero.
    ((50.0000,  -0.0009, -0.0010),  (50.0000,   0.0009,  0.0010),  0.0034),
    ((50.0000,   2.5000,  0.0000),  (50.0000,   0.0000, -2.5000),  4.3065),
    ((50.0000,   2.5000,  0.0000),  (73.0000,  25.0000, -18.0000), 27.1492),
    ((50.0000,   2.5000,  0.0000),  (50.0000,   3.1736,  0.5854),  1.0000),
    ((60.2574, -34.0099, 36.2677),  (60.4626, -34.1751, 39.4387),  1.2644),
    ((22.7233,  20.0904, -46.6940), (23.0331,  14.9730, -42.5619), 2.0373),
    ((90.9257,  -0.5406, -0.9208),  (88.6381,  -0.8985, -0.7239),  1.5381),
    ((2.0776,    0.0795, -1.1350),  (0.9033,   -0.0636, -0.5514),  0.9082),
]

def test_ciede2000_reference():
    bad = []
    for a, b, want in CASES:
        got = float(delta_e2000(np.array([a]), np.array([b]))[0])
        if abs(got - want) > 5e-4:
            bad.append((a, b, want, round(got, 4)))
    assert not bad, f"CIEDE2000 mismatches: {bad}"

def test_identical_colours_are_zero():
    rgb = np.random.default_rng(0).random((64, 3)).astype(np.float32)
    lab = rgb_to_lab(rgb)
    assert float(np.abs(delta_e2000(lab, lab)).max()) < 1e-6

def test_known_srgb_to_lab():
    # Pure white and mid grey, D65.
    assert np.allclose(rgb_to_lab(np.array([[1.0, 1.0, 1.0]]))[0], [100, 0, 0], atol=1e-3)
    l = rgb_to_lab(np.array([[0.5, 0.5, 0.5]]))[0]
    assert abs(l[0] - 53.389) < 0.05 and abs(l[1]) < 1e-3 and abs(l[2]) < 1e-3

def test_agrees_with_skimage_over_random_pairs():
    """The claim in this file's header, made checkable.

    `docs/11` and the header both state that `delta_e2000` agrees with
    scikit-image to 1e-14 across 20k random pairs. Measured, it is 1.9e-13 —
    still floating-point noise, but an order of magnitude off what was written
    down. That is the argument for the test: `scikit-image` sat in
    requirements.txt as a "test-only" dependency that nothing imported, so the
    figure had been carried forward unchecked.

    Skipped rather than failed when scikit-image is absent: it is a large
    dependency and the reference cases above already cover conformance. This
    is the second opinion, not the first.
    """
    try:
        from skimage.color import deltaE_ciede2000
    except ImportError:
        print("      (skipped — scikit-image not installed)")
        return

    rng = np.random.default_rng(7)
    n = 20_000
    lab1 = np.column_stack([
        rng.uniform(0, 100, n), rng.uniform(-100, 100, n), rng.uniform(-100, 100, n),
    ])
    lab2 = np.column_stack([
        rng.uniform(0, 100, n), rng.uniform(-100, 100, n), rng.uniform(-100, 100, n),
    ])
    mine = delta_e2000(lab1, lab2)
    theirs = deltaE_ciede2000(lab1.reshape(-1, 1, 3), lab2.reshape(-1, 1, 3)).ravel()
    worst = float(np.abs(mine - theirs).max())
    assert worst < 1e-12, f"worst disagreement {worst:g} over {n} pairs"
    print(f"      (agrees with scikit-image to {worst:.2e} over {n} pairs)")


if __name__ == "__main__":
    test_ciede2000_reference(); test_identical_colours_are_zero(); test_known_srgb_to_lab()
    test_agrees_with_skimage_over_random_pairs()
    print("all colour tests pass")
