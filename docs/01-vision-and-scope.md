# 01 — Vision & Scope

## 1.1 Problem statement

Producing catalogue imagery for Indian apparel, jewellery and home-decor brands is
expensive and slow. A single product shoot requires a studio, a photographer, a
stylist, a human model, and a retoucher; turnaround is measured in weeks and cost
scales linearly with SKU count. Small and mid-size sellers therefore ship product
listings with flat, poorly-lit phone photographs against domestic backgrounds,
which measurably depresses conversion.

Meanwhile, the raw capability to solve this exists in open-source computer-vision
and diffusion research, but it is scattered across dozens of repositories with
incompatible interfaces, undocumented VRAM requirements, and licences that quietly
forbid commercial use. There is no assembled, reproducible pipeline aimed at Indian
product aesthetics.

## 1.1a Why this project exists

Two motivations, both real, and they occasionally pull against each other. Naming them
explicitly is what lets the tension be resolved deliberately rather than by accident.

**Motivation 1 — Learning.** The owner is building this to understand computer vision,
diffusion models, and production ML pipelines by constructing one. Under this
motivation, *the process is part of the deliverable.* A black-box API that produces a
correct image teaches nothing; a pipeline whose stages can be inspected, swapped and
reasoned about teaches a great deal.

**Motivation 2 — Commercial use.** The output goes onto a live e-commerce website
selling real products to real customers. Under this motivation, *only the result
matters*, and the result carries obligations: it must be legally shippable, it must not
misrepresent the product, and it must be disclosed where required.

### Consequences of the learning motivation

- **The teaching annotations in [Architecture](04-architecture.md) are a deliverable**,
  not decoration. Documents explain mechanism, not just decisions.
- **Prefer inspectable to optimal.** Per-stage artifacts (AD-3) and visible intermediates
  (FR-9.4) exist partly for debugging and partly because seeing the mask, the matte, the
  background and the composite separately is how the pipeline becomes comprehensible.
- **Prefer assembling open components to calling a hosted endpoint.** A hosted try-on API
  would be faster to integrate and would teach nothing about parsing, pose, warping or
  occlusion. This reinforces AD-1 and AD-6 for reasons independent of cost.
- **Build the ladder, not the shortcut.** Where a problem has a cheap non-ML solution and
  an expensive ML one, take the cheap one *and understand why it suffices* — as with
  AD-7, where geometry beats generation for jewellery.

### Consequences of the commercial motivation

- **Licensing is binding, not academic.** Output published on a storefront selling
  products is unambiguously commercial use. Models licensed for research only are
  unusable, regardless of quality. This is now a confirmed constraint, not a hypothetical
  ([doc 08](08-licensing-and-compliance.md)).
- **Product truth is a commercial requirement.** A customer orders what they see. Colour
  drift (NFR-Q2) and jewellery scale error (NFR-Q10) cause returns, disputes and lost
  trust — they are not cosmetic defects.
- **Disclosure obligations apply.** AI-generated imagery on a storefront may require
  labelling under advertising standards and platform rules (FR-7.7, FR-12.2).
- **Quality bar is set by the storefront, not by the demo.** An image is finished when it
  can go live, not when it looks impressive in a preview.

### Resolving the tension

When learning and shipping conflict, the rule is: **learn on the spine, buy on the
edges.** Build and understand the stages that define the product — matting, fitting,
occlusion, compositing, relighting. Do not hand-roll infrastructure that teaches nothing
about images: use ComfyUI rather than reimplementing samplers, use RunPod rather than
building an orchestrator, use existing pretrained models rather than training from
scratch.

If a decision is close, favour learning in Step 1 (where nothing is shipping yet) and
favour shipping in Step 2 (where the storefront is waiting).

## 1.2 Product vision

> A single operator, on one laptop, converts a folder of plain product photographs
> into publication-ready campaign imagery — correctly cut out, placed in an
> authentically Indian setting, and worn by a consistent AI model — in minutes per
> image, at zero marginal cost, with no third-party service holding the product
> catalogue.

