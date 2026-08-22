# 02 — Functional Requirements

Requirement IDs are stable and referenced from the [Roadmap](09-roadmap.md) acceptance
criteria. Priority: **M** = must have in Phase 1, **S** = should have, **C** = could
have, **W** = won't have this phase.

Pipeline stages:

The system runs **two independent product lines** that share a common spine and diverge
only in the middle. They never mix (FR-1.6a).

```
                       ┌─ STAGE B-A (apparel):  MODEL → TRY-ON → IDENTITY
INGEST → SEGMENT → MATTE┤
                       └─ STAGE B-J (jewellery): PLATE → LANDMARK → FIT → OCCLUDE

              …then both rejoin: STAGE A (SCENE → RELIGHT → COMPOSITE) → REFINE → EXPORT
```

| | Apparel line | Jewellery line |
|---|---|---|
| Products | Evening gowns, lehengas / langas | Bangles, necklaces, earrings, rings |
| Subject shown | Full or three-quarter human model | **Body part only** — hand, wrist, neck, ear, finger |
| Face shown | Yes | No (partial face for earrings only) |
| Middle stage is | Generative (diffusion try-on) | Deterministic (landmark-anchored compositing) |
| Requires remote GPU | Yes | No — see [NFR-H1](03-non-functional-requirements.md) |

---

## FR-1 — Ingestion

| ID | Priority | Requirement |
|---|---|---|
| FR-1.1 | M | Accept JPEG, PNG, WebP and HEIC input. Reject anything else with a named error, not a stack trace. |
| FR-1.2 | M | Accept images via drag-and-drop in the UI **and** by dropping files into a watched input folder. |
| FR-1.3 | M | Read and honour EXIF orientation, then strip all EXIF (including GPS) from outputs. |
| FR-1.4 | M | Convert to a working colour space of sRGB at ingest and record the original profile in the job manifest. |
| FR-1.5 | M | Reject images below 512 px on the short edge with an explicit warning; warn but proceed between 512 and 1024 px. |
| FR-1.6 | M | Require the operator to tag each image with a **product line** — `apparel` or `jewellery` — and a **type** within it. Apparel types: `gown`, `lehenga`. Jewellery types: `bangle`, `necklace`, `earring`, `ring`. The product line selects the downstream stage graph. |
| FR-1.6a | M | **The two product lines are mutually exclusive.** No output image may contain both apparel and jewellery. This is enforced at the graph level, not left to operator discipline: the apparel graph has no jewellery input and the jewellery graph never renders a garment. |
| FR-1.7 | S | Auto-suggest the product line and type using a lightweight classifier, with the operator confirming or overriding. |
| FR-1.8 | M | Never modify or delete the source file. All work happens on copies. |

## FR-2 — Segmentation & matting

| ID | Priority | Requirement |
|---|---|---|
| FR-2.1 | M | Produce a binary subject mask isolating the product from its original background. |
| FR-2.2 | M | Refine that mask into an 8-bit **alpha matte** with genuine soft edges. A hard binary cutout is not acceptable output — chiffon, tulle, lace, loose hair and jewellery chains require partial transparency. |
| FR-2.3 | M | Handle holes and enclosed background correctly (e.g. the gap inside a bangle, the space between a chain and the neck, sleeve openings). |
| FR-2.4 | M | Preserve fine structure: a chain link ≥ 2 px wide and a lace thread ≥ 2 px wide must survive matting. |
| FR-2.5 | M | Offer manual mask correction in the UI — brush add/erase at minimum — because ~10% of images will need it and a pipeline with no escape hatch is unusable in production. |
| FR-2.6 | S | Support point/box-prompted interactive segmentation for images where automatic subject detection picks the wrong object. |
| FR-2.7 | M | Suppress colour spill from the original background at the matte edge (e.g. green or blue fringing). |
| FR-2.8 | M | Persist the alpha matte as a separate PNG artifact so later stages and re-runs reuse it without recomputation. |

## FR-3 — Stage A: Background generation

