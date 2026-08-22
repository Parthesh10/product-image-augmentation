"""Generate a set of candidate renders for one photograph — §E.1(4), R1, R2.

The operator's loop is "show me a few, I'll pick one". This is the part that
produces the few.

**One matte, N renders.** Every variation runs the full graph, but matting is
the only billable stage and `alphacache` keys it on the source pixels, so the
first candidate pays for it and the rest do not. That is R2, and it is what
makes a set of four cost one GPU call rather than four. Measured on
`local_cpu`: the first candidate is ~90 s, each one after it ~14 s.

Candidates are staged under `library/candidates/<sha8>/run-NN/` rather than in
the product folder, because the product folder does not exist yet — a
photograph has no category or slug until someone approves it. Approving copies
the chosen renders across; nothing is moved, and the rejected candidates stay
on disk, which is §E.2's "everything generated, kept".
"""

from __future__ import annotations

import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path

from . import backgrounds, library, stages, variations  # noqa: F401 — importing registers the stages
from .config import JobConfig
from .graphs import stages_for
from .pipeline import ArtifactStore, Context, JobManifest, PipelineRunner
from .variations import Variation


@dataclass
class Candidate:
    """One render, and enough context to choose it or throw it away."""

    run_id: str
    variation: Variation
    exports: list[Path]
    passed: bool
    gates: dict[str, float]
    warnings: list[str]
    seconds: float
    #: Why this candidate has no images, when a stage failed outright rather
    #: than a gate coming in over budget. Without it the operator gets a blank
    #: card and no way to tell a crash from a slow render.
    error: str | None = None

    @property
    def label(self) -> str:
        if self.error:
            return f"{self.variation.name} — could not render: {self.error}"
        mark = "pass" if self.passed else "FAILED GATES"
        return f"{self.variation.name} — {self.variation.describe()} [{mark}]"


def candidates_dir(sha: str) -> Path:
    return library.LIBRARY / "candidates" / sha[:8]


def generate(
    source: Path,
    cfg: JobConfig,
    backend: str,
    *,
    sha: str,
    n: int = 4,
    base: Variation | None = None,
    on_step=None,
) -> list[Candidate]:
    """Render `n` variations of one photograph.

    A candidate that fails its gates is returned rather than dropped. The
    operator is the one who decides whether a ΔE of 3.1 matters for this
    piece, and hiding the failure would leave them wondering why only three of
    the four they asked for came back.
    """
    pool = backgrounds.presets_for(cfg.graph.value) or list(backgrounds.PRESETS)
    var_set = variations.make_set(cfg.graph, pool, n, base=base)

    root = candidates_dir(sha)
    root.mkdir(parents=True, exist_ok=True)

    out: list[Candidate] = []
    for i, var in enumerate(var_set, start=1):
        run_id = f"run-{i:02d}"
        if on_step:
            on_step(run_id, i, len(var_set), var)

        job_id = f"cand-{sha[:8]}-{run_id}-{uuid.uuid4().hex[:4]}"
        store = ArtifactStore(job_id)
        manifest = JobManifest(
            job_id=job_id,
            source=str(source),
            config={
                "graph": cfg.graph.value,
                "material": cfg.material.value,
                "background": var.backdrop or cfg.background,
                "presets": cfg.presets,
                "variation": var.name,
            },
            profile=cfg.profile,
        )
        ctx = Context(
            job_id=job_id, source_path=source, cfg=cfg, store=store, manifest=manifest
        )
        ctx.extra["backend"] = backend
        ctx.extra["variation"] = var

        m = PipelineRunner().run(ctx, stages_for(cfg.graph))
        m.write(store.dir / "manifest.json")

        run_dir = root / run_id
        if run_dir.exists():
            shutil.rmtree(run_dir)
        run_dir.mkdir(parents=True)

        exports = []
        for p in m.outputs:
            dest = run_dir / Path(p).name
            shutil.copy2(p, dest)
            exports.append(dest)

        error = None
        if m.status != "ok":
            error = next(
                (s.note for s in m.stages if s.status == "failed" and s.note),
                "the run failed without recording a reason",
            )

        out.append(
            Candidate(
                run_id=run_id,
                variation=var.for_graph(cfg.graph),
                exports=exports,
                passed=bool(m.passed) and m.status == "ok",
                gates={g.name: g.value for g in m.gates},
                warnings=list(m.warnings),
                seconds=float(m.total_seconds),
                error=error,
            )
        )
        # A source the pipeline refuses outright fails identically for every
        # variation — it is a property of the photograph, not of the backdrop.
        # Rendering the other three to watch them fail the same way wastes the
        # operator's time and tells them nothing new.
        if error and i == 1:
            break
    return out


def clear(sha: str) -> None:
    """Throw away every candidate for one photograph."""
    d = candidates_dir(sha)
    if d.exists():
        shutil.rmtree(d)