## 1.3 Goals

| ID | Goal | How success is measured |
|---|---|---|
| G-1 | Remove product backgrounds at production quality, including hard edges (lace, chiffon, chain links, gemstone facets) | Manual retouch needed on ≤ 10% of outputs |
| G-2 | Generate backgrounds that read as deliberately Indian, not as generic stock | Blind reviewer rates ≥ 4/5 on aesthetic-fit for ≥ 80% of outputs |
| G-3 | Preserve product truth — colour, texture, print, and silhouette must not drift | ΔE2000 colour shift ≤ 3.0 on the garment region (see [NFR](03-non-functional-requirements.md)) |
| G-4 | Dress an AI model in the garment with a **reusable, consistent face** across the catalogue | Identity cosine similarity ≥ 0.65 against the reference face, across all outputs |
| G-5 | Run on open-source components the operator controls | No mandatory paid API in the default configuration |
| G-6 | Be operable by a non-ML user | A first-time operator completes one image end-to-end without reading source code |
| G-7 | **Improve storefront conversion** — the commercial purpose. Listings look professionally shot rather than phone-photographed | Replaced listing imagery on the live e-commerce site; measured against the previous images where the platform supports it |
| G-8 | **Teach the owner how this works** — the learning purpose. Each stage is understandable, inspectable and swappable | The owner can explain what each stage does and why, and can replace any single model without touching the orchestrator |

## 1.4 Non-goals

Explicitly out of scope. Listing these prevents scope creep later.

- **Video, animation, or 360° spins.** Still images only.
- **A photo editor.** The system produces finished images; it does not offer
  layer-based manual editing. Outputs are handed to Photoshop/GIMP if touch-up is needed.
- **Catalogue / PIM / storefront management.** No inventory, pricing, or listing sync.
  The pipeline reads a folder and writes a folder.
- **Real human likenesses.** The system will not be built to reproduce the face of an
  identifiable real person other than one the operator has documented rights to use.
  See [Licensing & Compliance](08-licensing-and-compliance.md).
- **Multi-user SaaS.** Single-operator, single-machine, local application. No accounts,
  no tenancy, no network exposure beyond localhost.
- **Training foundation models from scratch.** Fine-tuning small adapters (LoRA) is in
  scope; pre-training is not.
- **Garment fit simulation / physics.** The try-on stage is appearance-level image
  synthesis. It does not model drape, size, or physical fit, and must not be presented
  to end shoppers as a size-accurate preview.

## 1.5 Users

All three roles are currently the **same person** — the owner of both businesses. They
are separated because they have genuinely different needs, and because the operator role
may later be delegated to someone else.

**The Operator.** Processes the catalogue. Comfortable with a browser and a file
explorer. Judges output by eye, in seconds, and needs an obvious "regenerate" button when
an image is wrong. This is who the UI is designed for, and why NFR-U3 bans ML
terminology from the primary interface.

**The Maintainer.** Installs and updates the stack, swaps models, tunes prompts, adds
aesthetic presets, and manages the remote backend. Works at the CLI and config files.
Needs the pipeline reproducible and debuggable.

**The Learner.** Wants to understand what each stage does and why it is built that way.
Served by the teaching annotations in the documentation, by per-stage artifacts being
visible rather than hidden, and by the deliberate choice to assemble open components
rather than call an opaque endpoint (§1.1a).

**The Customer** is not a user of this system, but is its ultimate judge. They see only
the output, on a storefront, and decide whether to buy — and later, whether what arrived
matches what they were shown. That second judgement is why product truth is enforced by
hard gates rather than left to review.

## 1.6 Scope by phase

The system serves **two separate businesses**, which produce separate imagery and are
never combined in one photograph (FR-1.6a).

