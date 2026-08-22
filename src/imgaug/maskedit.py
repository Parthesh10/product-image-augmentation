"""FR-2.5 — manual mask correction.

The requirement calls this "the escape hatch that makes the pipeline usable in
production", and puts the number at roughly one image in ten. That ratio is
what decides the design: this is not a retouching tool, it is a way to fix two
specific failures fast and get back to the batch.

The two failures, from the matte artifacts in `work/`:

- the model drops a thin dangling element — a latkan, a chain, a loose thread
- the model keeps a piece of the old background, usually where the surface
  under the product is close to the product's own colour

So: one brush, two colours. Green adds to the matte, red erases from it.
Nothing else. A tool with a dozen controls would take longer to learn than the
ten percent of images justify.

**Strokes are feathered, not stamped.** A hard-edged brush would punch a
binary hole in a matte the rest of the pipeline built specifically to have
soft edges (FR-2.2), and the composite would show a stair-stepped outline
against the backdrop wherever the operator painted. A one-pixel feather on the
stroke boundary keeps the correction in the same family as the matte around
it. `feather_px=0` is available for the case where you genuinely want a hard
cut, but it is not the default.

The corrected alpha goes back into `alphacache` under the source's own key, in
the corrected namespace, where it shadows the model's version and survives
later automatic runs. Correcting a matte is therefore a permanent decision
about that photograph rather than a property of one job.
"""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageFilter

from . import alphacache

#: Stroke colours. Green adds, red erases — chosen because they read correctly
#: on the desaturated matte preview, where a blue or yellow brush does not.
ADD_RGB = (0, 200, 0)
ERASE_RGB = (220, 0, 0)


def preview(source: Image.Image, alpha: np.ndarray, tint: float = 0.55) -> Image.Image:
    """What the operator paints on: the product, with everything the matte
    calls background pushed toward magenta.

    A checkerboard is the usual idiom for transparency, but it competes with
    the product's own texture at the exact edge you are trying to judge.
    A flat out-of-gamut tint does not appear in any of these photographs, so
    anything magenta is unambiguously "the matte dropped this".
    """
    rgb = np.asarray(source.convert("RGB"), dtype=np.float32) / 255.0
    a = np.clip(np.asarray(alpha, dtype=np.float32), 0, 1)[..., None]
    magenta = np.array([1.0, 0.0, 0.85], dtype=np.float32)
    out = rgb * a + (rgb * (1 - tint) + magenta * tint) * (1 - a)
    return Image.fromarray((np.clip(out, 0, 1) * 255).astype(np.uint8), "RGB")


def _stroke_masks(layer: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Split one painted RGBA layer into (add, erase) coverage in [0,1].

    Classifies by which of red/green dominates rather than by exact colour
    equality: the editor antialiases stroke edges and blends overlapping
    strokes, so an exact match would miss most of the boundary pixels — the
    ones that matter.
    """
    if layer.ndim != 3 or layer.shape[2] < 4:
        raise ValueError(f"expected an RGBA layer, got shape {layer.shape}")
    arr = layer.astype(np.float32)
    cover = arr[..., 3] / 255.0
    r, g = arr[..., 0], arr[..., 1]
    painted = cover > 0.02
    add = np.where(painted & (g > r), cover, 0.0)
    erase = np.where(painted & (r >= g), cover, 0.0)
    return add, erase


def _feather(mask: np.ndarray, px: float) -> np.ndarray:
    if px <= 0:
        return mask
    im = Image.fromarray((np.clip(mask, 0, 1) * 255).astype(np.uint8), "L")
    im = im.filter(ImageFilter.GaussianBlur(radius=px))
    return np.asarray(im, dtype=np.float32) / 255.0


def apply_edit(
    alpha: np.ndarray,
    layers: list[np.ndarray] | np.ndarray | None,
    *,
    feather_px: float = 1.0,
) -> np.ndarray:
    """Return `alpha` with the painted strokes applied.

    Erase is applied after add, so scrubbing back over a mistake does what the
    operator expects rather than depending on which stroke came first.
    """
    if layers is None:
        return np.clip(np.asarray(alpha, dtype=np.float32), 0, 1)
    if isinstance(layers, np.ndarray):
        layers = [layers]

    out = np.clip(np.asarray(alpha, dtype=np.float32), 0, 1).copy()
    for layer in layers:
        if layer is None:
            continue
        add, erase = _stroke_masks(np.asarray(layer))
        if add.shape != out.shape:
            raise ValueError(f"layer {add.shape} does not match alpha {out.shape}")
        add, erase = _feather(add, feather_px), _feather(erase, feather_px)
        out = np.clip(out + add * (1.0 - out), 0, 1)
        out = np.clip(out * (1.0 - erase), 0, 1)
    return out


def save_corrected(key: str, alpha: np.ndarray) -> str:
    """Persist a corrected matte so every later run of this source uses it."""
    return str(alphacache.store(key, alpha, corrected=True))


def edit_summary(before: np.ndarray, after: np.ndarray) -> str:
    """One line describing what the edit actually changed.

    Shown after saving because the operator is about to leave this screen and
    trust the result. "Saved" alone does not tell them whether the brush was
    over the region they thought it was.
    """
    b = np.clip(np.asarray(before, np.float32), 0, 1)
    a = np.clip(np.asarray(after, np.float32), 0, 1)
    d = a - b
    gained = float((d > 0.02).sum())
    lost = float((d < -0.02).sum())
    total = float(b.size)
    return (
        f"{gained / total:.2%} of the frame added, {lost / total:.2%} erased; "
        f"matte coverage {b.mean():.1%} -> {a.mean():.1%}"
    )
