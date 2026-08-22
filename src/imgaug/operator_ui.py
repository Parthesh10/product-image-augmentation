"""The operator loop — §E.1: pick, generate, compare, retry, file.

This is the tab that makes the project a tool rather than a demo. The pipeline
tab can already run a graph and show every intermediate; what it cannot do is
the part the operator actually needs — produce several options, let them
choose, and put the winner somewhere the storefront can find it.

The loop:

    unprocessed photo -> generate 4 candidates -> compare
                      -> not happy? generate again, or change the settings
                      -> happy? pick one, name it, file it into a category
                      -> not a product at all? reject it, with a reason

**Operations are shown as a pipeline, not a checklist (R5).** The order is
fixed and some entries depend on others — colourways need a matte — so an
unordered set of tick-boxes would invite combinations that cannot run. What is
offered is the spine with toggles on the stages that are genuinely optional.

**"Mock on a model" is shown disabled, with its reason (R4).** It is M2b, and
it is gated on a wrist plate library that does not exist. A silently missing
option gets asked about repeatedly; a disabled one that says why answers the
question itself.

**Nothing here writes into the storefront (R7).** Filing lands in
`library/approved/`. Copying that into `jwelery-business/` is a separate,
explicit step, so a half-finished experiment cannot reach a deploy.
"""

from __future__ import annotations

from pathlib import Path

import gradio as gr
from PIL import Image, ImageOps

from . import backgrounds, candidates, library
from .backends import available
from .config import FAMILY_DEFAULTS, THRESHOLDS, Family, Graph, JobConfig, MaterialClass

_DISABLED_OPS = {
    "Mock on a model": (
        "M2b. Needs forearm landmarks, per-bangle occlusion and stack "
        "ordering, and is gated on a wrist plate library that does not exist "
        "yet. Bangles can still be run flat-lay for a clean cut-out."
    ),
    "Diffusion backdrop": (
        "The DiffusionBackground seam exists but raises today. The nine "
        "procedural backdrops are what is available."
    ),
}


def _queue_choices() -> list[tuple[str, str]]:
    """Unprocessed photographs, worst problems flagged in the label.

    The resolution is in the label because 37 of the 180 cannot be rendered at
    all, and finding that out only after waiting for a generate is a waste of
    the operator's time.
    """
    out = []
    for p in sorted(library.unprocessed(), key=lambda x: (x.family or "~", x.filename)):
        try:
            size = ImageOps.exif_transpose(Image.open(p.path)).size
            short = min(size)
        except Exception:
            out.append((f"[unreadable] {p.filename}", p.sha))
            continue
        if short < THRESHOLDS.min_short_edge_reject:
            mark = f"[TOO SMALL {short}px]"
        elif short < THRESHOLDS.min_short_edge_warn:
            mark = f"[{short}px]"
        else:
            mark = ""
        out.append((f"{p.family or '(unfiled)'} · {p.filename[:38]} {mark}".strip(), p.sha))
    return out


def _cfg(family: str, graph: str, material: str, backdrop: str, restore: bool) -> JobConfig:
    return JobConfig(
        graph=Graph(graph),
        material=MaterialClass(material),
        background=backdrop,
        presets=["square", "portrait_4x5"],
        restore=True if restore else False,
        colourways=[],
    )


def load_photo(sha: str):
    if not sha:
        raise gr.Error("Pick a photograph from the queue.")
    p = library.get(sha)
    if p is None:
        raise gr.Error("That photograph is no longer in the index.")
    im = ImageOps.exif_transpose(Image.open(p.path)).convert("RGB")
    short = min(im.size)

    lines = [f"**{p.filename}**", "", f"{im.size[0]} x {im.size[1]} px · family `{p.family or 'unset'}`"]
    if short < THRESHOLDS.min_short_edge_reject:
        lines += [
            "",
            f"**This photograph cannot be rendered.** Its short edge is {short}px, "
            f"below the {THRESHOLDS.min_short_edge_reject}px floor, and ingest will "
            "refuse it. Restoration cannot help — it infers detail, it does not "
            "recover it, and ingest rejects this before restoration would run. "
            "The original off the phone would.",
        ]
    elif short < THRESHOLDS.min_short_edge_warn:
        lines += ["", f"Short edge {short}px is under {THRESHOLDS.min_short_edge_warn}px. It will run, with a warning."]

    fam = p.family or Family.FLOWER_JEWELLERY.value
    graph, material = FAMILY_DEFAULTS[Family(fam)]
    cats = library.FAMILY_CATEGORIES.get(fam, library.CATEGORIES)
    ordered = cats + [c for c in library.CATEGORIES if c not in cats]

    return (
        im,
        "\n".join(lines),
        gr.update(value=fam),
        gr.update(value=graph.value),
        gr.update(value=material.value),
        gr.update(choices=ordered, value=ordered[0]),
        [],
        gr.update(choices=[], value=None),
    )