> **Priority as of 2026-08-21: Business 1 is prioritised; Business 2 (apparel) is
> deprioritised and paused.** Business 1's three product families are confirmed against
> 28 real sample photographs in [doc 10](10-input-image-assessment.md):
> **bangles** (18, silk thread stacks — need a wrist plate), **flower jewellery** (6,
> multi-part bridal sets — flat-lay), and **Diwali decor** (4, Shubh Labh door hangings —
> not worn at all, placed in a doorway scene).
>
> Two of the three need no plate library, no landmarks and no occlusion logic, which
> makes them shippable at the end of M1. The decor family also revives the home-decor
> line previously marked deferred in §1.6.

| | **Jewellery line** | **Apparel line** |
|---|---|---|
| Products | Bangles, necklaces, earrings, rings | Evening gowns, lehengas / langas |
| Subject shown | Body part only — hand, wrist, neck, ear, finger | Full or three-quarter human model |
| Method | Deterministic compositing of the real product | Generative try-on |
| Compute on `dev` (4 GB, today) | **All stages local except matting** — see the note below | Cloud required |
| Compute on `ref` (16 GB, after upgrade) | Fully local, ~3× faster | **Fully local** |
| Marginal cost per image | One matting call on `dev`, zero on `ref` | Cloud cost on `dev`, zero on `ref` |

> **Corrected 2026-08-22.** This table previously read "Fully local" and "Zero
> on any profile" for the jewellery line. Measured on the card, matting does
> not run on 4 GB: BiRefNet fp32 at 1024 px runs out of memory, and fp16 fits
> but returns an all-NaN alpha — silently, since NaN cast to `uint8` is a
> black mask. Turing has no usable bf16. Every other stage does run locally at
> full speed, so the correction is one stage wide, but that stage is the first
> in the spine and nothing can skip it. `docs/11-implementation.md` §11.1.
| Blocking licence risk | Low | High — the best try-on and identity models are research-only |

### Sequencing — decided

The project proceeds in **three steps defined by available compute**, not by feature
appeal. The GPU upgrade is roughly three to four months out, so nothing blocks on it.

| Step | Compute | Delivers |
|---|---|---|
| **Step 1** | Current machine (`dev`) | The complete jewellery line, end to end |
| **Step 2** | Paid cloud (`cloud`) | Plate creation, then the full apparel line |
| **Step 3** | Upgraded desktop (`ref`) | Nothing new — everything already built, now local and free |

**Jewellery is built first**, which follows directly from the Step 1 directive and is
independently supported by three arguments:

1. **It is what runs on current hardware.** On profile `dev` the jewellery line runs
   fully locally and apparel does not run locally at all.
2. **It sidesteps the licensing problem, and that is hardware-independent.** It needs no
   garment try-on model and no face identity model — precisely the two categories where
   the strongest open-source options forbid commercial use
   ([doc 08](08-licensing-and-compliance.md)). No GPU purchase and no cloud spend changes
   a licence.
3. **It is deterministic**, so it exercises the shared spine — ingest, matting,
   background, relight, refine, export — without generative uncertainty. Spine bugs stay
   distinguishable from model behaviour.

**Step 3 delivers no new features by design.** If the upgrade required building anything,
the hardware-profile abstraction (AD-9, NFR-H1a) has failed. Treat the upgrade as pure
margin — faster, cheaper, more private — never as a capability being waited on.

Milestone-level detail with acceptance criteria lives in [Roadmap](09-roadmap.md).

### Phase content, whichever order is chosen

**Jewellery line.** Plate library build (~20 vetted body-part plates, one-time),
landmark detection per product type, true-scale fitting, occlusion and contact shadow,
shared background and export. Gated on scale accuracy, occlusion correctness, product
integrity and framing.

**Apparel line.** Model generation with a reusable identity persona, garment try-on for
gowns and lehengas/langas, identity lock, shared background and export. Gated on colour
fidelity, print retention, identity consistency and anatomy.

**Phase 3 — throughput and consistency.** Batch queue, aesthetic LoRA fine-tuned on
curated Indian reference imagery, expanded plate and persona libraries, per-brand preset
packs.

### Home decor — status

