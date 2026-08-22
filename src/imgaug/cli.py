"""Batch runner.

    python -m imgaug.cli --family flower_jewellery --limit 3
    python -m imgaug.cli --path "Business 1 Photos/Diwali Decor/x.jpeg" --background teak_doorway
    python -m imgaug.cli --health
"""

from __future__ import annotations

import argparse
import sys
import time
import uuid
from pathlib import Path

from . import backgrounds, recolour, stages  # noqa: F401 — importing registers the stages
from .backends import available, get_backend
from .config import (
    FAMILY_DEFAULTS,
    FOLDER_TO_FAMILY,
    PHOTOS_DIR,
    WORK_DIR,
    Family,
    Graph,
    JobConfig,
    MaterialClass,
)
from .graphs import stages_for
from .pipeline import ArtifactStore, Context, JobManifest, PipelineRunner

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff"}


def find_sources(family: Family | None, limit: int | None) -> list[tuple[Path, Family]]:
    out: list[tuple[Path, Family]] = []
    for folder, fam in FOLDER_TO_FAMILY.items():
        if family and fam is not family:
            continue
        d = PHOTOS_DIR / folder
        if not d.is_dir():
            continue
        for p in sorted(d.iterdir()):
            if p.suffix.lower() in IMAGE_EXT:
                out.append((p, fam))
    return out[:limit] if limit else out


def run_one(path: Path, cfg: JobConfig, backend: str) -> JobManifest:
    job_id = f"{path.stem.replace(' ', '-').lower()[:40]}-{uuid.uuid4().hex[:6]}"
    store = ArtifactStore(job_id)
    manifest = JobManifest(
        job_id=job_id,
        source=str(path),
        config={
            "graph": cfg.graph.value,
            "material": cfg.material.value,
            "background": cfg.background,
            "presets": cfg.presets,
        },
        profile=cfg.profile,
    )
    ctx = Context(job_id=job_id, source_path=path, cfg=cfg, store=store, manifest=manifest)
    ctx.extra["backend"] = backend

    def progress(name: str, i: int, n: int) -> None:
        print(f"    [{i}/{n}] {name}", flush=True)

    m = PipelineRunner().run(ctx, stages_for(cfg.graph), progress)
    m.write(store.dir / "manifest.json")
    return m


