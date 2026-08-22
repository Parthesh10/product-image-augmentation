"""FR-2.5 in the UI — the brush, wired to the cache.

Kept in its own module rather than inside `ui.py` for two reasons. The first
is that `ui.py` is superseded by the operator UI specified in TASK.md §E, and
this tab is the part of it that survives that rewrite intact — the correction
loop is the same whatever picks the photograph. The second is that the pure
logic in `maskedit` is tested headlessly, and keeping the Gradio wiring
separate stops the two getting tangled.
"""

from __future__ import annotations

import gradio as gr
import numpy as np
from PIL import Image

from . import alphacache, maskedit
from .backends import available, get_backend


def _hex(t: tuple[int, int, int]) -> str:
    return "#%02x%02x%02x" % t


def load_matte(image_path: str, backend_name: str):
    """Fetch the matte for this photo and hand it to the brush.

    Goes through the same cache the pipeline uses, so a matte corrected here
    is the matte the next run gets, and opening this tab on an already
    processed photograph costs nothing.
    """
    if not image_path:
        raise gr.Error("Pick a source photograph first.")
    src = Image.open(image_path).convert("RGB")
    backend = get_backend(backend_name)
    key = alphacache.source_key(src, backend.name, getattr(backend, "infer_size", 1024))

    hit = alphacache.load(key)
    if hit is None:
        gr.Info(f"No cached matte for this photo — running {backend.name}.")
        alpha = backend.matte(src)
        if alpha.shape[:2] != (src.size[1], src.size[0]):
            alpha = (
                np.asarray(
                    Image.fromarray(alphacache.to_u8(alpha), "L").resize(
                        src.size, Image.LANCZOS
                    ),
                    dtype=np.float32,
                )
                / 255.0
            )
        alphacache.store(key, alpha)
        note = f"Computed a fresh matte on **{backend.name}** and cached it."
    else:
        alpha, corrected = hit
        note = (
            "Loaded the **hand-corrected** matte for this photograph."
            if corrected
            else "Loaded the cached matte. No GPU call."
        )

    body = "\n\n".join(
        [
            note,
            "Magenta is what the matte drops. Paint **green** to add it back, "
            "**red** to remove more.",
            f"Coverage now **{float(alpha.mean()):.1%}**.",
        ]
    )
    return (
        {"background": maskedit.preview(src, alpha), "layers": [], "composite": None},
        key,
        alpha,
        body,
    )


def apply_strokes(edit, image_path: str, base_alpha, feather: float):
    if base_alpha is None:
        raise gr.Error("Load a matte first.")
    if not edit or not edit.get("layers"):
        raise gr.Error("Nothing painted yet.")
    src = Image.open(image_path).convert("RGB")
    layers = [np.asarray(layer) for layer in edit["layers"] if layer is not None]
    fixed = maskedit.apply_edit(base_alpha, layers, feather_px=feather)
    return maskedit.preview(src, fixed), fixed, maskedit.edit_summary(base_alpha, fixed)


def save_correction(key: str, fixed_alpha):
    if not key or fixed_alpha is None:
        raise gr.Error("Apply an edit before saving it.")
    path = maskedit.save_corrected(key, fixed_alpha)
    return "\n\n".join(
        [
            "Saved. Every later run of this photograph uses this matte now, and "
            "an automatic re-matte will not overwrite it.",
            f"`{path}`",
        ]
    )


def build_tab(srcs: list[tuple[str, str]]) -> None:
    """Roughly one image in ten needs this; the rest never open the tab."""
    gr.Markdown(
        "### Correct a matte by hand\n\n"
        "For the ~10% the model gets wrong: a dropped latkan, or a piece of the "
        "old background it kept because the surface was close to the product's "
        "own colour. Green adds, red erases. The correction is saved against "
        "the **photograph**, not against one job."
    )
    key_state = gr.State("")
    base_state = gr.State(None)
    fixed_state = gr.State(None)

    with gr.Row():
        with gr.Column(scale=1):
            src = gr.Dropdown(
                srcs, label="Photograph",
                value=srcs[0][1] if srcs else None, filterable=True,
            )
            backend = gr.Radio(available(), value="local_cpu", label="Matting backend")
            load = gr.Button("Load matte", variant="primary")
            feather = gr.Slider(
                0,
                4,
                value=1.0,
                step=0.5,
                label="Stroke feather (px)",
                info=(
                    "0 is a hard cut. The matte has soft edges by design, and "
                    "matching them avoids a stair-stepped outline in the composite."
                ),
            )
            apply = gr.Button("Apply strokes")
            save = gr.Button("Save correction", variant="stop")
            note = gr.Markdown()
        with gr.Column(scale=2):
            gr.Markdown("#### Paint here — green adds, red erases")
            editor = gr.ImageEditor(
                show_label=False,
                type="numpy",
                image_mode="RGBA",
                sources=(),
                transforms=(),
                layers=False,
                brush=gr.Brush(
                    colors=[_hex(maskedit.ADD_RGB), _hex(maskedit.ERASE_RGB)],
                    default_color=_hex(maskedit.ADD_RGB),
                    color_mode="fixed",
                ),
                eraser=gr.Eraser(),
                height=520,
            )
            gr.Markdown("#### Corrected matte preview")
            result = gr.Image(show_label=False, height=320)

    load.click(load_matte, [src, backend], [editor, key_state, base_state, note])
    apply.click(
        apply_strokes,
        [editor, src, base_state, feather],
        [result, fixed_state, note],
    )
    save.click(save_correction, [key_state, fixed_state], [note])
