"""Gradio operator UI (FR-9).

Runs on the operator's machine and calls Modal for the one stage that needs a
GPU. Every intermediate is shown, because the failure mode that actually
happens is a bad matte three stages before the thing that looks wrong.

    $env:PYTHONPATH="src"
    .venv\\Scripts\\python.exe -m imgaug.ui
"""

from __future__ import annotations

import uuid
from pathlib import Path

import gradio as gr
from PIL import Image

from . import (  # noqa: F401 — importing stages registers them
    backgrounds, maskedit_ui, operator_ui, stages, theme,
)
from .backends import available, get_backend
from .config import (
    FAMILY_DEFAULTS,
    FOLDER_TO_FAMILY,
    PHOTOS_DIR,
    EXPORT_PRESETS,
    Family,
    Graph,
    JobConfig,
    MaterialClass,
)
from .graphs import stages_for
from .pipeline import ArtifactStore, Context, JobManifest, PipelineRunner


def _sources() -> list[tuple[str, str]]:
    """`(label, path)` pairs for a dropdown.

    The label is the folder and filename, not the absolute path. A dropdown
    showing `E:\\Claude Workspace\\Business 1\\Image Augmentation\\Busin…`
    truncates before it reaches the only part that identifies the photograph.

    Photographs sitting loose at the top of `Business 1 Photos/` are included.
    They were invisible before — this walker only descended into the three
    known family folders, so six of the 181 could not be selected at all.
    """
    out: list[tuple[str, str]] = []
    for folder in FOLDER_TO_FAMILY:
        d = PHOTOS_DIR / folder
        if d.is_dir():
            out += [
                (f"{folder} / {p.name}", str(p))
                for p in sorted(d.iterdir())
                if p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}
            ]
    if PHOTOS_DIR.is_dir():
        out += [
            (f"(unfiled) / {p.name}", str(p))
            for p in sorted(PHOTOS_DIR.iterdir())
            if p.is_file() and p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}
        ]
    return out


def run(
    image_path: str,
    family: str,
    graph: str,
    material: str,
    background: str,
    presets: list[str],
    backend: str,
    progress=gr.Progress(),
):
    if not image_path:
        raise gr.Error("Pick a source photograph first.")
    path = Path(image_path)

    cfg = JobConfig(
        graph=Graph(graph),
        material=MaterialClass(material),
        background=background,
        presets=presets or ["square"],
    )
    job_id = f"ui-{path.stem.replace(' ', '-').lower()[:32]}-{uuid.uuid4().hex[:6]}"
    store = ArtifactStore(job_id)
    manifest = JobManifest(
        job_id=job_id, source=str(path),
        config={"graph": graph, "material": material, "background": background},
    )
    ctx = Context(job_id=job_id, source_path=path, cfg=cfg, store=store, manifest=manifest)
    ctx.extra["backend"] = backend

    try:
        names = stages_for(cfg.graph)
    except NotImplementedError as exc:
        raise gr.Error(str(exc)) from None

    def on_progress(name: str, i: int, n: int) -> None:
        progress((i - 1) / n, desc=f"{name} ({i}/{n})")

    m = PipelineRunner().run(ctx, names, on_progress)
    m.write(store.dir / "manifest.json")

    gallery = [(a.path, f"{a.stage} · {a.name}") for a in m.artifacts if a.kind in {"image", "mask"}]
    finals = [Image.open(p) for p in m.outputs] if m.outputs else []

    if m.status != "ok":
        note = next((s.note for s in m.stages if s.status == "failed"), "unknown")
        report = f"### Failed\n\n```\n{note}\n```"
        return finals, gallery, report

    lines = [f"### {'Passed' if m.passed else 'Completed with gate failures'}",
             "", f"`{m.job_id}` · backend **{m.backend}** · {m.total_seconds:.1f}s", "",
             "| Gate | Result | Value | Threshold |", "|---|---|---|---|"]
    for g in m.gates:
        lines.append(f"| {g.name} | {'pass' if g.passed else '**FAIL**'} | {g.value} | {g.threshold} |")
    lines += ["", "| Stage | Seconds |", "|---|---|"]
    for s in m.stages:
        lines.append(f"| {s.name} | {s.seconds:.2f} |")
    if m.warnings:
        lines += ["", "**Warnings**", ""] + [f"- {w}" for w in m.warnings if len(w) < 400]

    return finals, gallery, "\n".join(lines)


def sync_family(family: str):
    graph, material = FAMILY_DEFAULTS[Family(family)]
    opts = backgrounds.presets_for(graph.value) or list(backgrounds.PRESETS)
    return (
        gr.update(value=graph.value),
        gr.update(value=material.value),
        gr.update(choices=opts, value=opts[0]),
    )


def build_pipeline_tab(srcs: list[tuple[str, str]]) -> None:
    with gr.Row():
        with gr.Column(scale=2):
            src = gr.Dropdown(
                srcs, label="Source photograph",
                value=srcs[0][1] if srcs else None, filterable=True,
            )
            with gr.Row():
                family = gr.Radio(
                    [f.value for f in Family],
                    value=Family.FLOWER_JEWELLERY.value, label="Family",
                )
            with gr.Row():
                graph = gr.Dropdown(
                    [g.value for g in Graph], value=Graph.FLAT_LAY.value, label="Graph",
                )
                bg = gr.Dropdown(
                    backgrounds.presets_for("flat_lay"), value="ivory_studio",
                    label="Backdrop",
                )
            with gr.Row():
                backend = gr.Radio(available(), value="local_cpu", label="Matting backend")
            go = gr.Button("Run pipeline", variant="primary", size="lg")

            with gr.Accordion("More settings", open=False):
                material = gr.Dropdown(
                    [m.value for m in MaterialClass], value=MaterialClass.FLORAL.value,
                    label="Material class (drives relighting)",
                )
                presets = gr.CheckboxGroup(
                    list(EXPORT_PRESETS), value=["square", "portrait_4x5"],
                    label="Export presets",
                )
                upload = gr.Image(label="…or upload a photograph", type="filepath", height=150)

        with gr.Column(scale=3):
            # A real heading rather than Gradio's floating label badge, which
            # renders as a filled chip over the top-left corner of the frame
            # and reads as louder than the images underneath it.
            gr.Markdown("#### Exports")
            finals = gr.Gallery(
                show_label=False, height=400, columns=2,
                elem_classes=["thin-gallery"],
            )
            report = gr.Markdown()

    with gr.Accordion("Every intermediate artifact", open=False):
        arts = gr.Gallery(show_label=False, height=300, columns=5)

    family.change(sync_family, family, [graph, material, bg])
    upload.change(lambda p: gr.update(value=p) if p else gr.update(), upload, src)
    go.click(
        run,
        [src, family, graph, material, bg, presets, backend],
        [finals, arts, report],
    )


def build() -> gr.Blocks:
    srcs = _sources()
    with gr.Blocks(
        title="Image Augmentation — Business 1",
        css=theme.CSS,
        js=theme.FORCE_LIGHT,
    ) as demo:
        gr.Markdown(
            "# Image Augmentation\n"
            "Product photo in, composited catalogue image out. "
            "Matting is the only stage that needs a GPU; everything else runs here."
        )
        with gr.Tabs():
            with gr.Tab("Operator"):
                operator_ui.build_tab()
            with gr.Tab("Correct a matte"):
                maskedit_ui.build_tab(srcs)
            with gr.Tab("Run one (advanced)"):
                build_pipeline_tab(srcs)
    return demo


def main() -> None:
    build().launch(inbrowser=True, theme=theme.theme())


if __name__ == "__main__":
    main()