| ID | Priority | Requirement |
|---|---|---|
| FR-3.1 | M | Generate a background image from a selected **aesthetic preset**, at or above the resolution of the composited output. |
| FR-3.2 | M | Ship a curated preset library covering the registers defined in [doc 06](06-aesthetic-spec.md) — architectural, textile, natural, ceremonial, and modern-minimal Indian. Minimum 12 presets at Phase 1. |
| FR-3.3 | M | Let the operator override or extend the preset with free-text prompt additions, without editing config files. |
| FR-3.4 | M | Constrain background *composition* so the subject region stays clean: no competing focal object, no horizon line cutting the subject, adequate negative space behind the product. |
| FR-3.5 | M | Generate at a chosen aspect ratio from a fixed set (1:1, 4:5, 3:4, 9:16, 16:9) matching common marketplace and social requirements. |
| FR-3.6 | M | Support a **background-blur/depth** control so the backdrop reads as photographic depth of field rather than a flat pasted image. |
| FR-3.7 | S | Derive the aesthetic suggestion from the product itself — a Banarasi silk saree and a contemporary linen kurta should not default to the same backdrop. |
| FR-3.8 | S | Support solid-colour and subtle-gradient backgrounds as first-class presets, since most marketplaces require a plain background for the primary listing image. |
| FR-3.9 | C | Allow the operator to supply their own background photograph instead of generating one. |

## FR-4 — Stage A: Relighting & compositing

This stage is what separates a believable result from an obvious paste-up. It is not optional.

| ID | Priority | Requirement |
|---|---|---|
| FR-4.1 | M | Estimate the dominant light direction, colour temperature and intensity of the generated background. |
| FR-4.2 | M | Relight the subject to match that estimate, adjusting highlight direction and shadow density on the product itself. |
| FR-4.3 | M | Synthesise a **contact shadow** grounding the subject to the surface it appears to rest on. A floating subject with no shadow is a rejected output. |
| FR-4.4 | M | Match colour grading between subject and background (white balance, black point, saturation) so they read as one exposure. |
| FR-4.5 | M | **Preserve product truth.** Relighting may alter luminance and local contrast; it must not alter hue of the product beyond the tolerance in [NFR-Q2](03-non-functional-requirements.md). Where relighting risks drift, the original product pixels are composited back with luminance-only blending. |
| FR-4.6 | M | Feather and refine the composite edge so no halo, dark rim, or aliasing is visible at 100% zoom. |
| FR-4.7 | S | Offer a light-direction override control for the operator. |
| FR-4.8 | C | Generate a soft reflection beneath the product for glossy-surface presets. |

## FR-5 — Stage B-A (apparel): Model generation