def generate(sha, family, graph, material, backdrop, restore, backend, n, progress=gr.Progress()):
    if not sha:
        raise gr.Error("Pick a photograph first.")
    photo = library.get(sha)
    cfg = _cfg(family, graph, material, backdrop, restore)

    def step(run_id, i, total, var):
        progress((i - 1) / total, desc=f"{run_id} of {total} — {var.name}")

    cands = candidates.generate(
        photo.path, cfg, backend, sha=sha, n=int(n), on_step=step
    )

    failed = [c for c in cands if c.error]
    if failed and len(cands) == 1:
        raise gr.Error(failed[0].error)

    gallery, choices = [], []
    for c in cands:
        for img in c.exports:
            gallery.append((str(img), f"{c.run_id} · {c.label[:70]}"))
        if c.exports:
            choices.append((c.label[:90], c.run_id))

    lines = ["| Run | Backdrop | ΔE2000 | Gates | Seconds |", "|---|---|---|---|---|"]
    for c in cands:
        de = c.gates.get("colour_fidelity", "—")
        mark = "pass" if c.passed else ("error" if c.error else "**FAIL**")
        lines.append(
            f"| {c.run_id} | {c.variation.backdrop or backdrop} | {de} | {mark} | {c.seconds:.0f} |"
        )
    lines += ["", "_Not happy? Press Generate again for a fresh set, or change the backdrop and settings above._"]

    return gallery, gr.update(choices=choices, value=choices[0][1] if choices else None), "\n".join(lines)


def file_it(sha, run_id, category, name):
    if not sha:
        raise gr.Error("Pick a photograph first.")
    if not run_id:
        raise gr.Error("Generate some candidates and choose one first.")
    if not name or not name.strip():
        raise gr.Error("Give the product a name — it becomes the folder and the storefront slug.")

    run_dir = candidates.candidates_dir(sha) / run_id
    selected = sorted(p for p in run_dir.glob("*") if p.is_file())
    if not selected:
        raise gr.Error(f"{run_id} has no renders on disk.")

    dest = library.approve(
        sha, category, name.strip(), selected, run_id=run_id,
        # R6 — provenance travels with the file. These renders are composites
        # of a real photograph, so they are not previews; a colourway filed
        # later would carry is_preview=True and derived_from here instead.
        provenance={"is_preview": False, "derived_from": str(run_dir)},
    )
    return (
        f"Filed **{name.strip()}** into `{category}`.\n\n`{dest}`\n\n"
        f"{len(selected)} render(s) copied. The original stayed in `incoming/`. "
        "Nothing was written into the storefront — that is a separate sync step (R7).",
        gr.update(choices=_queue_choices(), value=None),
    )


def reject_it(sha, reason):
    if not sha:
        raise gr.Error("Pick a photograph first.")
    if not reason or not reason.strip():
        raise gr.Error(
            "A rejection needs a reason. Six months from now, 'rejected' with no "
            "reason is indistinguishable from 'not got to yet'."
        )
    p = library.reject(sha, reason.strip())
    return (
        f"Rejected **{p.filename}** — {p.reason}\n\nThe file has not moved.",
        gr.update(choices=_queue_choices(), value=None),
    )


def build_tab() -> None:
    counts = library.counts()
    gr.Markdown(
        f"### The queue\n"
        f"{counts.get('new', 0)} waiting · {counts.get('approved', 0)} filed · "
        f"{counts.get('rejected', 0)} rejected. "
        f"Pick one, generate a few options, choose the best, file it."
    )

    with gr.Row():
        # ---------------------------------------------------------- left
        with gr.Column(scale=2):
            queue = gr.Dropdown(
                _queue_choices(), label="Unprocessed", filterable=True, value=None
            )
            refresh = gr.Button("Refresh queue", size="sm")
            preview = gr.Image(show_label=False, height=240)
            info = gr.Markdown()

            gr.Markdown("#### Operations")
            gr.Markdown(
                "The spine runs in a fixed order. Only the optional stages "
                "have switches.",
                elem_classes=["note-box"],
            )
            family = gr.Radio([f.value for f in Family], label="Family", value=None)
            graph = gr.Dropdown([g.value for g in Graph], label="Graph")
            material = gr.Dropdown([m.value for m in MaterialClass], label="Material")
            backdrop = gr.Dropdown(
                list(backgrounds.PRESETS), value="ivory_studio", label="Backdrop"
            )
            restore = gr.Checkbox(label="Restore first (slow, for small sources)", value=False)
            backend = gr.Radio(available(), value="local_cpu", label="Matting backend")
            n = gr.Slider(1, 6, value=4, step=1, label="How many candidates")

            # R4 — disabled with the reason visible, not hidden.
            for label, why in _DISABLED_OPS.items():
                gr.Checkbox(label=label, value=False, interactive=False, info=why)

            go = gr.Button("Generate candidates", variant="primary", size="lg")

        # ---------------------------------------------------------- right
        with gr.Column(scale=3):
            gr.Markdown("#### Candidates")
            gallery = gr.Gallery(show_label=False, height=430, columns=2)
            table = gr.Markdown()

            gr.Markdown("#### Choose and file")
            pick = gr.Radio([], label="Which one?")
            with gr.Row():
                category = gr.Dropdown(library.CATEGORIES, label="Category")
                name = gr.Textbox(label="Product name", placeholder="Peach Rose Latkan Chooda")
            with gr.Row():
                approve_btn = gr.Button("File into the catalogue", variant="primary")
                reject_btn = gr.Button("Reject this photograph", variant="stop")
            reason = gr.Textbox(
                label="Rejection reason",
                placeholder="another vendor's Item No. watermark / shows a customer's face / duplicate",
            )
            result = gr.Markdown()

    sha = gr.State("")

    queue.change(lambda v: v or "", queue, sha).then(
        load_photo, sha,
        [preview, info, family, graph, material, category, gallery, pick],
    )
    refresh.click(lambda: gr.update(choices=_queue_choices(), value=None), None, queue)
    go.click(
        generate,
        [sha, family, graph, material, backdrop, restore, backend, n],
        [gallery, pick, table],
    )
    approve_btn.click(file_it, [sha, pick, category, name], [result, queue])
    reject_btn.click(reject_it, [sha, reason], [result, queue])
