"""work/ housekeeping.

Scratch, so the stakes are low — but "delete things" is worth a test whatever
the stakes, and the one behaviour that would make this a net loss is deleting
the newest run at the moment you want to look at it.
"""
import sys, pathlib, tempfile, shutil, time
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from imgaug.pipeline import clean_work, work_usage


def _tree(n=6):
    tmp = pathlib.Path(tempfile.mkdtemp())
    for i in range(n):
        d = tmp / f"job-{i:02d}"
        d.mkdir()
        (d / "a.bin").write_bytes(b"x" * 1000)
        # Distinct mtimes, oldest first.
        t = time.time() - (n - i) * 100
        import os
        os.utime(d, (t, t))
    return tmp


def test_usage_counts_dirs_and_bytes():
    tmp = _tree(4)
    try:
        n, total = work_usage(tmp)
        assert n == 4 and total == 4000, (n, total)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_keeps_the_most_recent():
    """The reason to open one of these is 'the last run looked wrong'."""
    tmp = _tree(6)
    try:
        r = clean_work(keep=2, root=tmp)
        assert r["removed"] == 4 and r["kept"] == 2
        left = sorted(d.name for d in tmp.iterdir() if d.is_dir())
        assert left == ["job-04", "job-05"], f"kept the wrong ones: {left}"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_dry_run_deletes_nothing():
    tmp = _tree(5)
    try:
        r = clean_work(keep=1, root=tmp, dry_run=True)
        assert r["removed"] == 4 and r["freed_bytes"] == 4000
        assert len(list(tmp.iterdir())) == 5, "a dry run deleted something"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_keep_larger_than_the_tree_is_a_no_op():
    tmp = _tree(3)
    try:
        r = clean_work(keep=99, root=tmp)
        assert r["removed"] == 0 and r["kept"] == 3
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_negative_keep_is_refused():
    tmp = _tree(2)
    try:
        clean_work(keep=-1, root=tmp)
    except ValueError:
        return
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    raise AssertionError("a negative keep should be refused")


def test_missing_root_is_not_an_error():
    r = clean_work(keep=3, root=pathlib.Path(tempfile.mkdtemp()) / "nope")
    assert r["removed"] == 0


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print("pass", fn.__name__)
    print(f"all {len(fns)} housekeeping tests pass")
