"""Candidate generation — §E.1(4).

Runs the real pipeline, but supplies the alpha rather than matting for it, so
the tests stay fast and need no backend. `alpha_override` exists for FR-2.5;
it earns its keep twice here.
"""
import sys, pathlib, tempfile, shutil
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
import numpy as np
from PIL import Image
from imgaug import candidates, library
from imgaug.config import JobConfig, Graph, MaterialClass
from imgaug.variations import Variation


def _fixture():
    """A photograph big enough to clear the 512px floor, and a matte for it."""
    tmp = pathlib.Path(tempfile.mkdtemp())
    library.LIBRARY = tmp

    w = h = 640
    arr = np.full((h, w, 3), 235, np.uint8)
    arr[180:460, 180:460] = (170, 40, 60)
    photo = tmp / "photo.png"
    Image.fromarray(arr, "RGB").save(photo)

    a = np.zeros((h, w), np.float32)
    a[180:460, 180:460] = 1.0
    alpha = tmp / "alpha.png"
    Image.fromarray((a * 255).astype(np.uint8), "L").save(alpha)

    cfg = JobConfig(
        graph=Graph.FLAT_LAY, material=MaterialClass.SILK_THREAD,
        background="ivory_studio", presets=["square"],
        restore=False, alpha_override=alpha, colourways=[],
    )
    return tmp, photo, cfg


def test_generates_the_requested_number_and_writes_files():
    tmp, photo, cfg = _fixture()
    try:
        out = candidates.generate(photo, cfg, "local_cpu", sha="a" * 64, n=3)
        assert len(out) == 3, f"asked for 3, got {len(out)}"
        for c in out:
            assert c.error is None, f"{c.run_id} failed: {c.error}"
            assert c.exports, f"{c.run_id} produced no images"
            assert all(p.exists() for p in c.exports)
            assert c.run_id in str(c.exports[0]), "renders must land in their own run folder"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_candidates_actually_differ():
    """The whole point of R1. Byte-identical candidates are the bug."""
    tmp, photo, cfg = _fixture()
    try:
        out = candidates.generate(photo, cfg, "local_cpu", sha="b" * 64, n=3)
        digests = {p.read_bytes() for c in out for p in c.exports}
        assert len(digests) == 3, "variation set produced identical images"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_first_candidate_is_the_job_as_configured():
    tmp, photo, cfg = _fixture()
    try:
        out = candidates.generate(photo, cfg, "local_cpu", sha="c" * 64, n=2)
        assert out[0].variation.name == "as configured"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_a_source_below_the_floor_reports_why_and_stops():
    """A 200px source fails identically for every variation, so rendering the
    rest would waste the operator's time and tell them nothing new."""
    tmp, photo, cfg = _fixture()
    try:
        tiny = tmp / "tiny.png"
        Image.new("RGB", (200, 200), (200, 200, 200)).save(tiny)
        out = candidates.generate(tiny, cfg, "local_cpu", sha="d" * 64, n=4)
        assert len(out) == 1, "should stop after the first identical failure"
        assert out[0].error and "512" in out[0].error
        assert "could not render" in out[0].label
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_clear_removes_the_staging_folder():
    tmp, photo, cfg = _fixture()
    try:
        candidates.generate(photo, cfg, "local_cpu", sha="e" * 64, n=1)
        d = candidates.candidates_dir("e" * 64)
        assert d.exists()
        candidates.clear("e" * 64)
        assert not d.exists()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_regenerating_replaces_rather_than_accumulates():
    tmp, photo, cfg = _fixture()
    try:
        candidates.generate(photo, cfg, "local_cpu", sha="f" * 64, n=1)
        candidates.generate(photo, cfg, "local_cpu", sha="f" * 64, n=1)
        runs = list((candidates.candidates_dir("f" * 64)).glob("run-*"))
        assert len(runs) == 1, f"stale runs piled up: {runs}"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print("pass", fn.__name__)
    print(f"all {len(fns)} candidate tests pass")
