# 11 — Implementation

What was built, what runs, and what the build discovered that the earlier
documents got wrong. Written 2026-08-22, at the end of the first coding pass.

**Headline: M1 and M2a are built and produce passing output. But the central
hardware assumption in [README](../README.md) and
[doc 09](09-roadmap.md) is wrong — the jewellery line does not run on the
GTX 1650, because the matting model cannot run on it at all.**

---

## 11.1 Correction 5 — profile `dev` cannot run matting

Every previous document says Business 1 "runs entirely on the current GTX
1650". Measured on the card, 2026-08-22:

| Configuration | Result |
|---|---|
| BiRefNet-matting, fp32, 1024 px | **CUDA out of memory.** Needs more than 4 GB |
| BiRefNet-matting, fp16, 1024 px | Fits — 1.70 GB peak — but returns an **all-NaN alpha** |

fp16 is not a quality compromise here, it is a wrong answer: BiRefNet's Swin
backbone overflows in half precision and every output pixel is NaN. The
sigmoid of NaN is NaN, and casting that to `uint8` silently yields a black
mask, so this fails *quietly* — an all-zero alpha looks like "the model found
nothing", not like "the model is broken".

bf16 would fix the overflow, but the GTX 1650 is Turing (`sm_75`) and has no
usable bf16 path.

**Consequence.** Matting is the first stage of the shared spine and every
family depends on it, so this is not a stage that can be deferred or skipped.
Step 1 as written — "the complete jewellery line, end to end, on the current
machine" — is not achievable. The line needs a ≥16 GB device, which means
`cloud` moves from *burst capacity* to *the only path to first output*.

This does not change the architecture. AD-6 and FR-10 already made the
execution target a config choice, which is exactly why absorbing this cost a
backend implementation rather than a redesign. It changes the *roadmap*: Step
2 is no longer "once M2a ships", it is a prerequisite of M2a.

**Recommended roadmap revision:** merge Step 2's backend work into Step 1, and
treat profile `dev` as an authoring and preview profile — everything except
matting runs on it fine, at full speed.

## 11.2 Backend — Modal, not RunPod

[Doc 09 §9.2](09-roadmap.md) chose RunPod serverless. Modal was chosen instead
on the same reasoning §9.2 used to reject the hyperscalers — match the shape
of the workload — plus one more:

- The remote surface is **one function**. Only matting needs a GPU; background
  generation, relighting, shadow, compositing, gating and export are numpy and
  PIL. Modal lets that one function be a decorated Python method rather than a
  container to build, push and configure.
- Weights live on a Modal Volume, downloaded once. Doc 09 §9.2 rejected
  notebook backends partly because sessions are wiped and 850 MB re-downloads
  each time; a Volume is the direct answer to that.
- The free monthly credit covers this catalogue many times over — 181 images
  at roughly 20 s each is about an hour of A10G.

`docs/09-roadmap.md` §9.2's closing line applies: the backend is behind an
interface, and switching is a credentials-and-endpoint change. `backends.py`
holds both implementations behind `MattingBackend`.

## 11.3 What is built

```
modal_app.py              GPU half: BiRefNet fp32 on A10G, weights on a Volume
src/imgaug/
  config.py               profiles, vocabularies, thresholds, export presets
  color.py                sRGB->Lab, CIEDE2000
  pipeline.py             stage registry, artifact store, job manifest, runner
  backends.py             matting backend router (modal | local_cpu)
  backgrounds.py          procedural backdrop library
  stages.py               the seven spine stages
  graphs.py               flat_lay | decor | bangle_stack
  cli.py                  batch runner
  ui.py                   Gradio operator UI
tests/test_color.py       CIEDE2000 conformance
```

| Milestone | State |
|---|---|
| M0 Foundation | Built. Registry, runner, artifact store, manifest, profiles |
| M1 Shared spine | Built. ingest → matte → background → relight → composite → gates → export |
| M2a Flat-lay and decor | Built. Both graphs run; material class drives relighting |
| M2b Bangle stacks | **Not built.** `graphs.py` raises with what it needs |
| ComfyUI (AD-1) | **Not used.** See §11.6 |
| Manual mask correction (FR-2.5) | **Not built.** See §11.6 |

## 11.4 Backgrounds are procedural, not diffused

FR-3 says backgrounds are generated from aesthetic presets at SD1.5 class.
They are currently generated *arithmetically* — gradients, falloff, vignette,
plaster mottling, and a suggested doorway — in `backgrounds.py`.

This is a deliberate starting point:

- It runs in ~50 ms on CPU, so nothing is downloaded and nothing is billed.
- A flat-lay backdrop **is** a lit surface with a falloff. Diffusion is the
  right tool for a scene and an expensive way to make a gradient.
- It is deterministic, so a catalogue looks like one catalogue rather than 37
  different rooms — which a per-image diffusion sample would not give you
  without seed discipline anyway.

All blending happens in linear light and is encoded to sRGB once at the end.
Blending gradients in gamma space is what makes cheap backdrops look plastic.

`DiffusionBackground` is the seam, with the same `render(preset, size, seed)`
signature. Wiring it up means adding `diffusers` and ~4 GB of weights to
`modal_app.py`. Worth doing for the decor line, where a real doorway would
beat a suggested one; not worth it for flat-lay.

## 11.5 Colour fidelity is measured, not assumed

NFR-Q2 (ΔE2000 ≤ 3.0) is a promise to a customer — a bangle that ships a
different red than the listing showed is a return — so `color.py` implements
full CIEDE2000 including the hue-rotation term, and `tests/test_color.py`
checks it.

Two things worth recording:

- The implementation agrees with `skimage.color.deltaE_ciede2000` to **1.9e-13**
  across 20,000 random Lab pairs.
- Relighting deliberately touches **luminance only**. L* differences are the
  cheapest part of the ΔE budget; moving a\* or b\* moves the hue of a red
  bangle, which is precisely what the gate exists to prevent. This is why the
  flat-lay flower set measured ΔE2000 = 1.70 against a 3.0 budget.

### Correction 6 — luminance-only is not sufficient on its own

The first decor run **failed the gate at ΔE2000 = 6.35**. Matching a product
to `teak_doorway`, which is much darker than the product, moves L\* far enough
to blow the budget even with chroma untouched — visibly, as warmed pearls.

Loosening the gate would have been the wrong fix; the 3.0 is a promise about
what ships. Instead `relight` now **solves for its own strength**: it computes
the correction it wants, measures what that costs in ΔE2000 against the
un-relit product, and bisects the blend factor until the cost fits 60% of the
budget (the rest is reserved for compositing and the JPEG encode).

The same door hanging now passes at **2.42**, with the manifest recording
why:

> relight backed off to 33% strength to stay inside the ΔE2000 budget of 1.8
> (full strength cost 5.94). Backdrop 'teak_doorway' is far from the product
> in luminance.

A product on a light backdrop still gets the full correction. One on a dark
backdrop gets as much as it can afford. The gate stops being something the
pipeline hopes to pass and becomes a constraint it solves against.

The gate samples only fully-opaque product pixels. Edge pixels are a blend of
product and old background, so including them would measure the backdrop
change and fail a correct composite.

## 11.6 Deliberately not built

- **ComfyUI (AD-1).** The pipeline is seven deterministic image operations and
  one model call. ComfyUI's value is interactive graph authoring for diffusion
  workflows; here it would add a server, an API client and a workflow-JSON
  format between the operator and seven functions. Revisit when diffusion
  backgrounds land — that is where its graph model earns its keep.
- **Manual mask correction (FR-2.5).** Named in M1 as "the escape hatch that
  makes the pipeline usable in production", and that is probably right. Not
  built yet. The UI shows the raw and refined alpha so a bad matte is visible;
  it just cannot be fixed in place.
- **Tiled upscale (FR-7.1).** Export currently resamples. Given every source
  is a WhatsApp copy at a median 964 px short edge, upscaling to 2048 px would
  mostly amplify JPEG artifacts. Doc 10 §10.5's point stands: get the
  originals off the phone first, then revisit.

## 11.7 Open, in priority order

1. **Get the original photographs off the phone.** Still the highest-value fix
   available and it costs nothing (doc 10 §10.5). Everything below is
   downstream of input quality.
2. Triage the remaining source photos. Note that roughly 20 of the Diwali
   images carry another vendor's "Item No. / Price" watermarks and six show
   customers' faces — neither is publishable as-is.
3. ~~FR-2.5 manual mask correction.~~ **Built 2026-08-23** — see §11.8.
4. M2b bangle stacks — the largest family, and still gated on a wrist plate.
5. Diffusion backgrounds for the decor line.

---

## 11.8 FR-2.5 — the escape hatch, and the cache underneath it

The requirement puts manual correction at roughly one image in ten, and that
ratio decided the design. This is not a retouching tool. It fixes the two
failures the matte artifacts in `work/` actually show — a dropped thin element
(a latkan, a chain), and a kept piece of old background where the surface under
the product was close to the product's own colour — and gets out of the way.
So: one brush, two colours, green adds and red erases. A tool with a dozen
controls would take longer to learn than ten percent of images justifies.

**Strokes are feathered by default.** A hard-edged brush punches a binary hole
in a matte the rest of the pipeline built specifically to have soft edges
(FR-2.2), and the composite then shows a stair-stepped outline against the
backdrop exactly where the operator painted. `feather_px=0` exists for a
deliberate hard cut; it is not the default.

### The cache is the reusable half

Correction needed somewhere to put a matte that did not come from the model,
and FR-2.8 already asked for the alpha to be persisted "so later stages and
re-runs reuse it without recomputation". `alphacache` is both.

Three decisions worth keeping:

- **Keyed on source pixels, not the filename.** Two copies of one photograph
  under different names share a matte; editing a photograph invalidates it.
  Both are the behaviour you want, and neither falls out of a path-based key.
- **Backend and inference size are in the key.** A matte from `local_cpu` at
  1024 and one from Modal at 1024 are not interchangeable artifacts. Silently
  reusing one for the other would make any backend comparison meaningless.
- **A corrected matte is never overwritten by a later automatic run.** This is
  the asymmetry the whole feature rests on: a human looked at that one. A
  re-run that quietly discarded the fix would be invisible until the bad edge
  turned up in an export.

### Measured

| | Cold cache | Warm cache |
|---|---|---|
| Full 9-stage run, `--restore never`, `local_cpu` | 88.5 s | **13.5 s** |

Gate values are identical across the two (colour 1.545, framing 0.5957,
integrity 0.9366), which is the evidence that the cached alpha *is* the
computed alpha rather than merely a fast one.

This delivers TASK.md §E.3 R2 ahead of the operator UI that motivated it. A
four-variation retry set — same matte, different backdrop, placement or
relight — now costs one GPU call rather than four, because matting is the only
billable stage and everything downstream of it is local arithmetic.

### Also found

`ui.py` had never been launched. Launching it showed that `theme=` passed to
the `gr.Blocks` constructor is ignored in Gradio 6 — it moved to `launch()` —
so the UI had been rendering unthemed the whole time. Not a crash, which is
why nothing caught it: Gradio warns and carries on.
