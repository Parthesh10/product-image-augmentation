"""R7 — the one-way handoff into the storefront.

The rule §E.3 R7 sets is that the operator UI must never write into
`jwelery-business/` directly, so a half-finished experiment cannot reach a
deploy. This module is the deliberate step that closes that gap, and it is
built to be hard to fire by accident: it reports by default and only touches
anything when told `apply=True`.

**It does not encode images.** The storefront already owns that:
`scripts/process-images.mjs` converts to WebP, builds the 600px thumbnail and
the base64 blur placeholder, and merges into `products.json` without
clobbering hand-edited copy. Reimplementing any of that here would give the
project two encoders that drift, and the one that drifts is always the one
nobody looks at. What this writes is the *input* that script already expects:

    library/approved/<category>/<slug>/selected/*.jpg
        |
        |  sync.py --apply
        v
    library/sync-outbox/<category>/<slug>/NN.jpg      + groups-proposal.json
        |
        |  npm run images -- --source="../Image Augmentation/library/sync-outbox"
        |  npm run images -- --from-groups
        v
    public/products/<category>/<slug>/NN.webp         + products.json

The outbox lives on our side of the boundary. Nothing under
`jwelery-business/` is touched by this module at all — the operator runs the
two npm commands, and that is the moment the work crosses over.

`groups-proposal.json` is a proposal, not a merge. It carries the fields
`process-images.mjs` needs and leaves the ones only a human can write —
description, occasions, work types, colour names — as empty placeholders
rather than inventing them. A generated description that reads plausibly is
worse than an obviously blank one, because it will ship.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from . import library
from .config import ROOT

OUTBOX = library.LIBRARY / "sync-outbox"
PROPOSAL = library.LIBRARY / "groups-proposal.json"
STOREFRONT = ROOT.parent / "jwelery-business"

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}


def _slugify_js(s: str) -> str:
    """Mirror of `slugify` in `scripts/process-images.mjs`.

    Duplicated rather than shared because the two live in separate
    repositories in different languages. `test_sync.py` pins the cases that
    matter; if the JS side changes, that test is where it will be noticed.
    """
    s = s.lower()
    s = re.sub(r"[^\w\s-]", "", s, flags=re.UNICODE)
    s = s.strip()
    s = re.sub(r"\s+", "-", s)
    s = re.sub(r"-+", "-", s)
    return s


def _short_hash(s: str) -> str:
    """`shortHash` from the same file: sha1 of the path, first 8 hex."""
    return hashlib.sha1(s.encode("utf-8")).hexdigest()[:8]


def encoded_base(relative_path: str) -> str:
    """The base name `process-images.mjs` will give this file in pass 1.

    It is `slugify(basename-without-extension) + '-' + shortHash(relPath)`,
    and knowing it up front is what lets the proposal name its images before
    the encoder has run.
    """
    rel = relative_path.replace("\\", "/")
    stem = rel.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    return f"{_slugify_js(stem)}-{_short_hash(rel)}"


@dataclass
class Planned:
    category: str
    slug: str
    name: str
    sources: list[Path] = field(default_factory=list)
    bases: list[str] = field(default_factory=list)
    already_in_storefront: bool = False


def _title_from_slug(slug: str) -> str:
    return " ".join(w.capitalize() for w in slug.split("-"))


def plan() -> list[Planned]:
    """What a sync would move, without moving it."""
    out: list[Planned] = []
    if not library.APPROVED.exists():
        return out

    for cat_dir in sorted(p for p in library.APPROVED.iterdir() if p.is_dir()):
        for prod_dir in sorted(p for p in cat_dir.iterdir() if p.is_dir()):
            selected = sorted(
                p for p in (prod_dir / "selected").glob("*")
                if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES
            )
            if not selected:
                continue

            name = _title_from_slug(prod_dir.name)
            manifest = prod_dir / "manifest.json"
            if manifest.exists():
                try:
                    name = json.loads(manifest.read_text(encoding="utf-8")).get(
                        "name", name
                    ) or name
                except json.JSONDecodeError:
                    pass

            bases = [
                encoded_base(f"{cat_dir.name}/{prod_dir.name}/{i:02d}{p.suffix.lower()}")
                for i, p in enumerate(selected, start=1)
            ]
            out.append(
                Planned(
                    category=cat_dir.name,
                    slug=prod_dir.name,
                    name=name,
                    sources=selected,
                    bases=bases,
                    already_in_storefront=(
                        STOREFRONT / "public" / "products" / cat_dir.name / prod_dir.name
                    ).is_dir(),
                )
            )
    return out


def proposal_entry(p: Planned) -> dict:
    """One `groups.json` entry.

    Every field a human must write is left empty on purpose. An invented
    description reads plausibly and therefore ships; a blank one gets filled
    in. `available: false` for the same reason — a product should not go live
    because a sync ran.
    """
    return {
        "slug": p.slug,
        "code": "XX-000",
        "name": p.name,
        "category": p.category,
        "occasions": [],
        "material": "silk-thread",
        "work": [],
        "colors": [],
        "description": "",
        "details": [],
        "available": False,
        "featured": False,
        "images": p.bases,
    }


def run(*, apply: bool = False) -> dict:
    """Stage approved products into the outbox and write the proposal.

    Reports by default. `apply=True` is the only thing that writes, and even
    then it writes only inside `library/` — the storefront is reached by the
    two npm commands in `next_steps`, which a person runs.
    """
    planned = plan()
    report = {
        "products": len(planned),
        "images": sum(len(p.sources) for p in planned),
        "already_in_storefront": [p.slug for p in planned if p.already_in_storefront],
        "applied": bool(apply),
        "outbox": str(OUTBOX),
        "entries": [
            {"category": p.category, "slug": p.slug, "images": len(p.sources)}
            for p in planned
        ],
    }
    if not apply or not planned:
        return report

    if OUTBOX.exists():
        shutil.rmtree(OUTBOX)
    for p in planned:
        dest = OUTBOX / p.category / p.slug
        dest.mkdir(parents=True, exist_ok=True)
        for i, src in enumerate(p.sources, start=1):
            shutil.copy2(src, dest / f"{i:02d}{src.suffix.lower()}")

    PROPOSAL.write_text(
        json.dumps([proposal_entry(p) for p in planned], indent=2),
        encoding="utf-8",
    )
    report["proposal"] = str(PROPOSAL)
    return report


def next_steps() -> str:
    return (
        "Nothing has been written to the storefront. To take it across:\n"
        "\n"
        '  1. Merge the entries from library/groups-proposal.json into\n'
        "     jwelery-business/scripts/groups.json, filling in description,\n"
        "     occasions, work, colors and code by hand.\n"
        "\n"
        "  2. cd ../jwelery-business\n"
        '     npm run images -- --source="../Image Augmentation/library/sync-outbox"\n'
        "     npm run images -- --from-groups\n"
        "\n"
        "  3. npm run typecheck && npm run build, then review the diff.\n"
        "\n"
        "Products arrive with available:false. Flip that once the copy is written."
    )


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(
        prog="imgaug.sync",
        description="Stage approved products for the storefront (R7). Reports unless --apply.",
    )
    ap.add_argument("--apply", action="store_true", help="write the outbox and the proposal")
    a = ap.parse_args(argv)

    r = run(apply=a.apply)
    print(f"  approved products : {r['products']}")
    print(f"  images            : {r['images']}")
    for e in r["entries"]:
        print(f"    {e['category']}/{e['slug']}  ({e['images']})")
    if r["already_in_storefront"]:
        print(f"  already present   : {', '.join(r['already_in_storefront'])}")
    if not r["products"]:
        print("  nothing approved yet — file something in the Operator tab first")
        return 0
    if a.apply:
        print(f"\n  staged  -> {r['outbox']}")
        print(f"  proposal-> {r.get('proposal')}")
        print()
        print(next_steps())
    else:
        print("\n  (dry run — pass --apply to stage)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