def main(argv: list[str] | None = None) -> int:
    # Windows consoles default to cp1252, which cannot encode the characters
    # the gate messages use (delta, arrows). Without this the run completes but
    # printing the result raises UnicodeEncodeError.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError):
            pass

    ap = argparse.ArgumentParser(prog="imgaug", description="Image augmentation pipeline")
    ap.add_argument("--path", type=Path, help="one source image")
    ap.add_argument("--family", choices=[f.value for f in Family])
    ap.add_argument("--limit", type=int)
    ap.add_argument("--background", default=None)
    ap.add_argument("--backend", default="modal", choices=available())
    ap.add_argument("--graph", choices=[g.value for g in Graph])
    ap.add_argument("--material", choices=[m.value for m in MaterialClass])
    ap.add_argument("--presets", default="square,portrait_4x5")
    ap.add_argument("--health", action="store_true", help="check the backend and exit")
    ap.add_argument(
        "--colourways",
        default="",
        help='comma-separated colourway names, or "default" for the first 8, '
             'or "none". Outputs are previews, not photographs of stock.',
    )
    ap.add_argument(
        "--restore",
        default="auto",
        choices=["auto", "always", "never"],
        help="restoration layer: auto restores only sources below the quality floor",
    )
    ap.add_argument(
        "--alpha",
        type=Path,
        default=None,
        help="use this alpha PNG verbatim instead of matting (FR-2.5 escape hatch)",
    )
    ap.add_argument(
        "--fresh-matte",
        action="store_true",
        help="ignore the cached alpha and pay for the matte again",
    )
    ap.add_argument("--list-colourways", action="store_true")
    ap.add_argument(
        "--clean-work",
        nargs="?",
        type=int,
        const=10,
        metavar="KEEP",
        help="delete old work/ job directories, keeping the KEEP most recent "
             "(default 10). work/ is scratch — everything in it is regenerable",
    )
    ap.add_argument("--dry-run", action="store_true", help="with --clean-work, report only")
    a = ap.parse_args(argv)

    if a.clean_work is not None:
        from .pipeline import clean_work, work_usage
        n, total = work_usage()
        print(f"  work/: {n} job directories, {total / 1e6:.0f} MB")
        r = clean_work(a.clean_work, dry_run=a.dry_run)
        verb = "would remove" if a.dry_run else "removed"
        print(f"  {verb} {r['removed']}, kept {r['kept']}, "
              f"{'would free' if a.dry_run else 'freed'} {r['freed_bytes'] / 1e6:.0f} MB")
        return 0

    if a.list_colourways:
        for c in recolour.PALETTE:
            print(f"  {c.name:<14} {c.hex}  {c.label}")
        return 0

    if a.health:
        print(get_backend(a.backend).health())
        return 0

    if a.colourways in ("default", "all"):
        ways = recolour.DEFAULT_COLOURWAYS if a.colourways == "default" else [
            c.name for c in recolour.PALETTE
        ]
    elif a.colourways in ("", "none"):
        ways = []
    else:
        ways = [w.strip() for w in a.colourways.split(",") if w.strip()]
        for w in ways:
            recolour.by_name(w)  # fail fast on a typo

    if a.path:
        fam = FOLDER_TO_FAMILY.get(a.path.parent.name, Family.FLOWER_JEWELLERY)
        jobs = [(a.path, fam)]
    else:
        jobs = find_sources(Family(a.family) if a.family else None, a.limit)

    if not jobs:
        print("no source images found", file=sys.stderr)
        return 1

    print(f"{len(jobs)} image(s), backend={a.backend}, work dir={WORK_DIR}\n")
    ok = failed = 0
    t0 = time.perf_counter()

    for i, (path, fam) in enumerate(jobs, 1):
        graph, material = FAMILY_DEFAULTS[fam]
        if a.graph:
            graph = Graph(a.graph)
        if a.material:
            material = MaterialClass(a.material)
        bg = a.background or (
            "teak_doorway" if graph is Graph.DECOR else "ivory_studio"
        )
        if bg not in backgrounds.PRESETS:
            print(f"unknown background {bg!r}; have {sorted(backgrounds.PRESETS)}")
            return 2

        cfg = JobConfig(
            graph=graph,
            material=material,
            background=bg,
            presets=[p.strip() for p in a.presets.split(",") if p.strip()],
            restore={"auto": "auto", "always": True, "never": False}[a.restore],
            colourways=list(ways),
            reuse_alpha=not a.fresh_matte,
            alpha_override=a.alpha,
        )
        print(f"[{i}/{len(jobs)}] {path.name}  ({fam.value} -> {graph.value}, {bg})")
        try:
            m = run_one(path, cfg, a.backend)
        except NotImplementedError as exc:
            print(f"    skipped: {exc}\n")
            continue

        for g in m.gates:
            mark = "pass" if g.passed else "FAIL"
            print(f"    gate {g.name:<18} {mark}  {g.value}")
        for w in m.warnings[:2]:
            print(f"    warn: {w[:150]}")

        if m.status == "ok":
            ok += 1
            n_cw = len([k for k in m.outputs if "colourway" in k])
            if n_cw:
                print(f"    + {n_cw} colourway previews")
            print(f"    -> {', '.join(Path(p).name for p in m.outputs)}  ({m.total_seconds:.1f}s)\n")
        else:
            failed += 1
            note = next((s.note for s in m.stages if s.status == "failed"), "")
            print(f"    FAILED: {note[:200]}\n")

    print(f"{ok} ok, {failed} failed, {time.perf_counter() - t0:.1f}s total")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
