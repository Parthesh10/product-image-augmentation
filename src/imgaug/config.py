"""Project-wide configuration: paths, profiles, vocabularies, thresholds.

Everything a stage needs to know about *where* and *how hard* lives here, so a
stage never hardcodes a path or a threshold.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

# ---------------------------------------------------------------- paths

ROOT = Path(__file__).resolve().parents[2]
PHOTOS_DIR = ROOT / "Business 1 Photos"
WORK_DIR = ROOT / "work"
OUT_DIR = ROOT / "output"


# ---------------------------------------------------------------- vocabularies


class MaterialClass(str, Enum):
    """C-1. Relighting treatment is selected from this, not applied uniformly.

    The assessment (doc 10 §10.2) found none of Business 1's products are
    specular. That is why SILK_THREAD and FLORAL get luminance-only treatment
    and METAL is the only class that carries the hard reflection problem.
    """

    SILK_THREAD = "silk_thread"
    FLORAL = "floral"
    BEADWORK = "beadwork"
    METAL = "metal"


class Graph(str, Enum):
    """Which stage graph a product runs through (C-3, C-4, C-5)."""

    FLAT_LAY = "flat_lay"       # flower sets: background replaced, nothing else
    DECOR = "decor"             # door hangings: architectural placement
    BANGLE_STACK = "bangle_stack"  # M2b — needs plate + landmarks + occlusion


class Family(str, Enum):
    BANGLES = "bangles"
    FLOWER_JEWELLERY = "flower_jewellery"
    DIWALI_DECOR = "diwali_decor"


#: Which graph each family runs, and what its material is by default.
FAMILY_DEFAULTS: dict[Family, tuple[Graph, MaterialClass]] = {
    Family.BANGLES: (Graph.BANGLE_STACK, MaterialClass.SILK_THREAD),
    Family.FLOWER_JEWELLERY: (Graph.FLAT_LAY, MaterialClass.FLORAL),
    Family.DIWALI_DECOR: (Graph.DECOR, MaterialClass.BEADWORK),
}

#: Maps the source photo folders onto families.
FOLDER_TO_FAMILY: dict[str, Family] = {
    "Bangles": Family.BANGLES,
    "Flower Jwelery": Family.FLOWER_JEWELLERY,
    "Diwali Decor": Family.DIWALI_DECOR,
}


# ---------------------------------------------------------------- thresholds


@dataclass(frozen=True)
class Thresholds:
    """Quality gates. Sources are cited so a number can be argued with."""

    #: FR-1.5 — below this the source is rejected outright.
    min_short_edge_reject: int = 512
    #: C-6 — below this the source is accepted with a warning naming WhatsApp.
    min_short_edge_warn: int = 1024
    #: NFR-Q2 — colour fidelity of the product between source and output.
    max_delta_e2000: float = 3.0
    #: Product must occupy at least this fraction of the output frame.
    min_product_coverage: float = 0.04
    #: ...and at most this, or it is cropped too tight to read as a product.
    max_product_coverage: float = 0.92
    #: Alpha below this is treated as fully transparent when measuring colour.
    alpha_solid: float = 0.98
    #: Restore sources whose short edge is below this. Every sample photo is a
    #: WhatsApp copy (median short edge 964px) so in practice this fires on
    #: nearly all of them.
    restore_below_short_edge: int = 1400
    #: Cap after the 4x upscale. x4 of a 964px source is 3856px, which is well
    #: past what any export preset consumes and just costs memory downstream.
    restore_target_long_edge: int = 2400
    #: A restored image must still be the same colour as what it came from.
    max_restore_delta_e: float = 2.0


THRESHOLDS = Thresholds()


# ---------------------------------------------------------------- profiles


@dataclass(frozen=True)
class Profile:
    """A declared hardware target (FR-10.3a). Stages declare what they need;
    the router matches them against these."""

    name: str
    usable_vram_gb: float
    description: str
    #: Whether matting can run in fp32. BiRefNet's Swin backbone overflows in
    #: fp16 and returns NaN, so fp32 is not an optimisation here — it is the
    #: only configuration that produces a valid alpha at all.
    supports_fp32_matting: bool


PROFILES: dict[str, Profile] = {
    "dev": Profile(
        name="dev",
        usable_vram_gb=3.4,
        description="GTX 1650 4 GB — local machine",
        # Measured 2026-08-22: fp32 @1024 OOMs, fp16 @1024 returns all-NaN.
        supports_fp32_matting=False,
    ),
    "ref": Profile(
        name="ref",
        usable_vram_gb=15.0,
        description="RTX 5070 Ti 16 GB — planned desktop",
        supports_fp32_matting=True,
    ),
    "cloud": Profile(
        name="cloud",
        usable_vram_gb=22.0,
        description="Modal serverless A10G 24 GB",
        supports_fp32_matting=True,
    ),
}

DEFAULT_PROFILE = "cloud"


# ---------------------------------------------------------------- export


@dataclass(frozen=True)
class ExportPreset:
    name: str
    width: int
    height: int
    #: Fraction of the shorter output edge left as margin around the product.
    margin: float = 0.08
    quality: int = 92


EXPORT_PRESETS: dict[str, ExportPreset] = {
    "square": ExportPreset("square", 2048, 2048),
    "portrait_4x5": ExportPreset("portrait_4x5", 1638, 2048),
    "story_9x16": ExportPreset("story_9x16", 1152, 2048, margin=0.16),
    "web_card_3x4": ExportPreset("web_card_3x4", 1200, 1600),
}


@dataclass
class JobConfig:
    """One product's worth of settings. Built by the CLI or the UI."""

    graph: Graph
    material: MaterialClass
    background: str = "ivory_studio"
    presets: list[str] = field(default_factory=lambda: ["square", "portrait_4x5"])
    profile: str = DEFAULT_PROFILE
    #: Reuse a cached alpha for this source instead of paying for the matte
    #: again. Matting is the only billable call, so this is what makes a
    #: retry set cost one GPU call rather than one per variation. Set False to
    #: force a fresh matte. See `alphacache`.
    reuse_alpha: bool = True
    #: An alpha PNG to use verbatim, bypassing both cache and backend. This is
    #: how a hand-corrected matte (FR-2.5) re-enters the pipeline.
    alpha_override: Path | None = None
    #: Run the restoration layer. "auto" restores only when the source is
    #: below the threshold; True always; False never.
    restore: bool | str = "auto"
    #: Colourway names to render as previews. Empty means base render only.
    colourways: list[str] = field(default_factory=list)
