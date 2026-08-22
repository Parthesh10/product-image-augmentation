"""Procedural backdrop library (FR-3).

These are generated arithmetically rather than diffused. That is a deliberate
starting point, not a limitation of ambition:

  - It runs in ~50 ms on any CPU, so the pipeline works today with no weights
    to download and nothing to bill for.
  - A backdrop for a flat-lay is a lit surface with a falloff and a vignette.
    That is what catalogue photography actually is, and it is describable in
    closed form. Diffusion is the right tool for a *scene*; it is an expensive
    way to make a gradient.
  - It is deterministic. The same preset gives the same backdrop every time,
    so a catalogue looks like a catalogue instead of like 37 different rooms.

`DiffusionBackground` is the seam for when a real scene is wanted — a doorway
with actual architecture rather than a suggested one. It raises until weights
are wired up, so the interface exists and the cost does not.

All compositing arithmetic happens in linear light and is encoded to sRGB
once, at the end. Blending gradients in gamma space is what makes cheap
backdrops look plasticky.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from PIL import Image

from .color import linear_to_srgb, srgb_to_linear


def _hex(c: str) -> np.ndarray:
    c = c.lstrip("#")
    return np.array([int(c[i : i + 2], 16) / 255 for i in (0, 2, 4)], dtype=np.float32)


def _grid(w: int, h: int) -> tuple[np.ndarray, np.ndarray]:
    """Normalised coordinates, aspect-corrected so circles stay circular."""
    ar = w / h
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    return (x / w - 0.5) * 2 * ar, (y / h - 0.5) * 2


def _grain(w: int, h: int, amount: float, seed: int) -> np.ndarray:
    """A little noise. Smooth 8-bit gradients band visibly on a phone screen;
    noise below the quantisation step dithers it away for free."""
    rng = np.random.default_rng(seed)
    return rng.normal(0.0, amount, (h, w, 1)).astype(np.float32)


@dataclass(frozen=True)
class Preset:
    name: str
    kind: str          # "surface" | "wall" | "doorway"
    base: str          # hex, the lit colour
    shade: str         # hex, the colour it falls off to
    #: Where the key light sits, in normalised coords.
    light: tuple[float, float] = (-0.25, -0.45)
    falloff: float = 1.35
    vignette: float = 0.22
    grain: float = 0.006
    #: Suits which graph, for the UI to filter sensibly.
    graphs: tuple[str, ...] = ("flat_lay",)


PRESETS: dict[str, Preset] = {
    # ---- flat-lay surfaces, for the flower sets
    "ivory_studio": Preset(
        "ivory_studio", "surface", "#F6EFE3", "#D8CBB8",
        graphs=("flat_lay", "bangle_stack"),
    ),
    "marigold_wash": Preset(
        "marigold_wash", "surface", "#F7D9A0", "#C98A2E", vignette=0.26,
        graphs=("flat_lay",),
    ),
    "silk_maroon": Preset(
        "silk_maroon", "surface", "#8E2A22", "#3A0E0C", falloff=1.15, vignette=0.34,
        graphs=("flat_lay", "bangle_stack"),
    ),
    "sage_linen": Preset(
        "sage_linen", "surface", "#CFD3C0", "#8E9581", grain=0.010,
        graphs=("flat_lay",),
    ),
    "charcoal_slate": Preset(
        "charcoal_slate", "surface", "#4A4642", "#1E1B19", vignette=0.30,
        graphs=("flat_lay", "bangle_stack"),
    ),
    # ---- architectural, for the door hangings
    "terracotta_wall": Preset(
        "terracotta_wall", "wall", "#D9A277", "#8C5B3A", grain=0.013, vignette=0.26,
        graphs=("decor",),
    ),
    "lime_wash_wall": Preset(
        "lime_wash_wall", "wall", "#EDE4D6", "#B6A894", grain=0.014,
        graphs=("decor",),
    ),
    "teak_doorway": Preset(
        "teak_doorway", "doorway", "#E4D6C0", "#6B4A2F", vignette=0.30,
        graphs=("decor",),
    ),
    "indigo_doorway": Preset(
        "indigo_doorway", "doorway", "#DCD9CE", "#2C3E57", vignette=0.30,
        graphs=("decor",),
    ),
    # --- FR-3.2 asks for 12 at Phase 1. These four close the gap, and each
    # fills a register the first nine did not cover rather than adding another
    # cream.
    #
    # Keep them light unless there is a reason not to. `relight` solves its
    # strength against the ΔE budget, so a dark backdrop is not free — a Shubh
    # Labh hanging on teak_doorway can only afford about half the correction it
    # wants, and the run says so in its warnings. Dark presets earn their place;
    # they do not come along for free.
    "walnut_table": Preset(
        # Natural register. A warm wood surface is the most common real
        # jewellery flat-lay there is, and the library had no wood at all.
        "walnut_table", "surface", "#C99A6E", "#6E4A2E",
        falloff=1.25, vignette=0.24, grain=0.010,
        graphs=("flat_lay", "bangle_stack"),
    ),
    "banana_leaf": Preset(
        # Ceremonial register. Deep green reads as festival and puja across
        # most of India, and it is the one strong colour that does not fight
        # the reds and marigolds these pieces are actually made in.
        "banana_leaf", "surface", "#6D9B4E", "#31502A",
        falloff=1.22, vignette=0.26, grain=0.009,
        graphs=("flat_lay",),
    ),
    "rose_quartz": Preset(
        # Modern-minimal, warm. The peach, blush and rose products had only
        # cream or grey to sit on, and cream flattens them.
        "rose_quartz", "surface", "#F2DCD8", "#CBA9A6",
        vignette=0.20, grain=0.008,
        graphs=("flat_lay", "bangle_stack"),
    ),
    "mustard_cloth": Preset(
        # Textile register for decor, which was four architectural presets and
        # nothing else. A toran photographed against cloth rather than a wall
        # is a different product shot, not the same one recoloured.
        "mustard_cloth", "wall", "#E0B356", "#8A6520",
        falloff=1.25, vignette=0.28, grain=0.015,
        graphs=("decor",),
    ),
}


def presets_for(graph: str) -> list[str]:
    return [n for n, p in PRESETS.items() if graph in p.graphs]


# ---------------------------------------------------------------- generation


def _surface(p: Preset, w: int, h: int, seed: int) -> np.ndarray:
    """A lit plane seen face-on: radial falloff from the key, plus vignette."""
    x, y = _grid(w, h)
    d = np.hypot(x - p.light[0], y - p.light[1])
    t = np.clip(d / p.falloff, 0, 1)[..., None]
    # smoothstep, so the falloff has no visible edge where it reaches the shade
    t = t * t * (3 - 2 * t)

    base, shade = srgb_to_linear(_hex(p.base)), srgb_to_linear(_hex(p.shade))
    img = base * (1 - t) + shade * t

    r = np.hypot(x, y)[..., None]
    img *= 1 - p.vignette * np.clip(r / 1.9, 0, 1) ** 2
    return img


def _wall(p: Preset, w: int, h: int, seed: int) -> np.ndarray:
    """A wall: same falloff, but lit from above and with a broad vertical
    gradient, because walls are lit by rooms rather than by softboxes."""
    x, y = _grid(w, h)
    img = _surface(p, w, h, seed)
    img *= (1 - 0.16 * np.clip((y + 1) / 2, 0, 1))[..., None]

    # Plaster mottling: two octaves of smoothed noise, very low amplitude.
    rng = np.random.default_rng(seed + 7)
    small = rng.normal(0, 1, (max(h // 24, 2), max(w // 24, 2))).astype(np.float32)
    mottle = np.asarray(
        Image.fromarray(small).resize((w, h), Image.BICUBIC), dtype=np.float32
    )
    img *= 1 + 0.030 * mottle[..., None]
    return img


def _doorway(p: Preset, w: int, h: int, seed: int) -> np.ndarray:
    """A doorway seen straight on: two jambs, a lintel, a darker opening.

    Deliberately soft-edged and low contrast. It reads as an architectural
    context at a glance without pretending to be a photograph of a real door,
    which a hard-edged rendering would — and would then lose to, badly.
    """
    img = _wall(p, w, h, seed)
    frame = srgb_to_linear(_hex(p.shade))
    x, y = _grid(w, h)
    ar = w / h

    jamb_x, lintel_y = 0.62 * ar, -0.34
    edge = 0.05 * ar

    def band(v, lo, hi, soft):
        return np.clip((v - lo) / soft, 0, 1) * np.clip((hi - v) / soft, 0, 1)

    inner = band(x, -jamb_x, jamb_x, edge) * np.clip((y - lintel_y) / 0.09, 0, 1)
    inner = inner[..., None]

    # The opening is darker than the wall, and cooler.
    opening = frame * 0.42
    img = img * (1 - 0.80 * inner) + opening * (0.80 * inner)

    # A soft ambient-occlusion line where frame meets wall.
    ao_x = np.exp(-(((np.abs(x) - jamb_x) / (edge * 1.6)) ** 2))
    ao_y = np.exp(-(((y - lintel_y) / 0.07) ** 2))
    ao = np.clip(ao_x + ao_y * (np.abs(x) < jamb_x), 0, 1)[..., None]
    img *= 1 - 0.22 * ao
    return img


_KINDS = {"surface": _surface, "wall": _wall, "doorway": _doorway}


def render(preset: str, size: tuple[int, int], seed: int = 0) -> Image.Image:
    """Generate a backdrop. Deterministic for a given (preset, size, seed)."""
    if preset not in PRESETS:
        raise KeyError(f"unknown background {preset!r}; have {sorted(PRESETS)}")
    p = PRESETS[preset]
    w, h = size
    img = _KINDS[p.kind](p, w, h, seed)
    img = img + _grain(w, h, p.grain, seed + 11)
    out = (np.clip(linear_to_srgb(np.clip(img, 0, None)), 0, 1) * 255).astype(np.uint8)
    return Image.fromarray(out, "RGB")


def key_direction(preset: str) -> tuple[float, float]:
    """Where the light comes from, for the relight and shadow stages to agree
    with the backdrop rather than contradict it."""
    return PRESETS[preset].light


def key_luminance(preset: str, size: tuple[int, int] = (256, 256)) -> float:
    """Mean luminance of the backdrop, used to match the product to it."""
    bg = np.asarray(render(preset, size), dtype=np.float32) / 255
    lin = srgb_to_linear(bg)
    return float((lin @ np.array([0.2126, 0.7152, 0.0722])).mean())


class DiffusionBackground:
    """Seam for SD1.5-class scene generation (FR-3, doc 06).

    Not wired up. The procedural library covers flat-lay and suggested
    architecture; this is for when a real scene is wanted. Implementing it
    means adding diffusers + ~4 GB of weights to `modal_app.py` and giving it
    the same `render(preset, size, seed)` signature as above.
    """

    def render(self, prompt: str, size: tuple[int, int], seed: int = 0):
        raise NotImplementedError(
            "diffusion backgrounds are not wired up; use a procedural preset. "
            "See backgrounds.DiffusionBackground for what implementing it involves."
        )
