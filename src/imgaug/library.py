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
    a = ap.parse_args(argv)

    if a.do_import:
        print(import_incoming(dry_run=a.dry_run))
    if a.check_categories:
        drift = check_categories()
        print("\n".join(f"  {d}" for d in drift) if drift else "  categories agree")
    if a.reject:
        p = reject(a.reject[0], a.reject[1])
        print(f"  {p.filename} rejected: {p.reason}")
    if a.unprocessed:
        for p in unprocessed():
            print(f"  {p.sha[:8]}  {p.family or '-':<18} {p.filename}")
    if a.status or not any(
        [a.do_import, a.check_categories, a.unprocessed, a.reject]
    ):
        c = counts()
        print(f"  library: {LIBRARY}")
        for k in (NEW, APPROVED_STATUS, REJECTED):
            print(f"    {k:<10} {c.get(k, 0)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
