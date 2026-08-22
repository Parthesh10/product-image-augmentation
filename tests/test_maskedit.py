"""FR-2.5 manual mask correction, and the alpha cache it rides on.

The properties worth pinning are the ones whose failure would be quiet. A
brush that erases slightly too much shows up immediately; a cache that hands
back a stale matte, or that silently discards a correction on the next
automatic run, does not show up until an export is already wrong.
"""
import sys, pathlib, tempfile
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
import numpy as np
from PIL import Image
from imgaug import alphacache, maskedit as me

H = W = 64


def _alpha():
    a = np.zeros((H, W), np.float32)
    a[20:40, 20:40] = 1.0
    return a


def _layer(colour, box):
    y0, y1, x0, x1 = box
    L = np.zeros((H, W, 4), np.uint8)
    L[y0:y1, x0:x1, :3] = colour
    L[y0:y1, x0:x1, 3] = 255
    return L


def test_add_fills_without_damaging_existing_matte():
    out = me.apply_edit(_alpha(), [_layer(me.ADD_RGB, (25, 35, 40, 50))], feather_px=0)
    assert out[30, 45] > 0.99, "green stroke did not add to the matte"
    assert out[30, 30] > 0.99, "green stroke damaged matte it painted over"


def test_erase_clears_only_where_painted():
    out = me.apply_edit(_alpha(), [_layer(me.ERASE_RGB, (20, 40, 20, 30))], feather_px=0)
    assert out[30, 25] < 0.01, "red stroke did not erase"
    assert out[30, 35] > 0.99, "red stroke reached past its bounds"


def test_erase_wins_over_add_when_they_overlap():
    """Scrubbing back over a mistake must undo it, whatever the stroke order."""
    out = me.apply_edit(
        _alpha(),
        [_layer(me.ADD_RGB, (25, 35, 40, 50)), _layer(me.ERASE_RGB, (25, 35, 44, 50))],
        feather_px=0,
    )
    assert out[30, 46] < 0.01, "erase did not win over add"
    assert out[30, 41] > 0.99, "non-overlapped part of the add was lost"


def test_strokes_are_feathered_not_stamped():
    """FR-2.2 — the matte has genuine soft edges, and a correction must too."""
    out = me.apply_edit(_alpha(), [_layer(me.ADD_RGB, (25, 35, 40, 50))], feather_px=1.5)
    partial = int(((out > 0.02) & (out < 0.98)).sum())
    assert partial > 0, "feathered brush produced a hard binary stamp"
    hard = me.apply_edit(_alpha(), [_layer(me.ADD_RGB, (25, 35, 40, 50))], feather_px=0)
    assert int(((hard > 0.02) & (hard < 0.98)).sum()) == 0, "feather_px=0 should be hard"


def test_untouched_alpha_survives_a_no_op_edit():
    a = _alpha()
    assert np.array_equal(me.apply_edit(a, None), a)
    assert np.array_equal(me.apply_edit(a, [np.zeros((H, W, 4), np.uint8)], feather_px=0), a)


def test_mismatched_layer_is_rejected_loudly():
    try:
        me.apply_edit(_alpha(), [np.zeros((8, 8, 4), np.uint8)])
    except ValueError:
        return
    raise AssertionError("a layer of the wrong size must not be applied silently")


def test_summary_is_terminal_safe():
    """It gets printed to a Windows console, which is cp1252, not UTF-8."""
    s = me.edit_summary(_alpha(), me.apply_edit(_alpha(), [_layer(me.ADD_RGB, (25, 35, 40, 50))]))
    s.encode("cp1252")


def test_nan_alpha_becomes_zero_not_garbage():
    """BiRefNet fp16 on Turing returns all-NaN. numpy's NaN->uint8 is undefined;
    this must be 0 deliberately rather than by accident (doc 11 §11.1)."""
    a = np.full((4, 4), np.nan, np.float32)
    assert int(alphacache.to_u8(a).max()) == 0


def test_cache_round_trip_and_corrected_precedence():
    tmp = pathlib.Path(tempfile.mkdtemp())
    orig, alphacache.CACHE_DIR = alphacache.CACHE_DIR, tmp
    try:
        key = "k" * 32
        auto = np.full((8, 8), 0.25, np.float32)
        alphacache.store(key, auto)
        got, corrected = alphacache.load(key)
        assert not corrected and abs(float(got.mean()) - 0.25) < 0.01

        fixed = np.full((8, 8), 0.75, np.float32)
        alphacache.store(key, fixed, corrected=True)
        got, corrected = alphacache.load(key)
        assert corrected and abs(float(got.mean()) - 0.75) < 0.01, "correction did not win"

        # The critical one: a later automatic run must not discard the fix.
        alphacache.store(key, np.zeros((8, 8), np.float32))
        got, corrected = alphacache.load(key)
        assert corrected and abs(float(got.mean()) - 0.75) < 0.01, "automatic run clobbered a correction"
    finally:
        alphacache.CACHE_DIR = orig


def test_key_follows_pixels_not_filename():
    img = Image.fromarray(np.full((16, 16, 3), 128, np.uint8), "RGB")
    same = Image.fromarray(np.full((16, 16, 3), 128, np.uint8), "RGB")
    other = Image.fromarray(np.full((16, 16, 3), 129, np.uint8), "RGB")
    k = alphacache.source_key(img, "local_cpu", 1024)
    assert k == alphacache.source_key(same, "local_cpu", 1024), "identical pixels must share a key"
    assert k != alphacache.source_key(other, "local_cpu", 1024), "different pixels must not"
    assert k != alphacache.source_key(img, "modal", 1024), "backend must be part of the key"
    assert k != alphacache.source_key(img, "local_cpu", 512), "infer size must be part of the key"


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print("pass", fn.__name__)
    print(f"all {len(fns)} mask-correction tests pass")
