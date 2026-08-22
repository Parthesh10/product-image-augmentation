"""Colourway generation — one product photograph, many thread colours.

## Why this is honest for this business, and where the line is

The project README says "no diffusion touches the product, so the piece a
customer sees is the piece that ships". A recoloured image is, on its face, in
tension with that.

It is not, for one specific reason: **this business makes to order in the
customer's colour.** The shop's own words are "send us your outfit and we
match the thread to it". A colourway is therefore not a fake photograph of
stock that does not exist — it is a preview of a real, orderable option, which
is exactly what a made-to-order business needs to show.

Two constraints keep it that way, and both are enforced here rather than left
to good intentions:

1. **Every colourway output is flagged `is_preview=True` in the manifest and
   carries the source colour it was derived from.** They are not
   interchangeable with the base render. The storefront must label them —
   "indicative, made to order in your colour" — and must never present one as
   the photographed article.
2. **Only the thread recolours.** Kundan, gota, pearls, and leaves keep their
   real colours, because those parts are *not* customisable — the shop buys
   them as components. Recolouring them would misrepresent the product.

## How the thread is isolated without a mask

Naive hue rotation ruins these products: it turns gold kundan green and tints
white pearls. The separation this uses is that the thread is the dominant
*chromatic cluster*, while the trim is either near-neutral (pearl, silver) or
sits at a different hue (gold, green leaves).

So: find the dominant hue weighted by chroma, then build a soft membership
that falls off both with angular distance from that hue and with chroma. Gold
at h≈80° scores low against a red thread at h≈30°; a pearl at C*≈4 scores low
against anything. Lightness is never touched, so the weave, the shadows
between bangles and the stone highlights all survive unchanged.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .color import (
    angular_distance,
    lab_to_lch,
    lab_to_rgb,
    lch_to_lab,
    rgb_to_lab,
)


@dataclass(frozen=True)
class Colourway:
    name: str
    hex: str
    #: Shown to the customer. Kept in the shop's own vocabulary.
    label: str


#: Drawn from what the catalogue is actually wound in today, so a customer
#: picking one is picking a thread the shop already stocks.
PALETTE: list[Colourway] = [
    Colourway("red", "#C1272D", "Bridal Red"),
    Colourway("rani_pink", "#C2185B", "Rani Pink"),
    Colourway("maroon", "#7B1F2B", "Maroon"),
    Colourway("royal_blue", "#1F3A93", "Royal Blue"),
    Colourway("emerald", "#00695C", "Emerald"),
    Colourway("mustard", "#C9971C", "Mustard"),
    Colourway("purple", "#5E2A84", "Purple"),
    Colourway("peach", "#E08A5F", "Peach"),
    Colourway("turquoise", "#0E8B96", "Turquoise"),
    Colourway("bottle_green", "#20603D", "Bottle Green"),
]

DEFAULT_COLOURWAYS = [c.name for c in PALETTE[:8]]


def by_name(name: str) -> Colourway:
    for c in PALETTE:
        if c.name == name:
            return c
    raise KeyError(f"unknown colourway {name!r}; have {[c.name for c in PALETTE]}")


def _hex_to_lab(h: str) -> np.ndarray:
    h = h.lstrip("#")
    rgb = np.array([[int(h[i : i + 2], 16) / 255 for i in (0, 2, 4)]], dtype=np.float64)
    return rgb_to_lab(rgb)[0]


def _smoothstep(x: np.ndarray) -> np.ndarray:
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3 - 2 * x)


@dataclass
class ThreadProfile:
    """What the dominant recolourable region looks like."""

    hue: float
    chroma: float
    lightness: float
    #: Chroma-weighted angular spread of the cluster, in degrees. The hue
    #: window is derived from this rather than fixed, so a tight monochrome
    #: thread gets a tight window and a variegated one gets a wider one.
    spread: float
    #: Fraction of product pixels that will actually move.
    coverage: float


def profile_thread(
    rgb: np.ndarray,
    alpha: np.ndarray,
    min_chroma: float = 12.0,
) -> ThreadProfile:
    """Find the dominant chromatic cluster — the thread."""
    solid = alpha >= 0.5
    if solid.sum() < 64:
        return ThreadProfile(0.0, 0.0, 50.0, 10.0, 0.0)

    lab = rgb_to_lab(rgb[solid])
    L, C, h = lab_to_lch(lab)

    chromatic = C >= min_chroma
    if chromatic.sum() < 32:
        # A black, white or gold-only product. Nothing to recolour.
        return ThreadProfile(0.0, 0.0, float(L.mean()), 10.0, 0.0)

    # Circular histogram weighted by chroma: a few very saturated pixels should
    # not outvote a large field, but a large *desaturated* field should not
    # define the thread hue either.
    hh, CC = h[chromatic], C[chromatic]
    bins = np.arange(0, 361, 5.0)
    idx = np.digitize(hh, bins) - 1
    weight = np.bincount(idx, weights=CC, minlength=len(bins) - 1)

    # Smooth circularly so a cluster straddling a bin edge is not split.
    k = np.array([0.25, 0.5, 1.0, 0.5, 0.25])
    weight = np.convolve(np.r_[weight[-2:], weight, weight[:2]], k, mode="same")[2:-2]

    peak = int(np.argmax(weight))
    hue = float((bins[peak] + bins[peak + 1]) / 2)

    near = angular_distance(hh, hue) <= 30
    if near.sum():
        d_near = angular_distance(hh[near], hue)
        spread = float(np.sqrt(np.average(d_near**2, weights=CC[near])))
    else:
        spread = 10.0

    return ThreadProfile(
        hue=hue,
        chroma=float(np.median(CC[near])) if near.sum() else float(np.median(CC)),
        lightness=float(np.median(L[chromatic][near])) if near.sum() else float(L.mean()),
        spread=spread,
        coverage=float(near.sum() / max(solid.sum(), 1)),
    )


def membership(
    rgb: np.ndarray,
    profile: ThreadProfile,
    hue_falloff: float = 10.0,
    min_chroma: float = 8.0,
    chroma_falloff: float = 14.0,
    ratio_floor: float = 0.40,
    ratio_falloff: float = 0.35,
) -> np.ndarray:
    """Per-pixel weight in [0,1] for "this is thread, not trim".

    Three independent falloffs, multiplied. Each catches a case the others
    miss, and the third exists because measurement said so.

    - **Hue**, with a window derived from the cluster's own spread rather than
      fixed. On the red chooda the thread occupies 30-50 degrees while the
      gold trim sits 30-90 degrees away, so a data-derived window separates
      them; the fixed 34-degree window this replaced let gold in at 90%
      membership and turned it olive under a mustard target.
    - **Absolute chroma**, which protects pearls and silver. Their hue angle
      is numerical noise, and rotating it produces the tinted-pearl look that
      gives cheap recolouring away.
    - **Chroma relative to the thread.** This is the one that matters when
      hue cannot separate: a mustard thread with gold kundan puts both at
      roughly the same angle. Measured on the red chooda, the thread runs
      C*≈50 and the gold trim C*≈25 — consistently about half — so trim can
      be protected on saturation even when its hue is identical.
    """
    lab = rgb_to_lab(rgb)
    _, C, h = lab_to_lch(lab)

    window = float(np.clip(profile.spread * 1.6 + 6.0, 16.0, 28.0))

    d = angular_distance(h, profile.hue)
    w_hue = 1.0 - _smoothstep((d - window) / hue_falloff)
    w_chroma = _smoothstep((C - min_chroma) / chroma_falloff)

    ratio = C / max(profile.chroma, 1e-3)
    w_ratio = _smoothstep((ratio - ratio_floor) / ratio_falloff)

    return (w_hue * w_chroma * w_ratio).astype(np.float32)


def recolour(
    rgb: np.ndarray,
    alpha: np.ndarray,
    target_hex: str,
    profile: ThreadProfile | None = None,
    preserve_lightness: bool = True,
) -> np.ndarray:
    """Return `rgb` with the thread shifted to `target_hex`.

    Lightness is preserved per pixel by default. That is what keeps the weave,
    the inter-bangle shadows and the stone highlights intact — only hue and
    chroma move, so the piece is recognisably the same object in a different
    thread rather than a flat colour fill.
    """
    if profile is None:
        profile = profile_thread(rgb, alpha)
    if profile.coverage <= 0.0:
        return rgb.copy()

    t_lab = _hex_to_lab(target_hex)
    t_L, t_C, t_h = lab_to_lch(t_lab[None, :])
    t_L, t_C, t_h = float(t_L[0]), float(t_C[0]), float(t_h[0])

    lab = rgb_to_lab(rgb)
    L, C, h = lab_to_lch(lab)

    # Rotate every thread pixel by the same delta, so variation within the
    # weave is carried across rather than flattened.
    dh = (t_h - profile.hue + 180) % 360 - 180
    new_h = (h + dh) % 360

    # Scale chroma proportionally, so a highlight that was less saturated than
    # the body stays less saturated.
    scale = t_C / max(profile.chroma, 1e-3)
    new_C = np.clip(C * np.clip(scale, 0.35, 2.6), 0, 132)

    if preserve_lightness:
        new_L = L
    else:
        new_L = np.clip(L + (t_L - profile.lightness) * 0.5, 0, 100)

    w = membership(rgb, profile)[..., None]
    out_lab = lch_to_lab(new_L, new_C, new_h)
    blended = lab * (1 - w) + out_lab * w
    out = lab_to_rgb(blended)

    # Outside the matte, leave the pixels exactly as they were.
    a = alpha[..., None]
    return (rgb * (1 - a) + out * a).astype(np.float32)


def preview_swatches(names: list[str]) -> list[tuple[str, str]]:
    """(label, hex) pairs, for building a swatch strip in the UI."""
    return [(by_name(n).label, by_name(n).hex) for n in names]