The original brief mentioned home decor alongside apparel and jewellery. It has not
been specified since and is **not currently scoped**. It is neither in Phase 1 nor
planned; treat it as deferred pending a decision.

## 1.7 Key assumptions

These are assumptions, not verified facts. Each one, if wrong, changes the plan.

- **A-1.** Input photographs are reasonably lit and in focus, at ≥ 1024 px on the short
  edge. The pipeline enhances images; it does not rescue unusable ones.
- **A-2.** For try-on, the garment is photographed either flat-lay or on a mannequin,
  front-facing. Crumpled or heavily folded garments will fail.
- **A-2a.** For jewellery, the piece is photographed against a plain background, and the
  source image shows the whole piece — including portions that will render behind the
  body — so front/back separation is possible (FR-6J.4.2).
- **A-2b.** Every jewellery product has recorded physical dimensions (bangle inner
  diameter, chain length, ring size). Without them the piece cannot be rendered at true
  scale and export is blocked (FR-6J.3.3).
- **A-3.** The operator supplies the model face as a reference image and holds the
  rights to use it. Applies to the apparel line only — the jewellery line shows no face.
- **A-4.** Output is destined for a **live e-commerce storefront** selling real products,
  plus social campaigns. This is **confirmed commercial use**, which makes model
  licensing a binding constraint rather than a precaution, and means AI-generated imagery
  must carry disclosure where the destination platform or jurisdiction requires it.
- **A-4a.** The storefront's image requirements — dimensions, aspect ratios, file-size
  caps, background rules for primary listing images — are known and drive the export
  presets of FR-7.4. These must be captured before M1's export stage is built.
- **A-5.** Paid remote GPU capacity is acceptable and is a permanent part of the design,
  not a stopgap. Local and remote execution coexist; the operator chooses per stage
  (FR-10.3d).
- **A-6.** A GPU upgrade to the `ref` profile (16 GB) is planned but not committed. The
  system must run today on profile `dev` and must exploit `ref` automatically when it
  arrives, with no pipeline configuration changes (FR-10.3b).

## 1.8 Principal risks

| Risk | Impact | Mitigation |
|---|---|---|
| 4 GB VRAM cannot host try-on or identity models | Apparel line unrunnable locally on profile `dev` | Declared hardware profiles (AD-9) plus a remote backend running the identical workflow definition. Resolved entirely by a 16 GB GPU; no code change required |
| Hardware assumptions leak into stage logic, so an upgrade doesn't deliver its benefit | Money spent on a GPU that the pipeline can't exploit | NFR-H1a: profiles supply resolution, precision, offload and residency settings; stages never hardcode them |
| Attractive models carry non-commercial licences | Legal exposure if output is sold | Licence tier recorded per model and enforced in config; see [doc 08](08-licensing-and-compliance.md) |
| Diffusion alters product colour or print | Output is commercially useless — the customer receives a different item | Hard colour-fidelity gate; product pixels composited back over generated regions rather than regenerated |
| "Indian aesthetic" collapses into cliché (always a marigold-and-marble courtyard) | Catalogue looks repetitive | Structured aesthetic taxonomy with regional and modern registers; variation enforced at the preset level — see [doc 06](06-aesthetic-spec.md) |
| Generated faces drift between images | Catalogue looks like different models | Identity adapter + fixed seed + stored identity embedding, verified by similarity gate |
| Generated hands are malformed — and bangles and rings both require a hand in frame | Unusable jewellery output, or a six-fingered hero image | Curated plate library: generate ~20 hands once, vet each by hand, reuse forever. An unapproved plate cannot reach production (FR-6J.1.4) |
| Jewellery composited at the wrong scale | Misrepresents the product; undetectable until the parcel arrives | Physical dimensions required per product, real-world scale reference per plate, hard ±5% gate (NFR-Q10) |
| Metal and gemstone reflections describe the original studio, not the new scene | Jewellery looks pasted in | Luminance-only relighting, highlight preservation, and flagging contradictions for human review (FR-6J.5.3). Long-term fix is upstream shooting practice |
