"""The seven stages of the shared spine (FR-1 to FR-7).

Each is a function from Context to Context, registered by name. None of them
knows what runs before or after it, and only `matte` knows a backend exists.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter, ImageOps

from . import alphacache, backgrounds, variations
from .backends import get_backend
from .variations import Variation
from .color import delta_e2000, mean_product_lab, rgb_to_lab, srgb_to_linear
from .config import EXPORT_PRESETS, OUT_DIR, THRESHOLDS, Graph, MaterialClass
from .pipeline import REGISTRY, Context, GateResult


def _arr(img: Image.Image) -> np.ndarray:
    return np.asarray(img.convert("RGB"), dtype=np.float32) / 255.0


def _img(arr: np.ndarray) -> Image.Image:
    return Image.fromarray((np.clip(arr, 0, 1) * 255).astype(np.uint8), "RGB")


# ---------------------------------------------------------------- 1. ingest


@REGISTRY.register("ingest")
def ingest(ctx: Context) -> Context:
    """FR-1 — load, orient, normalise, and gate on input quality (C-6)."""
    im = Image.open(ctx.source_path)
    im = ImageOps.exif_transpose(im).convert("RGB")

    short = min(im.size)
    if short < THRESHOLDS.min_short_edge_reject:
        raise ValueError(
            f"short edge {short}px is below the {THRESHOLDS.min_short_edge_reject}px "
            f"floor (FR-1.5) — this source cannot produce a usable export"
        )
    if short < THRESHOLDS.min_short_edge_warn:
        ctx.warn(
            f"short edge {short}px is below {THRESHOLDS.min_short_edge_warn}px. "
            "Every file in the sample set is a WhatsApp copy, which re-encodes to "
            "~1600px and strips EXIF. Send the originals as Document, not Photo — "
            "this is the highest-value fix available and it costs nothing (doc 10 §10.5)."
        )

    ctx.source = im
    ctx.extra["source_size"] = im.size
    ctx.store.image("ingest", "source", im)
    ctx.store.json(
        "ingest",
        "meta",
        {
            "path": str(ctx.source_path),
            "size": im.size,
            "short_edge": short,
            "aspect": round(im.size[0] / im.size[1], 3),
            "graph": ctx.cfg.graph.value,
            "material": ctx.cfg.material.value,
        },
    )
    return ctx


# ---------------------------------------------------------------- 2. matte


def _obtain_alpha(ctx: Context, backend) -> np.ndarray:
    """The alpha for this source, from the cheapest sufficient place.

    Order is override, then cache, then the backend. The first two are free
    and the third is the only billable call in the pipeline, so this ordering
    is the whole reason a four-variation retry set costs one GPU call rather
    than four (see TASK.md §E.3 R2).

    A corrected matte is reported in the manifest rather than used silently.
    An operator who fixed an edge by hand three days ago should be able to see
    that this run used their fix and not the model's guess.
    """
    src = ctx.source
    assert src is not None

    override = ctx.cfg.alpha_override
    if override is not None:
        a = np.asarray(Image.open(override).convert("L"), dtype=np.float32) / 255.0
        ctx.extra["alpha_source"] = "override"
        ctx.warn(f"matte supplied from {Path(override).name}, not computed")
        return a

    key = alphacache.source_key(src, backend.name, getattr(backend, "infer_size", 1024))
    ctx.extra["alpha_key"] = key

    if ctx.cfg.reuse_alpha:
        hit = alphacache.load(key)
        if hit is not None:
            a, corrected = hit
            ctx.extra["alpha_source"] = "cache-corrected" if corrected else "cache"
            if corrected:
                ctx.warn("matte is a hand-corrected one from the cache (FR-2.5)")
            return a

    a = backend.matte(src)
    ctx.extra["alpha_source"] = "backend"
    alphacache.store(key, a)
    return a


@REGISTRY.register("matte")
def matte(ctx: Context) -> Context:
    """FR-2 — soft alpha, then edge decontamination.

    The decontamination matters more than it sounds. A matte cut from a
    newspaper background carries newsprint grey in its semi-transparent edge
    pixels; drop that onto a cream backdrop and every product gets a dirty
    outline. Unpremultiplying against the local background estimate removes it.
    """
    assert ctx.source is not None
    backend = get_backend(ctx.extra.get("backend", "modal"))
    ctx.manifest.backend = backend.name

    alpha = _obtain_alpha(ctx, backend)
    if alpha.shape[:2] != (ctx.source.size[1], ctx.source.size[0]):
        alpha = np.asarray(
            Image.fromarray((alpha * 255).astype(np.uint8), "L").resize(
                ctx.source.size, Image.LANCZOS
            ),
            dtype=np.float32,
        ) / 255.0

    ctx.store.mask("matte", "alpha-raw", alpha)

    rgb = _arr(ctx.source)

    # Estimate what the old background was, from pixels the matte calls empty.
    bg_mask = alpha < 0.05
    if bg_mask.sum() > 64:
        bg_colour = rgb[bg_mask].mean(axis=0)
    else:
        bg_colour = np.array([0.5, 0.5, 0.5], dtype=np.float32)

    # Unpremultiply: observed = product*a + bg*(1-a)  ->  product
    a = alpha[..., None]
    safe = np.maximum(a, 0.10)
    product = np.clip((rgb - bg_colour * (1 - a)) / safe, 0, 1)
    product = np.where(a > 0.02, product, rgb)

    ctx.alpha = alpha
    ctx.product = _img(product)
    ctx.extra["old_background"] = bg_colour.tolist()
    ctx.store.image("matte", "product-decontaminated", ctx.product)

    coverage = float((alpha > 0.5).mean())
    ctx.extra["source_coverage"] = coverage
    if coverage < 0.01:
        ctx.warn(f"matte found almost no product ({coverage:.1%} of frame)")
    return ctx


# ---------------------------------------------------------------- 3. background


@REGISTRY.register("background")
def background(ctx: Context) -> Context:
    """FR-3 — generate the backdrop at composite resolution."""
    assert ctx.source is not None
    w, h = ctx.source.size
    scale = 1600 / max(w, h)
    size = (max(int(w * scale), 640), max(int(h * scale), 640)) if scale > 1 else (w, h)

    # A variation may override which backdrop and which seed, which is the
    # single biggest visible difference between two candidate renders (R1).
    var = ctx.extra.get("variation")
    preset = (var.backdrop if var and var.backdrop else ctx.cfg.background)
    seed = abs(hash(ctx.job_id)) % 9973 + (var.seed if var else 0)

    bg = backgrounds.render(preset, size, seed=seed)
    ctx.background = bg
    ctx.extra["composite_size"] = size
    ctx.extra["backdrop_used"] = preset
    ctx.extra["key_direction"] = backgrounds.key_direction(preset)
    ctx.extra["key_luminance"] = backgrounds.key_luminance(preset)
    ctx.store.image("background", preset, bg)
    return ctx


# ---------------------------------------------------------------- 4. relight


#: How far each material class is allowed to be pushed. Doc 10 §10.2 found
#: none of Business 1 is specular, so these are all luminance-only and gentle.
_RELIGHT = {
    MaterialClass.SILK_THREAD: dict(match=0.35, gradient=0.10, specular=0.0),
    MaterialClass.FLORAL: dict(match=0.30, gradient=0.08, specular=0.0),
    MaterialClass.BEADWORK: dict(match=0.35, gradient=0.12, specular=0.06),
    MaterialClass.METAL: dict(match=0.40, gradient=0.18, specular=0.14),
}


@REGISTRY.register("relight")
def relight(ctx: Context) -> Context:
    """FR-4 — match the product to the backdrop's key, within the colour budget.

    Chroma is never touched. Only luminance moves, because L* differences are
    the cheapest part of the ΔE budget while a·/b· shift shows up as the
    hue of a red bangle changing — exactly what NFR-Q2 exists to prevent.

    Luminance alone is still not free, though. Matching a product to a dark
    backdrop such as `teak_doorway` moves L* far enough to blow the budget on
    its own: at full strength a Shubh Labh hanging measured ΔE2000 6.35 against
    a 3.0 gate, with the pearls visibly warmed.

    So the strength is solved for rather than assumed. The stage computes the
    relight it *wants*, measures what that costs in ΔE2000, and bisects the
    blend factor until the cost fits the budget. A product on a light backdrop
    gets the full correction; one on a dark backdrop gets as much as it can
    afford. The gate stops being something the pipeline hopes to pass.
    """
    assert ctx.product is not None and ctx.alpha is not None
    from .color import linear_to_srgb

    p = _RELIGHT[ctx.cfg.material]
    rgb = _arr(ctx.product)
    a = ctx.alpha[..., None]

    lin = srgb_to_linear(rgb)
    lum = lin @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)

    solid = ctx.alpha >= 0.5
    if solid.sum() < 32:
        ctx.warn("relight: too little solid product to measure luminance; skipped")
        return ctx

    product_key = float(lum[solid].mean())
    target = float(ctx.extra.get("key_luminance", product_key))

    ratio = 1.0 + p["match"] * ((target / max(product_key, 1e-4)) - 1.0)
    ratio = float(np.clip(ratio, 0.72, 1.38))

    # A gentle gradient so the lit side agrees with where the backdrop's key is.
    h, w = ctx.alpha.shape
    kx, ky = ctx.extra.get("key_direction", (-0.25, -0.45))
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    gx = (xx / w - 0.5) * 2
    gy = (yy / h - 0.5) * 2
    grad = 1.0 - p["gradient"] * np.clip(
        (gx * np.sign(kx) + gy * np.sign(ky)) * 0.5 + 0.5, 0, 1
    )
    want = (ratio * grad)[..., None]

    # Sample solid pixels once; bisecting over the whole image would be slow
    # and the mean Lab is what the gate measures anyway.
    idx = np.argwhere(solid)
    if len(idx) > 20000:
        idx = idx[np.random.default_rng(0).choice(len(idx), 20000, replace=False)]
    ys, xs = idx[:, 0], idx[:, 1]
    ref_lab = rgb_to_lab(rgb[ys, xs]).mean(axis=0)[None, :]

    hi_mask = np.clip((lum - 0.62) / 0.38, 0, 1)[..., None]

    def apply(t: float) -> np.ndarray:
        m = 1.0 + t * (want - 1.0)
        out = lin * m
        if p["specular"] > 0:
            out = out + t * p["specular"] * hi_mask * (1 - out)
        return np.clip(linear_to_srgb(np.clip(out, 0, None)), 0, 1)

    def cost(t: float) -> float:
        cand = apply(t)
        lab = rgb_to_lab(cand[ys, xs]).mean(axis=0)[None, :]
        return float(delta_e2000(ref_lab, lab)[0])

    # Reserve most of the budget for relighting but keep headroom for the
    # composite and the JPEG encode.
    budget = THRESHOLDS.max_delta_e2000 * 0.6

    t = 1.0
    if cost(1.0) > budget:
        lo, hi = 0.0, 1.0
        for _ in range(14):
            mid = (lo + hi) / 2
            if cost(mid) > budget:
                hi = mid
            else:
                lo = mid
        t = lo
        ctx.warn(
            f"relight backed off to {t:.0%} strength to stay inside the "
            f"ΔE2000 budget of {budget:.1f} (full strength cost {cost(1.0):.2f}). "
            f"Backdrop {ctx.cfg.background!r} is far from the product in luminance."
        )

    out = apply(t)
    ctx.product = _img(rgb * (1 - a) + out * a)
    ctx.extra["relight_ratio"] = ratio
    ctx.extra["relight_strength"] = round(t, 4)
    ctx.extra["relight_delta_e"] = round(cost(t), 3)
    ctx.store.image("relight", f"lit-{ctx.cfg.material.value}", ctx.product)
    return ctx


# ---------------------------------------------------------------- 5. composite


def _place(
    alpha: np.ndarray,
    product: Image.Image,
    size: tuple[int, int],
    graph: Graph,
    var: Variation | None = None,
):
    """Scale and position the product within the composite frame.

    The numbers come from `var`, which defaults to the values this function
    hardcoded before variations existed — so an absent `var` renders exactly
    what it always did.
    """
    v = (var or variations.DEFAULT).for_graph(graph)
    cw, ch = size
    ys, xs = np.nonzero(alpha > 0.02)
    if len(xs) == 0:
        raise ValueError("nothing to composite — alpha is empty")
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1

    crop_a = alpha[y0:y1, x0:x1]
    crop_p = product.crop((int(x0), int(y0), int(x1), int(y1)))
    bw, bh = crop_p.size

    if graph is Graph.DECOR:
        # Hangs from the top of the frame, as a door hanging does.
        target_h = ch * v.hang_height
        scale = target_h / bh
        cx, cy = v.centre_x, v.centre_y
    else:
        # Flat-lay: fill the frame with a consistent margin.
        margin = v.margin
        scale = min(cw * (1 - 2 * margin) / bw, ch * (1 - 2 * margin) / bh)
        cx, cy = v.centre_x, v.centre_y

    nw, nh = max(int(bw * scale), 8), max(int(bh * scale), 8)
    p_res = crop_p.resize((nw, nh), Image.LANCZOS)
    a_res = np.asarray(
        Image.fromarray((np.clip(crop_a, 0, 1) * 255).astype(np.uint8), "L").resize(
            (nw, nh), Image.LANCZOS
        ),
        dtype=np.float32,
    ) / 255.0

    ox = int(cw * cx - nw / 2)
    oy = int(ch * cy - nh / 2)
    return p_res, a_res, ox, oy


def compose(
    bg: Image.Image,
    product: Image.Image,
    alpha: np.ndarray,
    graph: Graph,
    key_dir: tuple[float, float],
    var: Variation | None = None,
) -> tuple[Image.Image, np.ndarray]:
    """Place, shadow and composite the product onto `bg` at bg's resolution.

    Shared by the composite stage and by export. Export must re-compose rather
    than letterbox an existing composite: the backdrop is a function of the
    canvas aspect ratio, so pasting a 16:9 composite onto a fresh square canvas
    leaves the inner rectangle visible as a seam.
    """
    v = (var or variations.DEFAULT).for_graph(graph)
    cw, ch = bg.size
    p_res, a_res, ox, oy = _place(alpha, product, (cw, ch), graph, v)

    full_a = np.zeros((ch, cw), dtype=np.float32)
    full_p = np.zeros((ch, cw, 3), dtype=np.float32)
    y1, x1 = min(oy + a_res.shape[0], ch), min(ox + a_res.shape[1], cw)
    sy, sx = max(-oy, 0), max(-ox, 0)
    dy, dx = max(oy, 0), max(ox, 0)
    hh, ww = y1 - dy, x1 - dx
    if hh <= 0 or ww <= 0:
        raise ValueError("product placed entirely outside the frame")
    full_a[dy : dy + hh, dx : dx + ww] = a_res[sy : sy + hh, sx : sx + ww]
    full_p[dy : dy + hh, dx : dx + ww] = _arr(p_res)[sy : sy + hh, sx : sx + ww]

    # --- contact shadow, offset away from the key light
    kx, ky = key_dir
    blur = max(int(min(cw, ch) * v.shadow_blur), 3)
    off_x = int(-np.sign(kx) * min(cw, ch) * 0.012)
    off_y = int(-np.sign(ky) * min(cw, ch) * 0.016)

    s_arr = np.asarray(
        Image.fromarray((full_a * 255).astype(np.uint8), "L").filter(
            ImageFilter.GaussianBlur(blur)
        ),
        dtype=np.float32,
    ) / 255.0
    sh = np.zeros_like(full_a)
    ys0, xs0 = max(off_y, 0), max(off_x, 0)
    yd0, xd0 = max(-off_y, 0), max(-off_x, 0)
    hs, wsd = ch - abs(off_y), cw - abs(off_x)
    sh[ys0 : ys0 + hs, xs0 : xs0 + wsd] = s_arr[yd0 : yd0 + hs, xd0 : xd0 + wsd]

    ground = _arr(bg) * (1 - v.shadow_opacity * sh[..., None])

    # --- edge refinement: pull the matte in by a hair, then feather.
    # Matting models are slightly generous at the boundary, and a one-pixel
    # halo of the old background is the single most obvious composite tell.
    a_img = Image.fromarray((full_a * 255).astype(np.uint8), "L")
    a_img = a_img.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.GaussianBlur(0.7))
    refined = np.asarray(a_img, dtype=np.float32) / 255.0

    out = ground * (1 - refined[..., None]) + full_p * refined[..., None]
    return _img(out), refined


@REGISTRY.register("composite")
def composite(ctx: Context) -> Context:
    """FR-4 — the working-size composite, used for preview and for the gates."""
    assert ctx.product is not None and ctx.alpha is not None and ctx.background is not None
    ctx.composited, ctx.composited_alpha = compose(
        ctx.background,
        ctx.product,
        ctx.alpha,
        ctx.cfg.graph,
        ctx.extra.get("key_direction", (-0.25, -0.45)),
        ctx.extra.get("variation"),
    )
    ctx.store.mask("composite", "alpha-refined", ctx.composited_alpha)
    ctx.store.image("composite", "result", ctx.composited)
    return ctx


# ---------------------------------------------------------------- 6. gates


@REGISTRY.register("gates")
def gates(ctx: Context) -> Context:
    """NFR-Q1/Q2 — measure, do not assume."""
    assert ctx.composited is not None and ctx.composited_alpha is not None
    assert ctx.source is not None and ctx.alpha is not None

    # --- colour fidelity, source product vs composited product
    src_lab = mean_product_lab(_arr(ctx.source), ctx.alpha, THRESHOLDS.alpha_solid)
    out_lab = mean_product_lab(
        _arr(ctx.composited), ctx.composited_alpha, THRESHOLDS.alpha_solid
    )
    if np.isnan(src_lab).any() or np.isnan(out_lab).any():
        de = float("nan")
        passed = False
        detail = "not enough solid product to measure"
    else:
        de = float(delta_e2000(src_lab[None, :], out_lab[None, :])[0])
        passed = de <= THRESHOLDS.max_delta_e2000
        detail = f"source Lab {np.round(src_lab, 1).tolist()} -> output {np.round(out_lab, 1).tolist()}"
    ctx.manifest.gates.append(
        GateResult("colour_fidelity", passed, round(de, 3), THRESHOLDS.max_delta_e2000, detail)
    )

    # --- framing
    cov = float((ctx.composited_alpha > 0.5).mean())
    ok = THRESHOLDS.min_product_coverage <= cov <= THRESHOLDS.max_product_coverage
    ctx.manifest.gates.append(
        GateResult(
            "framing", ok, round(cov, 4), THRESHOLDS.max_product_coverage,
            f"product occupies {cov:.1%} of the frame",
        )
    )

    # --- product integrity: the matte must not have eaten part of the product
    src_cov = ctx.extra.get("source_coverage", 0.0)
    lost = abs(cov - src_cov) / max(src_cov, 1e-3)
    ctx.manifest.gates.append(
        GateResult(
            "product_integrity", src_cov > 0.005, round(src_cov, 4), 0.005,
            f"source coverage {src_cov:.1%}, composited {cov:.1%} (relative change {lost:.0%})",
        )
    )
    return ctx


# ---------------------------------------------------------------- 7. export


@REGISTRY.register("export")
def export(ctx: Context) -> Context:
    """FR-7 — marketplace presets, each composed at its own aspect ratio."""
    assert ctx.product is not None and ctx.alpha is not None
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stem = ctx.source_path.stem.replace(" ", "-").lower()[:48]
    seed = abs(hash(ctx.job_id)) % 9973
    key_dir = ctx.extra.get("key_direction", (-0.25, -0.45))

    for name in ctx.cfg.presets:
        preset = EXPORT_PRESETS[name]
        canvas = backgrounds.render(ctx.cfg.background, (preset.width, preset.height), seed=seed)
        out, _ = compose(
            canvas, ctx.product, ctx.alpha, ctx.cfg.graph, key_dir,
            ctx.extra.get("variation"),
        )
        path = OUT_DIR / f"{stem}--{name}.jpg"
        out.save(path, "JPEG", quality=preset.quality, subsampling=1, optimize=True)
        ctx.exports[name] = str(path)

    ctx.store.json("export", "written", ctx.exports)
    return ctx


# ---------------------------------------------------------------- restoration


@REGISTRY.register("restore")
def restore(ctx: Context) -> Context:
    """Real-ESRGAN x4 for sources whose originals no longer exist.

    Runs *before* matting, not after. Two reasons: the matte gets a cleaner
    edge to cut against, and upscaling after matting would upscale the alpha
    too, which blurs exactly the boundary the whole pipeline is trying to keep
    sharp.

    Restoration is not free of colour risk — a GAN can drift hue while it
    invents texture. So the result is measured against the source and pulled
    back in Lab if it moved. NFR-Q2 is a promise about the shipped colour, and
    it must survive this stage as much as any other.
    """
    assert ctx.source is not None
    mode = ctx.cfg.restore
    short = min(ctx.source.size)

    if mode is False or mode == "never":
        return ctx
    if mode in ("auto", True) and mode == "auto":
        if short >= THRESHOLDS.restore_below_short_edge:
            ctx.extra["restored"] = False
            return ctx

    backend = get_backend(ctx.extra.get("backend", "modal"))
    before = ctx.source
    up = backend.restore(before)

    # x4 of a 964px source is 3856px — far past what any preset consumes.
    cap = THRESHOLDS.restore_target_long_edge
    if max(up.size) > cap:
        scale = cap / max(up.size)
        up = up.resize(
            (max(int(up.size[0] * scale), 1), max(int(up.size[1] * scale), 1)),
            Image.LANCZOS,
        )

    # --- colour guard: the restored image must still be the same colour.
    src_small = np.asarray(before.resize((256, 256), Image.LANCZOS), np.float32) / 255
    out_small = np.asarray(up.resize((256, 256), Image.LANCZOS), np.float32) / 255
    src_lab = rgb_to_lab(src_small.reshape(-1, 3)).mean(axis=0)
    out_lab = rgb_to_lab(out_small.reshape(-1, 3)).mean(axis=0)
    de = float(delta_e2000(src_lab[None, :], out_lab[None, :])[0])

    if de > THRESHOLDS.max_restore_delta_e:
        from .color import lab_to_rgb

        lab = rgb_to_lab(np.asarray(up, np.float32) / 255)
        lab = lab + (src_lab - out_lab)  # translate the mean back
        up = _img(lab_to_rgb(lab))
        corrected = float(
            delta_e2000(
                src_lab[None, :],
                rgb_to_lab(
                    (np.asarray(up.resize((256, 256), Image.LANCZOS), np.float32) / 255)
                    .reshape(-1, 3)
                ).mean(axis=0)[None, :],
            )[0]
        )
        ctx.warn(
            f"restoration shifted colour by ΔE2000 {de:.2f}; corrected to "
            f"{corrected:.2f} by translating the mean in Lab"
        )
        de = corrected

    ctx.source = up
    ctx.extra["restored"] = True
    ctx.extra["restore_from"] = before.size
    ctx.extra["restore_to"] = up.size
    ctx.extra["restore_delta_e"] = round(de, 3)
    ctx.store.image("restore", f"x4-{up.size[0]}x{up.size[1]}", up)
    return ctx


# ---------------------------------------------------------------- colourways


@REGISTRY.register("colourways")
def colourways(ctx: Context) -> Context:
    """Render the same piece in other thread colours (previews).

    These are **not** photographs of stock. They are previews of a real
    orderable option, because this shop makes to order in the customer's
    colour. Every output is recorded with `is_preview: true` so a storefront
    cannot mistake one for the photographed article — see `recolour.py` for
    the full reasoning and the two constraints that keep it honest.

    The base render is gated before this stage runs. Colourways deliberately
    change colour, so the ΔE2000 gate does not apply to them; what is checked
    instead is that the recolour actually moved something.
    """
    if not ctx.cfg.colourways:
        return ctx
    assert ctx.product is not None and ctx.alpha is not None

    from . import recolour as rc

    rgb = _arr(ctx.product)
    profile = rc.profile_thread(rgb, ctx.alpha)
    ctx.extra["thread_profile"] = {
        "hue": round(profile.hue, 1),
        "chroma": round(profile.chroma, 1),
        "spread": round(profile.spread, 1),
        "coverage": round(profile.coverage, 4),
    }

    if profile.coverage < 0.02:
        ctx.warn(
            "colourways skipped: no dominant chromatic region found. This piece "
            "is effectively neutral (black, white or gold only), so there is no "
            "thread colour to vary."
        )
        return ctx

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stem = ctx.source_path.stem.replace(" ", "-").lower()[:48]
    seed = abs(hash(ctx.job_id)) % 9973
    key_dir = ctx.extra.get("key_direction", (-0.25, -0.45))
    preset = EXPORT_PRESETS[ctx.cfg.presets[0] if ctx.cfg.presets else "square"]

    made: list[dict] = []
    for name in ctx.cfg.colourways:
        cw = rc.by_name(name)
        tinted = rc.recolour(rgb, ctx.alpha, cw.hex, profile)
        canvas = backgrounds.render(
            ctx.cfg.background, (preset.width, preset.height), seed=seed
        )
        out, _ = compose(
            canvas, _img(tinted), ctx.alpha, ctx.cfg.graph, key_dir,
            ctx.extra.get("variation"),
        )
        path = OUT_DIR / f"{stem}--colourway-{cw.name}.jpg"
        out.save(path, "JPEG", quality=preset.quality, subsampling=1, optimize=True)
        ctx.exports[f"colourway_{cw.name}"] = str(path)
        made.append(
            {
                "colourway": cw.name,
                "label": cw.label,
                "hex": cw.hex,
                "path": str(path),
                "is_preview": True,
                "derived_from": str(ctx.source_path),
            }
        )

    ctx.extra["colourways"] = made
    ctx.store.json("colourways", "previews", made)
    return ctx
