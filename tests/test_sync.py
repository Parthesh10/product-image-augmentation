"""R7 — the storefront handoff, and the library's growth over time.

Two groups of tests. The first pins that `sync` writes nothing it should not,
and that the base names it predicts match what the storefront's own JavaScript
will compute — a mismatch there is silent and produces a groups.json entry that
points at images which do not exist.

The second covers what happens as photographs keep arriving: re-importing,
finding near-duplicates, and swapping a better copy in without losing the
decisions already made against it.
"""
import sys, pathlib, tempfile, json, shutil
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
import numpy as np
from PIL import Image
from imgaug import library as lib, sync


# ------------------------------------------------------------------ sync


def _approved_sandbox():
    tmp = pathlib.Path(tempfile.mkdtemp())
    lib.LIBRARY, lib.INCOMING = tmp, tmp / "incoming"
    lib.APPROVED, lib.INDEX = tmp / "approved", tmp / "index.json"
    sync.OUTBOX, sync.PROPOSAL = tmp / "sync-outbox", tmp / "groups-proposal.json"
    sync.STOREFRONT = tmp / "no-storefront-here"
    lib.ensure_dirs()

    d = lib.APPROVED / "bridal-chooda" / "red-rose-chooda" / "selected"
    d.mkdir(parents=True)
    for i in (1, 2):
        Image.new("RGB", (32, 32), (150, 20, 40)).save(d / f"{i:02d}.jpg")
    (d.parent / "manifest.json").write_text(
        json.dumps({"name": "Red Rose Chooda", "is_preview": False}), encoding="utf-8"
    )
    return tmp


def test_base_names_match_the_storefront_javascript():
    """Cross-checked against scripts/process-images.mjs run under node.

    If slugify or shortHash changes on the JS side, this is where it surfaces —
    otherwise the proposal names images the encoder never produces.
    """
    expected = {
        "bridal-chooda/red-rose/01.jpg": "01-c230c08d",
        "kada/green kada/02.JPG": "02-a25f818a",
        "toran/shubh labh (2)/01.png": "01-008a9d91",
        "flower-haar/haar_01/03.jpeg": "03-a51d4bef",
    }
    for rel, want in expected.items():
        assert sync.encoded_base(rel) == want, f"{rel}: {sync.encoded_base(rel)} != {want}"


def test_dry_run_writes_nothing():
    tmp = _approved_sandbox()
    try:
        r = sync.run(apply=False)
        assert r["products"] == 1 and r["images"] == 2
        assert not sync.OUTBOX.exists(), "a dry run must not create the outbox"
        assert not sync.PROPOSAL.exists(), "a dry run must not write a proposal"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_apply_stages_images_and_proposal():
    tmp = _approved_sandbox()
    try:
        r = sync.run(apply=True)
        staged = sorted((sync.OUTBOX / "bridal-chooda" / "red-rose-chooda").glob("*"))
        assert [p.name for p in staged] == ["01.jpg", "02.jpg"]
        entries = json.loads(sync.PROPOSAL.read_text(encoding="utf-8"))
        assert len(entries) == 1
        assert entries[0]["slug"] == "red-rose-chooda"
        assert entries[0]["category"] == "bridal-chooda"
        assert len(entries[0]["images"]) == 2
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_proposal_leaves_human_fields_empty_and_product_unavailable():
    """An invented description reads plausibly and therefore ships."""
    tmp = _approved_sandbox()
    try:
        sync.run(apply=True)
        e = json.loads(sync.PROPOSAL.read_text(encoding="utf-8"))[0]
        assert e["description"] == ""
        assert e["occasions"] == [] and e["work"] == [] and e["colors"] == []
        assert e["available"] is False, "a sync must not put a product live"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_sync_never_touches_the_storefront():
    """R7. The whole reason this module exists as a separate step."""
    tmp = _approved_sandbox()
    try:
        storefront = tmp / "fake-storefront"
        (storefront / "public" / "products").mkdir(parents=True)
        sync.STOREFRONT = storefront
        before = sorted(str(p) for p in storefront.rglob("*"))
        sync.run(apply=True)
        assert sorted(str(p) for p in storefront.rglob("*")) == before, \
            "sync wrote into the storefront"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_apply_is_idempotent():
    tmp = _approved_sandbox()
    try:
        sync.run(apply=True)
        sync.run(apply=True)
        staged = sorted((sync.OUTBOX / "bridal-chooda" / "red-rose-chooda").glob("*"))
        assert len(staged) == 2, f"stale files accumulated: {staged}"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ------------------------------------------- growing the library over time


def _photo(path, shade, size=(64, 64)):
    Image.fromarray(np.full((size[1], size[0], 3), shade, np.uint8), "RGB").save(path)


