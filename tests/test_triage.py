"""The triage contact sheet.

Small surface, but two properties matter enough to pin. The sheet must be
genuinely self-contained, because it carries thumbnails of photographs that
must never be published and a page referencing them by path would leak them
the moment it was shared. And the resolution bands must match the thresholds
the pipeline actually enforces, or the sheet tells the operator one thing
while `ingest` does another.
"""
import sys, pathlib, tempfile, shutil
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
import numpy as np
from PIL import Image
from imgaug import library as lib, triage
from imgaug.config import THRESHOLDS


def _sandbox():
    tmp = pathlib.Path(tempfile.mkdtemp())
    lib.LIBRARY, lib.INCOMING = tmp, tmp / "incoming"
    lib.APPROVED, lib.INDEX = tmp / "approved", tmp / "index.json"
    lib.ensure_dirs()
    src = tmp / "src"
    src.mkdir()
    # One clearly usable, one under the floor, one in the warning band.
    for name, size in [
        ("big.png", (1600, 1200)),
        ("tiny.png", (400, 300)),
        ("middling.png", (900, 700)),
    ]:
        rng = np.random.default_rng(abs(hash(name)) % 999)
        Image.fromarray(
            rng.integers(0, 255, (size[1], size[0], 3), dtype=np.uint8), "RGB"
        ).save(src / name)
    lib.import_incoming(src)
    return tmp


def test_resolution_bands_match_the_pipeline_thresholds():
    tmp = _sandbox()
    try:
        rows = {s.filename.split("-", 1)[1]: s for s in triage.screen()}
        assert rows["tiny.png"].unrenderable, "400px should be below the floor"
        assert not rows["tiny.png"].low
        assert rows["middling.png"].low, "900px should be in the warning band"
        assert not rows["middling.png"].unrenderable
        assert not rows["big.png"].low and not rows["big.png"].unrenderable
        # And those bands are the pipeline's, not a copy that can drift.
        assert THRESHOLDS.min_short_edge_reject == 512
        assert THRESHOLDS.min_short_edge_warn == 1024
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_sheet_is_self_contained():
    """It carries unpublishable photographs; it must not reference them."""
    tmp = _sandbox()
    try:
        p = triage.contact_sheet()
        doc = p.read_text(encoding="utf-8")
        assert doc.count("data:image/webp;base64,") == 3, "thumbnails are not inlined"
        for bad in ("http://", "https://", "src=\"/", "file://"):
            assert bad not in doc, f"sheet reaches outside itself: {bad}"
        assert str(tmp) not in doc, "sheet leaks a filesystem path"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_sheet_groups_by_family_and_counts_the_unrenderable():
    tmp = _sandbox()
    try:
        doc = triage.contact_sheet().read_text(encoding="utf-8")
        assert "unfiled" in doc, "photographs with no family must still appear"
        assert "cannot render" in doc
        assert ">1<" in doc or "<b>1</b>" in doc, "the unrenderable count is missing"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_screen_survives_an_unreadable_file():
    tmp = _sandbox()
    try:
        victim = lib.unprocessed()[0]
        victim.path.write_bytes(b"not an image")
        rows = triage.screen()
        assert len(rows) == 3, "a broken file must not drop out of the report"
        broken = next(s for s in rows if s.sha == victim.sha)
        assert broken.short_edge == 0
        assert not broken.unrenderable, "unknown size is not the same as too small"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print("pass", fn.__name__)
    print(f"all {len(fns)} triage tests pass")