> Applies to the **apparel line only**. The jewellery line generates no human model —
> see [FR-6J](#fr-6j--stage-b-j-jewellery-plates-placement-and-occlusion).

| ID | Priority | Requirement |
|---|---|---|
| FR-5.1 | M | Generate a full-body or three-quarter human model image suitable to receive a garment. |
| FR-5.2 | M | Accept an operator-supplied **reference face image** and transfer that identity onto the generated model. |
| FR-5.3 | M | Maintain an **identity library**: a saved persona stores the reference image, its face embedding, the generation seed, and body/appearance attributes, so the same model can be reused across the whole catalogue. |
| FR-5.4 | M | Expose controllable model attributes: apparent age band, skin tone, body type, hair style, and pose. Defaults must be selectable, not hardcoded. |
| FR-5.5 | M | Support a fixed pose set (front, three-quarter, walking, seated) so a catalogue can be shot in a consistent stance. |
| FR-5.6 | M | Verify identity consistency after generation and flag outputs falling below the similarity threshold rather than shipping a stranger's face. |
| FR-5.7 | M | Render hands and feet acceptably, or crop to a framing that excludes them. An image with malformed hands must be caught by the quality gate, not by the customer. |
| FR-5.8 | M | Refuse to run when the reference face is detected as a minor. |
| FR-5.9 | S | Support multiple saved personas and let the operator assign one per collection. |
| FR-5.10 | C | Generate a matching model for the chosen background aesthetic (styling, jewellery, makeup register). |

## FR-6 — Stage B-A (apparel): Garment try-on

> Applies to the **apparel line only**.

| ID | Priority | Requirement |
|---|---|---|
| FR-6.1 | M | Warp and render the source garment onto the generated model so it follows body shape and pose. |
| FR-6.2 | M | Preserve garment identity: print, weave, embroidery placement, border patterns, and colour must remain recognisably the same garment. This is the single most important correctness property of Stage B. |
| FR-6.3 | M | Preserve text and logos on the garment without corruption, or flag the image for manual review when they cannot be preserved. |
| FR-6.4 | M | Generate a human-parsing map and pose keypoints for the model as try-on inputs. |
| FR-6.5 | M | Render realistic garment-body interaction: folds at the joints, occlusion by arms, and correct layering at the neckline. |
| FR-6.6 | M | Support exactly two garment classes: **evening gowns** (single-piece, fitted-to-flared) and **lehengas / langas** (fitted blouse + long flared skirt, with optional dupatta or voni drape). Both North Indian lehenga and South Indian langa/langa-voni are handled as one class with drape variation controlled by preset. Sarees are explicitly out of scope — their pleated unstitched drape is outside the training distribution of every available try-on model. |
| FR-6.6a | M | Handle the two-piece structure of a lehenga: blouse and skirt are separate garment regions and may be supplied as separate source images. |
| FR-6.6b | S | Render the dupatta / voni drape. Where the underlying model cannot place it convincingly, fail explicitly rather than producing a distorted result, and allow the garment to render without it. |
| FR-6.7 | S | Compose Stage A and Stage B — place the dressed model into the generated Indian backdrop with consistent lighting. |
| FR-6.8 | C | Add complementary styling items (dupatta, footwear) that the operator did not supply. |

## FR-6J — Stage B-J (jewellery): Plates, placement and occlusion

> Applies to the **jewellery line only**. This line generates **no human model and no
> garment**. It renders a body-part crop with the real product composited onto it.
>
> The governing principle is stricter than for apparel. A customer buying a ₹80,000
> necklace is buying *that exact piece* — every link, every stone. Regenerating it is
> not a quality risk to be gated, it is a misrepresentation. Therefore the jewellery
> line is **deterministic compositing, not generative synthesis**.

### FR-6J.1 — Body-part plate library

| ID | Priority | Requirement |
|---|---|---|
| FR-6J.1.1 | M | Maintain a **curated library of body-part plates**: hand/wrist, neck/décolletage, ear/side-of-face, and finger. Plates are produced once, reviewed by a human, and reused across the catalogue. |
| FR-6J.1.2 | M | Ship at least two skin tones per body part at Phase 1, with the library extensible by the operator. |
| FR-6J.1.3 | M | Every plate carries stored metadata: alpha matte, anchor landmarks, **a real-world scale reference** (e.g. wrist width in mm), light direction, and an approval flag. |
| FR-6J.1.4 | M | Only human-approved plates may be used in production output. An unapproved plate is selectable in preview only. |
| FR-6J.1.5 | M | Plate landmarks and mattes are computed once at plate-creation time and cached, not recomputed per image. |
| FR-6J.1.6 | S | Allow plates to be sourced from photographs of real hands/necks as an alternative to generated plates, with the same metadata contract. |
| FR-6J.1.7 | S | Support multiple camera angles per body part (e.g. wrist from front, from three-quarter). |

### FR-6J.2 — Framing

| ID | Priority | Requirement |
|---|---|---|
| FR-6J.2.1 | M | Render **only the relevant body part**. A bangle image shows hand and wrist; a necklace image shows neck and décolletage; an earring image shows ear and adjacent face; a ring image shows fingers. No full model, ever. |
| FR-6J.2.2 | M | Never render clothing in the jewellery line. Where a plate's crop boundary would reach a garment edge, the crop is tightened instead. |
| FR-6J.2.3 | M | Provide per-type crop presets defining framing and safe margins, so a product category renders consistently across the catalogue. |
| FR-6J.2.4 | M | For earrings, crop so that the face is partial and non-identifying — ear, jawline and hair, not a recognisable portrait. |

### FR-6J.3 — Landmark detection & fitting

| ID | Priority | Requirement |
|---|---|---|
| FR-6J.3.1 | M | Detect anchor landmarks on the plate appropriate to the product type: wrist axis and width for bangles, neck curve and sternal notch for necklaces, earlobe point and ear plane for earrings, finger axis and joint positions for rings. |
| FR-6J.3.2 | M | **Scale the product to true physical size.** Each product carries its real dimensions (bangle inner diameter, necklace length, ring size); each plate carries a real-world scale reference. Fitting resolves the two. |
| FR-6J.3.3 | M | Block export when a product has no dimensions recorded. A jewellery image at the wrong scale misrepresents the product and is worse than no image. |
| FR-6J.3.4 | M | Apply a perspective/cylindrical warp so the piece follows the anatomy's curvature — a bangle wraps a wrist cylinder, a chain follows the neck curve — rather than being pasted flat. |
| FR-6J.3.5 | M | Allow manual adjustment of position, rotation and scale in the UI, with the fitted result as the starting point. |
| FR-6J.3.6 | S | Detect and warn when a product's dimensions are implausible for the selected plate (e.g. a 2.2 in bangle on a wide-wrist plate). |

### FR-6J.4 — Occlusion & contact

This is the stage that separates a believable image from a sticker.

| ID | Priority | Requirement |
|---|---|---|
| FR-6J.4.1 | M | Clip the product by the body part's alpha so portions that pass **behind** the anatomy are hidden — the back arc of a bangle, the rear span of a chain, the post of an earring. |
| FR-6J.4.2 | M | Support front/back separation of a product so the rear portion renders behind the limb and the front portion in front of it, where the source image contains both. |
| FR-6J.4.3 | M | Render a contact shadow where the piece meets skin, and an ambient-occlusion darkening in the gap between piece and body. |
| FR-6J.4.4 | M | Render skin compression or overlap where a piece rests against soft tissue, or crop to avoid the interaction where it cannot be rendered convincingly. |
| FR-6J.4.5 | S | Render a soft reflection of skin tone onto polished metal facing the body. |

### FR-6J.5 — Material fidelity

| ID | Priority | Requirement |
|---|---|---|
| FR-6J.5.1 | M | Preserve the product's own pixels. The piece is composited, never regenerated. |
| FR-6J.5.2 | M | Relight the piece to match the plate and background light direction using luminance-domain adjustment only, so metal tone and stone colour do not shift. |
| FR-6J.5.3 | M | Preserve specular highlights on metal and faceted stones. Where the source highlights contradict the target scene's light direction, flag the image for review rather than silently accepting a physically wrong result. |
| FR-6J.5.4 | M | Meet the colour-fidelity tolerance of [NFR-Q2](03-non-functional-requirements.md) on the product region — gold tone and gemstone hue are the product. |
| FR-6J.5.5 | S | Suppress reflections of the original shooting environment (white acrylic, softbox rectangles) visible in polished surfaces. |

### FR-6J.6 — Jewellery quality gates

| ID | Priority | Requirement |
|---|---|---|
| FR-6J.6.1 | M | **Scale gate** — verify the rendered product size against its declared dimensions and the plate's scale reference. Block on deviation beyond tolerance. |
| FR-6J.6.2 | M | **Occlusion gate** — verify no product pixels are drawn over a region the anatomy should occlude. |
| FR-6J.6.3 | M | **Product-integrity gate** — verify the composited product matches the source cutout structurally, catching any accidental regeneration. |
| FR-6J.6.4 | M | **Framing gate** — verify no garment and no identifying face is present in the output. |

---

## FR-7 — Refinement & export

| ID | Priority | Requirement |
|---|---|---|
| FR-7.1 | M | Upscale the final image to at least 2048 px on the long edge without introducing plastic-looking texture or hallucinated detail on the product. |
| FR-7.2 | M | Detect and repair face artifacts at native resolution before upscaling. |
| FR-7.3 | M | Export to JPEG (quality-configurable), PNG, and WebP. |
| FR-7.4 | M | Export **marketplace presets** — named output profiles with fixed dimensions, aspect ratio, background rule and file-size cap, so one render produces every required variant. |
| FR-7.5 | M | Write outputs to a structured, dated folder alongside the job manifest ([doc 07](07-data-model.md)). |
| FR-7.6 | S | Embed C2PA content credentials marking the image as AI-generated. |
| FR-7.7 | S | Optionally burn in or attach an AI-disclosure label per [doc 08](08-licensing-and-compliance.md). |
| FR-7.8 | C | Batch-export a contact sheet for review. |

## FR-8 — Quality gates

Automated checks that run before an image is presented as finished. Each gate either
passes, warns, or blocks; blocked images are surfaced to the operator for review.

| ID | Priority | Requirement |
|---|---|---|
| FR-8.1 | M | **Colour fidelity gate** — compare product-region colour against the source and block on drift beyond tolerance. |
| FR-8.2 | M | **Identity gate** — compare the output face embedding against the persona's stored embedding and block below threshold. |
| FR-8.3 | M | **Anatomy gate** — detect extra or missing fingers, limbs and duplicated features; block on failure. |
| FR-8.4 | S | **Structural gate** — compare garment print/texture between source and output and warn on significant loss. |
| FR-8.5 | S | **Aesthetic gate** — score the composite and warn on low scores. |
| FR-8.6 | M | Never silently discard a blocked image. Blocked results are retained with their failure reason recorded in the manifest. |

## FR-9 — User interface

| ID | Priority | Requirement |
|---|---|---|
| FR-9.1 | M | Local browser UI, bound to localhost only, no authentication, no external network exposure by default. |
| FR-9.2 | M | Single-image workflow: upload → configure → run → preview → accept or regenerate. |
| FR-9.3 | M | Show live progress per stage with the current stage named, plus a cancel control. A multi-minute run with no feedback is unacceptable. |
| FR-9.4 | M | Present intermediate artifacts (mask, matte, background, composite, try-on) so a failure is diagnosable without reading logs. |
| FR-9.5 | M | Regenerate any single stage without re-running the whole pipeline. |
| FR-9.6 | M | Side-by-side before/after comparison at full resolution. |
| FR-9.7 | M | Surface quality-gate results with the specific reason for any block. |
| FR-9.8 | M | Show which execution backend (local / remote) each stage used, and the elapsed time. |
| FR-9.9 | S | Batch queue view with per-item status. |
| FR-9.10 | S | Preset management — create, edit, duplicate, delete aesthetic presets from the UI. |

## FR-10 — Execution backends

| ID | Priority | Requirement |
|---|---|---|
| FR-10.1 | M | Every pipeline stage declares its VRAM requirement and is routed to an execution backend that can satisfy it. |
| FR-10.2 | M | Support a **local** backend (this machine's GPU, CPU fallback) and a **remote** backend (rented GPU or hosted inference). Both must be available simultaneously; neither is a fallback for the other. |
| FR-10.3 | M | Routing policy is configurable per stage: `local_only`, `prefer_local`, `remote_only`. Default policy is defined in [doc 04](04-architecture.md). |
| FR-10.3a | M | The system declares an **active hardware profile** ([NFR-H1](03-non-functional-requirements.md)) describing available VRAM and supported precisions. Routing resolves each stage's policy against that profile at runtime. |
| FR-10.3b | M | Detect the installed GPU at startup and select the matching profile automatically, with manual override. Upgrading the GPU must require **no change to pipeline configuration** — capability that becomes locally available is used automatically. |
| FR-10.3c | M | Profile-conditional settings (working resolution, precision, CPU offload, model tier, model residency) are supplied by the profile, never hardcoded in a stage (NFR-H1a). |
| FR-10.3d | M | Allow the operator to force a stage to the remote backend on a profile that could run it locally — for speed, for a heavier model tier, or to keep the workstation free. |
| FR-10.4 | M | Local and remote backends must execute the **same workflow definition**, so results are comparable and the remote path is not a separate implementation that drifts. |
| FR-10.5 | M | When a stage is routed remotely, warn the operator that image data leaves the machine, and require explicit opt-in the first time. |
| FR-10.6 | M | Fail clearly when a remote backend is unavailable or uncredentialed. Never fall back to a local run that will OOM or take an hour. |
| FR-10.7 | S | Report estimated cost and elapsed time for remote executions. |
| FR-10.8 | M | Load models on demand and unload them when a stage completes. Holding two large models resident is not possible in 4 GB. |

## FR-11 — Configuration & reproducibility

| ID | Priority | Requirement |
|---|---|---|
| FR-11.1 | M | Record every parameter of a run — model versions and hashes, seeds, prompts, preset, backend — in the job manifest. |
| FR-11.2 | M | Re-running a manifest on the same backend must reproduce the same output. |
| FR-11.3 | M | Pin model weights by revision hash, not by floating tag. |
| FR-11.4 | M | Human-editable configuration in a versioned file; no settings that exist only in UI state. |
| FR-11.5 | S | Export and import preset packs as a single file for sharing between machines. |

## FR-12 — Safety and content policy

| ID | Priority | Requirement |
|---|---|---|
| FR-12.1 | M | Block generation of nude or sexualised model imagery, and of apparent minors, at the model-generation stage. |
| FR-12.2 | M | Record in the manifest that the model is AI-generated, for every Stage B output. |
| FR-12.3 | M | Require the operator to affirm, per identity persona, that they hold rights to the reference face. |
| FR-12.4 | W | Face-swapping onto photographs of real people not supplied as an owned reference. Out of scope for this project. |