def test_new_photographs_import_without_disturbing_decisions():
    """The normal case: more photographs arrive next week."""
    tmp = pathlib.Path(tempfile.mkdtemp())
    lib.LIBRARY, lib.INCOMING = tmp, tmp / "incoming"
    lib.APPROVED, lib.INDEX = tmp / "approved", tmp / "index.json"
    lib.ensure_dirs()
    try:
        src = tmp / "src"
        src.mkdir()
        _photo(src / "a.png", 60)
        lib.import_incoming(src)
        first = lib.unprocessed()[0]
        lib.reject(first.sha, "test decision that must survive")

        _photo(src / "b.png", 200)
        r = lib.import_incoming(src)
        assert r["added"] == 1 and r["skipped_existing"] == 1
        assert lib.get(first.sha).status == lib.REJECTED, "a re-import erased a decision"
        assert lib.counts()[lib.NEW] == 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_near_duplicates_are_reported_not_merged():
    """A re-save of the same photograph has a different sha but the same picture."""
    tmp = pathlib.Path(tempfile.mkdtemp())
    lib.LIBRARY, lib.INCOMING = tmp, tmp / "incoming"
    lib.APPROVED, lib.INDEX = tmp / "approved", tmp / "index.json"
    lib.ensure_dirs()
    try:
        src = tmp / "src"
        src.mkdir()
        rng = np.random.default_rng(0)
        base = rng.integers(0, 255, (64, 64, 3), dtype=np.uint8)
        Image.fromarray(base, "RGB").save(src / "one.png")
        # Same picture, re-encoded at a different quality — a new sha.
        Image.fromarray(base, "RGB").save(src / "one-again.jpg", quality=60)
        # A genuinely different picture.
        Image.fromarray(rng.integers(0, 255, (64, 64, 3), dtype=np.uint8), "RGB").save(
            src / "other.png"
        )
        lib.import_incoming(src)
        assert len(lib.load()) == 3, "these are three distinct files by content"

        groups = lib.find_near_duplicates(max_distance=6)
        assert len(groups) == 1, f"expected one near-duplicate pair, got {groups}"
        assert len(groups[0]) == 2
        assert len(lib.load()) == 3, "find_near_duplicates must not merge anything"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_reconcile_reports_missing_and_orphans():
    tmp = pathlib.Path(tempfile.mkdtemp())
    lib.LIBRARY, lib.INCOMING = tmp, tmp / "incoming"
    lib.APPROVED, lib.INDEX = tmp / "approved", tmp / "index.json"
    lib.ensure_dirs()
    try:
        src = tmp / "src"
        src.mkdir()
        _photo(src / "a.png", 60)
        _photo(src / "b.png", 120)
        lib.import_incoming(src)

        lib.unprocessed()[0].path.unlink()
        _photo(lib.INCOMING / "stray.png", 30)

        r = lib.reconcile()
        assert len(r["missing_files"]) == 1
        assert r["orphan_files"] == ["stray.png"]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_prune_keeps_decisions_unless_told_otherwise():
    tmp = pathlib.Path(tempfile.mkdtemp())
    lib.LIBRARY, lib.INCOMING = tmp, tmp / "incoming"
    lib.APPROVED, lib.INDEX = tmp / "approved", tmp / "index.json"
    lib.ensure_dirs()
    try:
        src = tmp / "src"
        src.mkdir()
        _photo(src / "a.png", 60)
        _photo(src / "b.png", 120)
        lib.import_incoming(src)

        keep, drop = lib.unprocessed()[0], lib.unprocessed()[1]
        lib.reject(keep.sha, "decided, and the file then vanished")
        keep.path.unlink()
        drop.path.unlink()

        gone = lib.prune()
        assert drop.filename in gone
        assert keep.filename not in gone, "pruning threw away a recorded decision"
        assert lib.get(keep.sha) is not None

        gone2 = lib.prune(drop_decided=True)
        assert keep.filename in gone2
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_replace_source_keeps_the_decision_and_the_old_file():
    """The 502px WhatsApp copy is replaced by the 3024px original."""
    tmp = pathlib.Path(tempfile.mkdtemp())
    lib.LIBRARY, lib.INCOMING = tmp, tmp / "incoming"
    lib.APPROVED, lib.INDEX = tmp / "approved", tmp / "index.json"
    lib.ensure_dirs()
    try:
        src = tmp / "src"
        src.mkdir()
        _photo(src / "small.png", 90, size=(64, 64))
        lib.import_incoming(src)
        p = lib.unprocessed()[0]
        lib.reject(p.sha, "too small; waiting on the original")

        better = tmp / "big.png"
        _photo(better, 90, size=(256, 256))
        updated = lib.replace_source(p.sha, better)

        assert updated.sha == p.sha, "the identity must survive a swap"
        assert lib.get(p.sha).status == lib.REJECTED, "the decision was lost"
        assert updated.path.exists()
        assert Image.open(updated.path).size == (256, 256), "the new file was not used"
        assert list(lib.INCOMING.glob("*.superseded")), "the old file was destroyed"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print("pass", fn.__name__)
    print(f"all {len(fns)} sync and library-growth tests pass")
