"""The library index and the filing decisions — TASK.md §E.1, §E.2, §E.3.

Runs against a temporary library, never the real one. The properties pinned
here are the ones §E.3 argues for, because those are the ones a later
"simplification" is most likely to undo: originals are never moved, rejection
carries a reason, and provenance survives filing.
"""
import sys, pathlib, tempfile, json, shutil
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
import numpy as np
from PIL import Image
from imgaug import library as lib


def _sandbox():
    """Point the library at a throwaway tree and seed it with two photos."""
    tmp = pathlib.Path(tempfile.mkdtemp())
    lib.LIBRARY, lib.INCOMING = tmp, tmp / "incoming"
    lib.APPROVED, lib.INDEX = tmp / "approved", tmp / "index.json"
    lib.ensure_dirs()

    src = tmp / "src" / "Bangles"
    src.mkdir(parents=True)
    for i, shade in enumerate([(200, 40, 40), (40, 80, 200)]):
        Image.new("RGB", (32, 32), shade).save(src / f"photo{i}.png")
    # A loose photograph with no family folder, like the six real ones.
    Image.new("RGB", (32, 32), (10, 200, 10)).save(tmp / "src" / "loose.png")
    return tmp, tmp / "src"


def test_import_is_content_addressed_and_idempotent():
    tmp, src = _sandbox()
    first = lib.import_incoming(src)
    assert first["added"] == 3
    again = lib.import_incoming(src)
    assert again["added"] == 0, "re-importing must not duplicate"
    assert again["skipped_existing"] == 3
    shutil.rmtree(tmp, ignore_errors=True)


def test_duplicate_content_imports_once():
    tmp, src = _sandbox()
    shutil.copy2(src / "Bangles" / "photo0.png", src / "Bangles" / "same-photo-again.png")
    r = lib.import_incoming(src)
    assert r["added"] == 3, "byte-identical copies must collapse to one entry"
    shutil.rmtree(tmp, ignore_errors=True)


def test_family_comes_from_the_folder_and_may_be_absent():
    tmp, src = _sandbox()
    lib.import_incoming(src)
    fams = sorted((p.family or "-") for p in lib.load().values())
    assert fams == ["-", "bangles", "bangles"], f"got {fams}"
    shutil.rmtree(tmp, ignore_errors=True)


def test_approve_copies_and_never_moves_the_original():
    """R3. The original staying put is the whole point of the design."""
    tmp, src = _sandbox()
    lib.import_incoming(src)
    photo = lib.unprocessed()[0]
    before = photo.path.read_bytes()

    render = tmp / "run-01" / "square.jpg"
    render.parent.mkdir(parents=True)
    Image.new("RGB", (16, 16), (1, 2, 3)).save(render)

    dest = lib.approve(photo.sha, "bridal-chooda", "Red Rose Chooda", [render], run_id="run-01")

    assert photo.path.exists(), "the original was moved; R3 says it must not be"
    assert photo.path.read_bytes() == before
    assert (dest / "selected" / "square.jpg").exists()
    assert list(dest.glob("source.*")), "a copy of the source belongs in the product folder"
    assert dest.name == "red-rose-chooda", "the slug should be slugified"
    assert lib.get(photo.sha).status == lib.APPROVED_STATUS
    shutil.rmtree(tmp, ignore_errors=True)


def test_provenance_survives_filing():
    """R6 — is_preview and derived_from must reach manifest.json.

    Filing is the moment an image stops being a working file and starts being
    something a customer might see, so it is exactly the wrong place to lose
    the flag that says "this colour is a render, not a photograph of stock".
    """
    tmp, src = _sandbox()
    lib.import_incoming(src)
    photo = lib.unprocessed()[0]
    render = tmp / "cw.jpg"
    Image.new("RGB", (16, 16), (9, 9, 9)).save(render)

    dest = lib.approve(
        photo.sha, "kada", "green-kada", [render],
        provenance={"is_preview": True, "derived_from": "run-01/square.jpg"},
    )
    m = json.loads((dest / "manifest.json").read_text(encoding="utf-8"))
    assert m["is_preview"] is True
    assert m["derived_from"] == "run-01/square.jpg"
    shutil.rmtree(tmp, ignore_errors=True)


def test_unknown_category_is_refused():
    tmp, src = _sandbox()
    lib.import_incoming(src)
    photo = lib.unprocessed()[0]
    render = tmp / "x.jpg"
    Image.new("RGB", (8, 8), (0, 0, 0)).save(render)
    try:
        lib.approve(photo.sha, "not-a-category", "x", [render])
    except ValueError:
        shutil.rmtree(tmp, ignore_errors=True)
        return
    raise AssertionError("filing into a category the storefront does not have must fail")


def test_rejection_requires_a_reason_and_moves_nothing():
    tmp, src = _sandbox()
    lib.import_incoming(src)
    photo = lib.unprocessed()[0]

    try:
        lib.reject(photo.sha, "   ")
        raise AssertionError("an empty rejection reason must be refused")
    except ValueError:
        pass

    lib.reject(photo.sha, "another vendor's Item No. watermark burned into the frame")
    got = lib.get(photo.sha)
    assert got.status == lib.REJECTED
    assert "watermark" in got.reason
    assert photo.path.exists(), "a rejected photograph must not be moved (R3)"
    shutil.rmtree(tmp, ignore_errors=True)


def test_unprocessed_shrinks_as_decisions_are_made():
    """R8 — 'show me everything still unprocessed' is a query, not a walk."""
    tmp, src = _sandbox()
    lib.import_incoming(src)
    assert len(lib.unprocessed()) == 3
    lib.reject(lib.unprocessed()[0].sha, "out of scope")
    assert len(lib.unprocessed()) == 2
    assert lib.counts()[lib.REJECTED] == 1
    shutil.rmtree(tmp, ignore_errors=True)


def test_reopen_puts_it_back():
    tmp, src = _sandbox()
    lib.import_incoming(src)
    sha = lib.unprocessed()[0].sha
    lib.reject(sha, "mistake")
    lib.reopen(sha)
    assert lib.get(sha).status == lib.NEW
    assert lib.get(sha).reason is None
    shutil.rmtree(tmp, ignore_errors=True)


def test_index_survives_a_reload():
    tmp, src = _sandbox()
    lib.import_incoming(src)
    lib.reject(lib.unprocessed()[0].sha, "watermarked")
    reloaded = lib.load()
    assert sum(1 for p in reloaded.values() if p.status == lib.REJECTED) == 1
    assert json.loads(lib.INDEX.read_text(encoding="utf-8"))["version"] == 1
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print("pass", fn.__name__)
    print(f"all {len(fns)} library tests pass")
