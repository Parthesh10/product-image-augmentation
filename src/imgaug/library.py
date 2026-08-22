"""The photo library — TASK.md §E.1 and §E.2.

Four things live here: where photographs sit before anyone has looked at them,
where the approved ones end up, what the index knows about each, and how a
chosen render becomes a filed product.

```
library/
  incoming/                 flat. Immutable. Every source photograph.
  approved/
    <category>/             storefront slugs, not ours
      <product-slug>/
        source.jpg          a copy of the original, never a move
        selected/           what the operator chose. This is what ships.
        candidates/run-01/  everything generated, kept
        manifest.json       provenance for the selected set
  index.json                status of every photograph
```

**Three places this deviates from §E.2, all following §E.3.**

*`incoming/` is flat.* §E.2 draws it as a folder of unprocessed images and
says nothing about structure, but the obvious move — mirroring the family
folders — makes the family a property of a location. R8 says the index is the
state and the folders are the view, so the family hint from the original
folder is recorded in the index and `incoming/` stays flat. A photograph whose
family was guessed wrong is then a field to edit, not a file to move.

*There is no `rejected/` folder.* §E.2 lists one. R3 says never move the
originals, and a rejected photograph that has been moved somewhere is exactly
the case where provenance is lost and hardest to recover. Rejection is a
status and a reason in the index; the file does not move. An empty directory
that nothing ever writes to would be worse than its absence.

*Importing copies rather than moves.* `Business 1 Photos/` stays untouched as
the archive. 273 MB of duplication is cheap next to re-exporting 181 photos
from a phone because a restructure went wrong.

Nothing in this module writes into the storefront repository. That is R7, and
it is deliberate: a half-finished experiment must not be able to reach a
deploy. `sync.py` does that copy as a separate, explicit step.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image

from .config import FOLDER_TO_FAMILY, PHOTOS_DIR, ROOT

LIBRARY = ROOT / "library"
INCOMING = LIBRARY / "incoming"
APPROVED = LIBRARY / "approved"
INDEX = LIBRARY / "index.json"

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}

#: Copied from the storefront's `src/types/product.ts`. It is a copy on
#: purpose: filing then becomes a file move rather than a translation, and the
#: two lists disagreeing is a thing you want to notice loudly rather than
#: paper over with a mapping table. `check_categories()` re-reads the
#: storefront and reports drift.
CATEGORIES = [
    "silk-thread-bangles",
    "bridal-chooda",
    "kada",
    "toran",
    "shubh-labh",
    "latkan",
    "flower-jewellery-set",
    "flower-haar",
    "maang-tikka",
    "haath-phool",
    "hair-accessories",
    "gift-packing",
]

#: Which categories a family's photographs plausibly belong to. A hint for
#: ordering the dropdown, never a restriction — the operator can pick any.
FAMILY_CATEGORIES = {
    "bangles": ["silk-thread-bangles", "bridal-chooda", "kada", "latkan"],
    "flower_jewellery": [
        "flower-jewellery-set", "flower-haar", "maang-tikka",
        "haath-phool", "hair-accessories",
    ],
    "diwali_decor": ["toran", "shubh-labh", "gift-packing"],
}

NEW, APPROVED_STATUS, REJECTED = "new", "approved", "rejected"


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.strip().lower()).strip("-")
    return s or "untitled"


def file_sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------- index


@dataclass
class Photo:
    """One source photograph. The index holds these; the folders reflect them."""

    sha: str
    filename: str
    family: str | None = None
    status: str = NEW
    category: str | None = None
    slug: str | None = None
    reason: str | None = None
    chosen_run: str | None = None
    gates: dict = field(default_factory=dict)
    imported_at: float = 0.0
    decided_at: float | None = None

    @property
    def path(self) -> Path:
        return INCOMING / self.filename


def _read() -> dict[str, Photo]:
    if not INDEX.exists():
        return {}
    raw = json.loads(INDEX.read_text(encoding="utf-8"))
    return {k: Photo(**v) for k, v in raw.get("photos", {}).items()}


def _write(photos: dict[str, Photo]) -> None:
    """Atomic, because losing the index to a half-written file would mean
    rebuilding every status by hand from the folders."""
    LIBRARY.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": 1,
        "updated_at": time.time(),
        "photos": {k: vars(v) for k, v in sorted(photos.items())},
    }
    tmp = INDEX.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.replace(tmp, INDEX)


def load() -> dict[str, Photo]:
    return _read()


# ---------------------------------------------------------------- import


def ensure_dirs() -> None:
    INCOMING.mkdir(parents=True, exist_ok=True)
    APPROVED.mkdir(parents=True, exist_ok=True)


def import_incoming(source_root: Path = PHOTOS_DIR, *, dry_run: bool = False) -> dict:
    """Copy every photograph under `source_root` into `incoming/`.

    Deduplicated by content, so re-running is safe and two copies of one
    photograph under different names import once. The family is taken from the
    original folder where there is one, and left unset otherwise — the six
    photographs sitting loose at the top of `Business 1 Photos/` have no folder
    to take it from, and were invisible to the pipeline entirely before this,
    because the source walker only ever descended into the three known folders.
    """
    ensure_dirs()
    photos = _read()
    by_sha = dict(photos)
    added, skipped, unfamilied = 0, 0, 0

    for path in sorted(source_root.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in IMAGE_SUFFIXES:
            continue
        sha = file_sha(path)
        if sha in by_sha:
            skipped += 1
            continue

        rel = path.relative_to(source_root)
        family = None
        if len(rel.parts) > 1:
            fam = FOLDER_TO_FAMILY.get(rel.parts[0])
            family = fam.value if fam else None
        if family is None:
            unfamilied += 1

        filename = f"{sha[:8]}-{slugify(path.stem)[:48]}{path.suffix.lower()}"
        if not dry_run:
            shutil.copy2(path, INCOMING / filename)
        by_sha[sha] = Photo(
            sha=sha, filename=filename, family=family, imported_at=time.time()
        )
        added += 1

    if not dry_run:
        _write(by_sha)
    return {
        "added": added,
        "skipped_existing": skipped,
        "without_family": unfamilied,
        "total": len(by_sha),
    }


# ------------------------------------------------- growing and pruning

# The library is not a one-shot import. New photographs arrive, and existing
# ones get replaced when a better copy of the same piece turns up. Three things
# have to hold for that to be safe:
#
#   * re-importing must add only what is new — content addressing gives that
#     for free, and `import_incoming` is already idempotent
#   * a photograph whose source file has gone must be findable, not silently
#     left pointing at nothing
#   * near-duplicates must be *reported*, never merged automatically. Two
#     frames of one bangle set are duplicates to a person and different files
#     to a hash, and only a person can say which one to keep


def reconcile() -> dict:
    """Compare the index against what is actually on disk.

    Returns the three ways they can disagree. Nothing is changed — this is a
    report, because every repair is a judgement call: a missing file might mean
    "deleted on purpose" or "the drive was not mounted", and guessing wrong in
    the second case loses a decision.
    """
    photos = _read()
    missing = [p for p in photos.values() if not p.path.exists()]

    indexed = {p.filename for p in photos.values()}
    orphans = (
        [f.name for f in INCOMING.iterdir() if f.is_file() and f.name not in indexed]
        if INCOMING.exists()
        else []
    )

    decided_but_missing = [p for p in missing if p.status != NEW]
    return {
        "indexed": len(photos),
        "missing_files": [p.filename for p in missing],
        "missing_with_decisions": [p.filename for p in decided_but_missing],
        "orphan_files": orphans,
    }


def prune(*, drop_decided: bool = False) -> list[str]:
    """Remove index entries whose file is gone. Returns what was dropped.

    Entries carrying a decision are kept unless `drop_decided` is set: an
    approval or a rejection is work someone did, and losing it because a file
    moved is worse than carrying a stale row.
    """
    photos = _read()
    gone = []
    for sha, p in list(photos.items()):
        if p.path.exists():
            continue
        if p.status != NEW and not drop_decided:
            continue
        gone.append(p.filename)
        del photos[sha]
    if gone:
        _write(photos)
    return gone


def _dhash(path: Path, size: int = 8) -> int | None:
    """A 64-bit difference hash: is this pixel brighter than the one right of it.

    Chosen over an average hash because it survives the thing these files have
    all been through — a WhatsApp re-encode changes absolute brightness far
    more than it changes the direction of local gradients.
    """
    try:
        im = Image.open(path).convert("L").resize((size + 1, size), Image.LANCZOS)
    except Exception:
        return None
    a = np.asarray(im, dtype=np.int16)
    bits = (a[:, 1:] > a[:, :-1]).flatten()
    out = 0
    for b in bits:
        out = (out << 1) | int(b)
    return out


def find_near_duplicates(max_distance: int = 6) -> list[list[Photo]]:
    """Group photographs that look alike. **Reports only — merges nothing.**

    Exact byte duplicates never reach this: `import_incoming` collapses those
    on content. What this catches is the other kind — two frames of the same
    piece, a crop, a re-save at a different quality — where the files differ
    but the photograph does not.

    `max_distance` is Hamming distance over a 64-bit hash. Around 6 catches
    re-encodes and small crops; push it much higher and two different bangle
    sets on the same cloth start matching, which is worse than missing a
    duplicate.
    """
    photos = list(_read().values())
    hashes: list[tuple[Photo, int]] = []
    for p in photos:
        h = _dhash(p.path)
        if h is not None:
            hashes.append((p, h))

    seen: set[str] = set()
    groups: list[list[Photo]] = []
    for i, (pa, ha) in enumerate(hashes):
        if pa.sha in seen:
            continue
        group = [pa]
        for pb, hb in hashes[i + 1:]:
            if pb.sha in seen:
                continue
            if bin(ha ^ hb).count("1") <= max_distance:
                group.append(pb)
                seen.add(pb.sha)
        if len(group) > 1:
            seen.add(pa.sha)
            groups.append(group)
    return groups


def replace_source(sha: str, new_file: Path) -> Photo:
    """Swap in a better copy of a photograph, keeping its decisions.

    The case this exists for: the WhatsApp copy was 502px and unusable, the
    original comes off the phone at 3024px, and it is the same piece. Importing
    it fresh would give a new sha and lose the category, slug and status
    already recorded against it.

    The old file is kept alongside as `<name>.superseded`, because a swap made
    against the wrong entry is otherwise unrecoverable.
    """
    photos = _read()
    photo = photos.get(sha)
    if photo is None:
        raise KeyError(f"no photograph with sha {sha!r}")
    new_file = Path(new_file)
    if not new_file.exists():
        raise FileNotFoundError(new_file)

    old = photo.path
    if old.exists():
        old.replace(old.with_suffix(old.suffix + ".superseded"))

    filename = f"{sha[:8]}-{slugify(new_file.stem)[:48]}{new_file.suffix.lower()}"
    shutil.copy2(new_file, INCOMING / filename)
    photo.filename = filename
    photos[sha] = photo
    _write(photos)
    return photo


# ---------------------------------------------------------------- queries


def unprocessed() -> list[Photo]:
    """§E.1(3). This is the query R8 exists to make possible."""
    return [p for p in _read().values() if p.status == NEW]


def by_status(status: str) -> list[Photo]:
    return [p for p in _read().values() if p.status == status]


def get(sha: str) -> Photo | None:
    return _read().get(sha)


def counts() -> dict[str, int]:
    photos = _read().values()
    out = {NEW: 0, APPROVED_STATUS: 0, REJECTED: 0}
    for p in photos:
        out[p.status] = out.get(p.status, 0) + 1
    return out


# ---------------------------------------------------------------- decisions


def product_dir(category: str, slug: str) -> Path:
    return APPROVED / category / slug


def approve(
    sha: str,
    category: str,
    slug: str,
    selected: list[Path],
    *,
    run_id: str | None = None,
    provenance: dict | None = None,
) -> Path:
    """File a photograph's chosen renders as a product. §E.1(5).

    The original is copied in as `source.jpg` rather than moved (R3), so the
    product folder is self-contained and `incoming/` stays whole.

    `provenance` is written verbatim into `manifest.json`. For a colourway
    that must carry `is_preview: true` and `derived_from` — R6 — because
    filing is the moment an image stops being a working file and starts being
    something a customer might see, which makes it exactly the wrong place to
    drop the flag.
    """
    if category not in CATEGORIES:
        raise ValueError(f"unknown category {category!r}; expected one of {CATEGORIES}")
    photos = _read()
    photo = photos.get(sha)
    if photo is None:
        raise KeyError(f"no photograph with sha {sha!r} in the index")

    slug = slugify(slug)
    dest = product_dir(category, slug)
    (dest / "selected").mkdir(parents=True, exist_ok=True)

    src = photo.path
    if src.exists():
        shutil.copy2(src, dest / f"source{src.suffix.lower()}")

    filed = []
    for item in selected:
        item = Path(item)
        if not item.exists():
            raise FileNotFoundError(f"selected render is missing: {item}")
        shutil.copy2(item, dest / "selected" / item.name)
        filed.append(item.name)

    manifest = {
        "sha": sha,
        "source_filename": photo.filename,
        "category": category,
        "slug": slug,
        "run": run_id,
        "selected": filed,
        "filed_at": time.time(),
    }
    if provenance:
        manifest.update(provenance)
    (dest / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    photo.status = APPROVED_STATUS
    photo.category = category
    photo.slug = slug
    photo.chosen_run = run_id
    photo.decided_at = time.time()
    photos[sha] = photo
    _write(photos)
    return dest


def reject(sha: str, reason: str) -> Photo:
    """Mark a photograph out of scope. The file does not move (R3).

    The watermarked Diwali photographs and the six showing customers' faces are
    the reason this takes a mandatory reason string: "rejected" alone, six
    months on, is indistinguishable from "not got to yet".
    """
    if not reason.strip():
        raise ValueError("a rejection needs a reason; that is the whole point of it")
    photos = _read()
    photo = photos.get(sha)
    if photo is None:
        raise KeyError(f"no photograph with sha {sha!r} in the index")
    photo.status = REJECTED
    photo.reason = reason.strip()
    photo.decided_at = time.time()
    photos[sha] = photo
    _write(photos)
    return photo


def reopen(sha: str) -> Photo:
    """Put a decided photograph back into the queue."""
    photos = _read()
    photo = photos[sha]
    photo.status = NEW
    photo.reason = None
    photo.decided_at = None
    photos[sha] = photo
    _write(photos)
    return photo


# ---------------------------------------------------------------- drift check


def check_categories(storefront: Path | None = None) -> list[str]:
    """Report drift between our category list and the storefront's.

    Returns a list of human-readable differences, empty when they agree. The
    two lists are duplicated rather than shared because the projects are
    separate repositories; duplication is fine, silent divergence is not.
    """
    storefront = storefront or (ROOT.parent / "jwelery-business")
    types_file = storefront / "src" / "types" / "product.ts"
    if not types_file.exists():
        return [f"storefront not found at {types_file}"]

    text = types_file.read_text(encoding="utf-8")
    m = re.search(r"export const CATEGORIES = \[(.*?)\] as const;", text, re.S)
    if not m:
        return ["could not find CATEGORIES in the storefront's product.ts"]
    theirs = re.findall(r"'([a-z0-9-]+)'", m.group(1))

    out = []
    for c in theirs:
        if c not in CATEGORIES:
            out.append(f"storefront has {c!r}, library does not")
    for c in CATEGORIES:
        if c not in theirs:
            out.append(f"library has {c!r}, storefront does not")
    return out


# ---------------------------------------------------------------- cli


def main(argv: list[str] | None = None) -> int:
    """`python -m imgaug.library` — import, status, and the drift check."""
    import argparse

    ap = argparse.ArgumentParser(prog="imgaug.library", description=__doc__.split("\n")[0])
    ap.add_argument("--import", dest="do_import", action="store_true",
                    help=f"copy every photograph under {PHOTOS_DIR.name}/ into incoming/")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--status", action="store_true", help="counts by status")
    ap.add_argument("--unprocessed", action="store_true", help="list what still needs a decision")
    ap.add_argument("--check-categories", action="store_true",
                    help="report drift against the storefront's CATEGORIES")
    ap.add_argument("--reject", nargs=2, metavar=("SHA", "REASON"))
    ap.add_argument("--reconcile", action="store_true",
                    help="report where the index and the files on disk disagree")
    ap.add_argument("--prune", action="store_true",
                    help="drop index entries whose file is gone (keeps decided ones)")
    ap.add_argument("--prune-decided", action="store_true",
                    help="with --prune, drop decided entries too")
    ap.add_argument("--near-duplicates", nargs="?", type=int, const=6, metavar="DIST",
                    help="report photographs that look alike (default distance 6). "
                         "Reports only; merges nothing")
    ap.add_argument("--replace", nargs=2, metavar=("SHA", "FILE"),
                    help="swap in a better copy of a photograph, keeping its decisions")
    a = ap.parse_args(argv)

    if a.do_import:
        print(import_incoming(dry_run=a.dry_run))
    if a.check_categories:
        drift = check_categories()
        print("\n".join(f"  {d}" for d in drift) if drift else "  categories agree")
    if a.reject:
        p = reject(a.reject[0], a.reject[1])
        print(f"  {p.filename} rejected: {p.reason}")
    if a.reconcile:
        r = reconcile()
        print(f"  indexed              {r['indexed']}")
        print(f"  missing files        {len(r['missing_files'])}")
        for f in r["missing_files"][:20]:
            print(f"     {f}")
        print(f"  ...with a decision   {len(r['missing_with_decisions'])}")
        print(f"  orphans in incoming/ {len(r['orphan_files'])}")
        for f in r["orphan_files"][:20]:
            print(f"     {f}")
    if a.prune:
        gone = prune(drop_decided=a.prune_decided)
        print(f"  pruned {len(gone)} entries")
        for f in gone[:20]:
            print(f"     {f}")
    if a.near_duplicates is not None:
        groups = find_near_duplicates(a.near_duplicates)
        print(f"  {len(groups)} near-duplicate group(s) at distance {a.near_duplicates}")
        print("  nothing has been merged — deciding which to keep is yours")
        for g in groups:
            print(f"    group of {len(g)}:")
            for p in g:
                print(f"       {p.sha[:8]}  {p.filename}")
    if a.replace:
        p = replace_source(a.replace[0], Path(a.replace[1]))
        print(f"  {p.sha[:8]} now points at {p.filename} (decisions kept)")
    if a.unprocessed:
        for p in unprocessed():
            print(f"  {p.sha[:8]}  {p.family or '-':<18} {p.filename}")
    if a.status or not any(
        [a.do_import, a.check_categories, a.unprocessed, a.reject,
         a.reconcile, a.prune, a.near_duplicates is not None, a.replace]
    ):
        c = counts()
        print(f"  library: {LIBRARY}")
        for k in (NEW, APPROVED_STATUS, REJECTED):
            print(f"    {k:<10} {c.get(k, 0)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
