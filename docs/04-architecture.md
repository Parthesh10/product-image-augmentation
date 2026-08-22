# 04 — Architecture (annotated & explained)

This document does double duty. It specifies the architecture, and it teaches the
concepts the architecture rests on. Teaching material is marked:

> 📚 **Teaching point** — background you need to evaluate the decision next to it.

Read Part I first if the vocabulary is new. Part II is the actual specification.

---

# Part I — Foundations

You cannot judge this architecture without understanding four things: how a diffusion
model consumes memory, what "cutting out a product" really means, what a try-on model
actually does, and why orchestration is a separate concern from inference.

## 1.1 What a diffusion model is, mechanically

> 📚 **Teaching point — the generation loop**
>
> A text-to-image diffusion model does not "draw". It starts with a grid of pure random
> noise and repeatedly *subtracts predicted noise* from it. After 20–50 repetitions the
> noise has been sculpted into an image. Each repetition is called a **step**.
>
> Four components cooperate:
>
> | Component | Job | Rough size (SDXL, fp16) |
> |---|---|---|
> | **Text encoder** (CLIP) | Turns your prompt into a numeric vector the model can condition on | ~1.6 GB |
> | **UNet** (or DiT) | The workhorse. Given a noisy image and the prompt vector, predicts what noise to remove. Runs *once per step* | ~5.1 GB |
> | **Scheduler** | Decides how much noise to remove at each step. Pure math, no weights | ~0 |
> | **VAE** | Compresses images into "latent space" and decompresses them back to pixels | ~0.16 GB |
>
> The UNet dominates. It is the thing that runs 20–50 times, and it is the thing that
> fills your GPU.

> 📚 **Teaching point — latent space, and why it exists**
>
> Running diffusion directly on a 1024×1024×3 pixel image would be ruinously expensive.
> So Stable Diffusion works in **latent space**: the VAE compresses the image 8× in each
> dimension into a 128×128×4 tensor. That is ~48× less data. All the denoising steps
> happen in this compressed space, and only at the very end does the VAE decode back to
> pixels.
>
> This is why you'll see two very different memory behaviours in one pipeline: the
> denoising loop is *small and slow* (many steps, small tensors), and the final VAE
> decode is *one shot but huge* (a single operation that materialises full-resolution
> activations). They need different optimisations, which is why "attention slicing" and
> "tiled VAE" are separate settings.

## 1.2 Where VRAM actually goes

> 📚 **Teaching point — the memory equation**
>
> GPU memory during inference holds four things:
>
> ```
> VRAM = model weights + activations + attention buffers + framework overhead
> ```
>
> - **Weights** are fixed and knowable. SD 1.5 in fp16 ≈ 2.1 GB total. SDXL ≈ 6.9 GB.
>   Flux.1 (12B params) ≈ 24 GB. This is the number that decides whether a model *can*
>   run at all.
> - **Activations** are the intermediate tensors produced as data flows through the
>   network. They scale with image resolution and batch size.
> - **Attention buffers** are the expensive surprise. Self-attention compares every
>   spatial position with every other position. At a 64×64 latent that's 4,096 positions,
>   so the attention matrix has 4,096² ≈ 16.7 million entries — *per attention head, per
>   layer*. Attention cost grows with the **square** of pixel count. Doubling resolution
>   quadruples this.
> - **Overhead** is PyTorch's allocator, CUDA context, and cuDNN workspaces. Budget
>   300–500 MB you never get back.

> 📚 **Teaching point — the three escape hatches, and what each costs you**
>
> | Technique | What it does | What it costs |
> |---|---|---|
> | **fp16 / half precision** | Stores weights as 16-bit instead of 32-bit floats | Halves memory. On modern GPUs it also doubles speed via tensor cores — **but the GTX 1650 has no tensor cores**, so you get the memory saving and almost none of the speed |
> | **Attention slicing / chunking** | Computes the giant attention matrix in slices instead of all at once | Big memory saving, ~10–20% slower |
> | **Tiled VAE** | Decodes the final image in overlapping tiles instead of one pass | Makes final decode memory nearly independent of output resolution. Slight risk of seam artifacts |
> | **Sequential CPU offload** | Keeps most of the model in system RAM, moving one layer at a time to the GPU | Dramatic memory saving — lets a 7 GB model run in ~3 GB. Costs **3–10× slowdown**, because every step shuffles weights across the PCIe bus |
> | **Quantisation** (int8, fp8, GGUF) | Stores weights at lower precision than 16-bit | Large memory saving, small quality loss. fp8 needs Ada-generation hardware; int8/GGUF works more broadly but is slow without hardware support |
>
> Offloading is the one that matters here. It converts an *impossible* run into a *slow*
> run — but only up to a point. It cannot help when several models must be resident
> simultaneously, because there is nothing to offload *to* while they're all in use.

> 📚 **Teaching point — VRAM is the capability axis; compute is only the speed axis**
>
> This is the single most useful thing to internalise about GPU selection for this
> workload, and it is counter-intuitive if you come from gaming benchmarks.
>
> **VRAM decides what can run at all.** A model whose weights plus activations exceed
> available memory does not run slowly — it fails. There is no partial credit.
> **Compute decides how fast it runs** once it fits. A card with half the cores takes
> twice as long; a card with half the memory may take forever.
>
> Two consequences for buying decisions:
>
> - The RTX 5070 Ti and RTX 5080 both ship **16 GB**. They differ by ~20% in CUDA cores.
>   For this pipeline they have **identical capability** and differ only in speed — so
>   the cheaper card reaches the same profile.
> - The RTX 5090's 32 GB is a genuine capability jump, not a speed one: it unlocks Flux
>   at full precision, LoRA training, and multi-model residency.
>
> The current GTX 1650 illustrates the other end. It is a Turing **TU117** — the GTX
> 16-series was Turing with the expensive parts removed, so it has **no tensor cores**.
> fp16 halves its memory but barely changes its speed, and no bf16, fp8 or
> FlashAttention-2 is available. At ~3.4 GB usable it sits below the threshold for
> try-on entirely: try-on needs a garment encoder, pose map, parse map, denoiser and VAE
> **resident simultaneously**, and offloading cannot help when everything must be present
> at once.
>
> That is why the architecture keys off **declared hardware profiles**
> ([NFR-H1](03-non-functional-requirements.md)) rather than one machine. The 4 GB card
> is a profile, not a premise.

## 1.3 Conditioning: how you steer a diffusion model

> 📚 **Teaching point — prompts are the weakest control**
>
> Text prompts give you *theme*, not *control*. Production pipelines steer generation
> with three additional mechanisms, and this project uses all three:
>
> - **ControlNet** — a parallel network that conditions generation on a structural input:
>   a depth map, an edge map, a pose skeleton, a segmentation map. This is how you say
>   "generate a courtyard, but the archway goes *here*". Costs ~1.4 GB extra (SD1.5) on
>   top of the base model.
> - **IP-Adapter** — conditions generation on a *reference image* rather than text.
>   "Make it look like this" instead of "make it look ornate". Face-specific variants
>   (IP-Adapter FaceID and similar) are how identity transfer works. Cheap: ~50–700 MB.
> - **LoRA** — a small set of low-rank weight deltas that nudge the base model toward a
>   style or subject, trained on as few as 20–50 images. Typically 10–200 MB, merged into
>   the base model at load. This is the mechanism for the Phase 3 "Indian aesthetic LoRA".
>
> Note the additive memory cost. A base model that "fits" in 3.4 GB stops fitting once
> you add a ControlNet and two adapters. Budget the *composed* graph, not the checkpoint.

> 📚 **Teaching point — txt2img vs img2img vs inpainting**
>
> - **txt2img** starts from pure noise. Full creative freedom, no input image.
> - **img2img** starts from *your image plus some noise*. How much noise is the
>   **denoising strength** (0.0–1.0). At 0.3 you get a light restyle; at 0.8 the original
>   is barely a suggestion. This single number is the most misunderstood dial in
>   diffusion, and the one most likely to silently destroy your product's colour.
> - **Inpainting** regenerates only inside a mask, keeping everything outside untouched.
>   This is what background replacement *should* use.
>
> A crucial subtlety: even in inpainting, most implementations re-encode and re-decode
> the **whole image** through the VAE, which introduces small colour and detail drift
> everywhere — including on your product. That drift is exactly what NFR-Q2 measures,
> and it's why AD-5 composites original pixels back rather than trusting the output.

## 1.4 Segmentation, matting, and why they are different

> 📚 **Teaching point — a binary mask is not a cutout**
>
> **Segmentation** answers a yes/no question per pixel: product or background. The output
> is a hard-edged binary mask. It's fast and it's wrong at every boundary.
>
> Real images have pixels that are *partly* product. A strand of hair crossing a pixel,
> the sheer edge of a chiffon dupatta, the thin gap between chain links — these are
> genuinely 40% foreground, 60% background. Forcing them to 0 or 1 gives you the
> jagged, cut-with-scissors look that instantly reads as "automated".
>
> **Matting** solves the real equation:
>
> ```
> observed_pixel = α · foreground + (1 − α) · background     where α ∈ [0, 1]
> ```
>
> The output is an 8-bit **alpha channel** with 256 levels of transparency. This is the
> difference between output you can sell and output you can't — which is why FR-2.2
> states plainly that a binary cutout is not acceptable.

> 📚 **Teaching point — trimaps and colour spill**
>
> Classical matting needs a **trimap**: a three-region map marking definite foreground,
> definite background, and an "unknown" band along the boundary where α is solved.
> Modern models generate the trimap internally, but the concept explains the
> architecture — segmentation produces the mask, the mask is dilated into an unknown
> band, and the matting model solves α only in that band. Cheap and accurate.
>
> **Colour spill** is the second boundary problem. Photograph a white saree against a
> green wall and the edge pixels are tinted green — physically, light bounced. Composite
> that onto a warm courtyard and you get a green rim. Spill suppression estimates and
> removes the contaminating colour before compositing (FR-2.7).

## 1.5 Why relighting is not optional

> 📚 **Teaching point — what makes a composite look fake**
>
> People detect fake composites through three cues, in this order:
>
> 1. **Missing contact shadow.** A subject with no shadow appears to hover. This is the
>    single strongest tell, and the cheapest to fix.
> 2. **Mismatched light direction.** Product lit from the left, backdrop lit from the
>    right. The viewer can't articulate it but immediately reads the image as wrong.
> 3. **Mismatched colour temperature.** A product shot under cool 6500K daylight pasted
>    into a warm 3000K lamplit courtyard.
>
> Relighting models (IC-Light and similar) handle 2 and 3 by re-rendering the subject's
> shading to match an estimated light environment, while preserving its albedo — the
> intrinsic colour. Contact shadow (1) can be synthesised geometrically from the alpha
> matte, which is cheaper and more controllable than asking a diffusion model for it.
>
> This is why `relight` and `composite` are separate stages: one is learned, one is
> deterministic, and you want to be able to fix either without redoing the other.

## 1.6 What a virtual try-on model actually does

> 📚 **Teaching point — the try-on problem**
>
> "Put this garment on this person" decomposes into four sub-problems:
>
> 1. **Human parsing** — a per-pixel semantic map of the model: hair, face, torso, left
>    arm, right arm, upper clothes, lower clothes, skin. Produced by a dedicated parsing
>    network. Tells the try-on model *which region to replace*.
> 2. **Pose estimation** — a skeleton of 18–25 keypoints (shoulders, elbows, wrists,
>    hips), sometimes extended to a dense body-surface map. Tells the model *how the body
>    is oriented*.
> 3. **Garment warping** — deforming the flat garment to follow the body. Older methods
>    (VITON, CP-VTON) used explicit thin-plate-spline warping. Modern diffusion methods
>    encode the garment with a reference network and let attention do the alignment
>    implicitly, which handles occlusion and folds far better.
> 4. **Synthesis** — inpainting the masked clothing region conditioned on the warped
>    garment, the pose, and the person.
>
> **This is why try-on is the memory-hungry stage.** At the moment of synthesis you need
> the person image, the parse map, the pose map, a *second* network encoding the garment,
> the main denoiser, and the VAE — concurrently. That co-residency is the constraint, and
> it is why offloading doesn't rescue it.

> 📚 **Teaching point — the failure mode that matters commercially**
>
> A try-on model can produce an image that is beautiful, well-lit, correctly posed — and
> shows a garment whose border pattern it *invented*. It is a generative model; plausible
> is its objective, not faithful.
>
> For a fashion catalogue this is not a cosmetic bug. The customer orders what they see.
> Hence NFR-Q3 (structural similarity of the garment region ≥ 0.80) and AD-5. Assume the
> model will hallucinate print detail and design the gate that catches it.

## 1.7 Identity: how "the same face every time" works

> 📚 **Teaching point — face embeddings**
>
> A face recognition network maps a face image to a vector of typically 512 numbers — an
> **embedding** — trained so that two photos of the same person land close together and
> two different people land far apart. "Close" is measured by **cosine similarity**: the
> angle between the vectors, from −1 to 1.
>
> Consistency across a catalogue needs three things locked together:
>
> - the **reference embedding**, stored once per persona;
> - the **generation seed**, so the same random starting noise produces the same
>   underlying person;
> - the **identity adapter** conditioning generation on that embedding.
>
> Then verification: embed the output face, compare against the stored reference, block
> below threshold (FR-8.2). Note the threshold in NFR-Q4 is a *starting value* — the
> right number depends on which recognition model you pick and must be calibrated on your
> own outputs, not copied from a paper.
>
> Embeddings are biometric data. That's why NFR-S4 treats them as regulated, not as
> another cache file.

## 1.8 Orchestration is a separate concern from inference

> 📚 **Teaching point — what an orchestrator earns you**
>
> It is tempting to write one script that loads models and processes an image top to
> bottom. On a 4 GB GPU with a 5-minute pipeline, that script fails in specific ways:
>
> - Stage 7 crashes and you lose stages 1–6.
> - You want a different background and must redo the segmentation.
> - You can't see *which* stage produced the bad output.
> - Model loads and unloads get interleaved with business logic and leak VRAM.
> - The remote path becomes a second copy of everything.
>
> The orchestration layer exists to solve exactly those. Three ideas do the work:
>
> - **The pipeline is a DAG**, not a straight line. Stages declare inputs and outputs; the
>   runner derives execution order. Adding a stage doesn't mean editing a procedure.
> - **Stages are idempotent over artifacts.** Given the same inputs and parameters, a
>   stage produces the same output — so it can be skipped if its artifact already exists,
>   or re-run in isolation.
> - **Artifacts are content-addressed.** Each output is keyed by a hash of its inputs plus
>   parameters. Change the prompt and only the affected downstream stages invalidate.
>   This is the same insight as a build system's cache, applied to image generation.

---

# Part II — The architecture

## 2.1 Guiding decisions

| # | Decision | Rationale |
|---|---|---|
| AD-1 | **ComfyUI as the inference engine**, driven headlessly over its API | Its graph format is the lingua franca of open-source diffusion. It provides node implementations for every stage here, handles model loading and offloading, and — decisively — the *same workflow JSON runs on a rented GPU unchanged*, satisfying FR-10.4. Writing raw `diffusers` code would mean building the remote path a second time. |
| AD-2 | **Python core library + Gradio UI**, not a UI with logic inside it | Keeps the pipeline scriptable and testable. The UI is a thin client over the same API the CLI uses. |
| AD-3 | **Artifact-per-stage on disk**, not in-memory pipelines | Enables resume-after-failure (NFR-R1), per-stage regeneration (FR-9.5), and diagnosis (FR-9.4). Disk is cheap; a lost 8-minute run is not. |
| AD-4 | **Declarative stage registry** | Each stage declares inputs, outputs, VRAM cost and licence tier. Routing and gating read that declaration instead of hardcoding behaviour. |
| AD-5 | **Product pixels are authoritative** | Wherever possible the original product pixels are composited back over generated regions with luminance-only blending, rather than trusting a diffusion model to reproduce them. Structural defence for NFR-Q2/Q3. |
| AD-6 | **Remote is a backend, not a fork** | One workflow definition, two executors. Prevents the local and cloud paths from diverging into two products. |
| AD-7 | **Jewellery is composited, not generated** | The jewellery line places the real product onto a body-part plate by geometry — landmarks, warp, occlusion, shadow — with no diffusion in the product path at all. AD-5 taken to its limit. |
| AD-8 | **Two product lines, one spine** | Apparel and jewellery share ingest, matting, background, relight, refine and export, and diverge only in the middle stage. They are never combined in one image, and that is enforced by the graph, not by operator discipline. |
| AD-9 | **Hardware is a profile, not a premise** | The pipeline targets a declared set of hardware profiles (`dev` / `ref` / `max` / `cloud`), not one machine. Stages declare requirements; profiles declare capabilities; the router matches them. A GPU upgrade is a config change. |

> 📚 **Teaching point — why AD-7 is a different kind of decision**
>
> For apparel, generation is unavoidable: a garment must deform to a body, and that
> deformation is what a try-on model learns. You accept generative risk and gate it.
>
> For jewellery, generation is *avoidable* — and therefore indefensible. A bangle is a
> rigid object. Placing a rigid object on a wrist is a geometry problem: find the wrist
> axis, scale to true size, warp around the cylinder, clip what passes behind, add a
> contact shadow. Every one of those steps is deterministic and inspectable.
>
> The commercial argument is what makes it non-negotiable. A customer buying a ₹80,000
> necklace is buying *that exact piece* — that clasp, those stones. A generative model
> that produces a beautiful, plausible, subtly-different necklace hasn't produced a
> lower-quality image; it has produced a misrepresentation. There is no gate threshold
> that makes "we regenerated your product" acceptable.
>
> The engineering dividend is large and slightly surprising: with diffusion removed from
> the product path, the entire jewellery line fits on a 4 GB GPU. See §2.3a.

> 📚 **Teaching point — the trade in AD-1**
>
> The honest counter-argument: ComfyUI is a large dependency you don't control, with a
> fast-moving custom-node ecosystem and no API stability guarantee. Writing `diffusers`
> code directly gives you full control and a much smaller dependency surface.
>
> It's chosen anyway because of AD-6. The moment the local and remote paths are separate
> code, they drift — different model versions, different sampler defaults, different
> results — and you spend your time reconciling them instead of building. A portable
> workflow definition is worth more than a clean dependency tree here.
>
> The mitigation is AD-4: stages are adapters over workflow files. If ComfyUI becomes a
> liability, individual stages can be reimplemented against `diffusers` behind the same
> interface, without touching the orchestrator.

> 📚 **Teaching point — the trade in AD-5**
>
> AD-5 is a constraint on ambition. Compositing original pixels back guarantees colour
> fidelity, but it limits how much the relighting can genuinely change the product's
> shading — you can adjust luminance, not re-render a specular highlight in a new
> position. A fully generative pipeline would look more integrated and would sometimes
> be wrong about the product.
>
> For a fashion catalogue, "sometimes wrong about the product" is disqualifying. So the
> pipeline deliberately buys correctness with a ceiling on realism. If that ceiling
> becomes the limiting factor on output quality, this is the decision to revisit.

## 2.2 Component map

```
┌─────────────────────────────────────────────────────────────────┐
│ PRESENTATION                                                    │
│   Gradio UI (localhost)          CLI (batch, scripting)         │
└───────────────────────────┬─────────────────────────────────────┘
                            │  same API
┌───────────────────────────▼─────────────────────────────────────┐
│ ORCHESTRATION                                                   │
│   Job Manager ── Pipeline Runner ── Stage Registry              │
│        │              │                                         │
│        │              ├── Quality Gates                         │
│        │              └── Artifact Store                        │
│        └── Job Manifest (JSON, per job)                         │
└───────────────────────────┬─────────────────────────────────────┘
                            │
┌───────────────────────────▼─────────────────────────────────────┐
│ STAGES  (each = adapter + workflow template + declaration)      │
│                                                                 │
│  ingest → segment → matte ─┬─► [APPAREL]  model → tryon →       │
│                            │               identity             │
│                            └─► [JEWEL]   plate → landmark →     │
│                                           fit → occlude         │
│                                          │                      │
│              scene → relight → composite → refine → export      │
└───────────────────────────┬─────────────────────────────────────┘
                            │
┌───────────────────────────▼─────────────────────────────────────┐
│ EXECUTION                                                       │
│   Backend Router  ──►  LocalBackend  (ComfyUI on 127.0.0.1)     │
│         │              RemoteBackend (rented GPU / hosted API)  │
│         └── policy: local_only | prefer_local | remote_only     │
└───────────────────────────┬─────────────────────────────────────┘
                            │
┌───────────────────────────▼─────────────────────────────────────┐
│ RESOURCES                                                       │
│   Model Registry   Weights Store   Preset Library               │
│   Identity DB (apparel)            Plate Library (jewellery)    │
└─────────────────────────────────────────────────────────────────┘
```

> 📚 **Teaching point — why layers, and why these layers**
>
> Each boundary exists because something on one side changes at a different rate than the
> other side.
>
> - **Presentation / Orchestration**: you will redesign the UI several times. The pipeline
>   shouldn't notice. This boundary is also what makes the CLI and the UI the same
>   product rather than two.
> - **Orchestration / Stages**: the orchestrator's job — ordering, retries, artifacts,
>   gates — is *stable*. Which model does segmentation is *volatile*; expect to swap it
>   twice a year as research moves.
> - **Stages / Execution**: this is the boundary that makes 4 GB survivable. A stage says
>   what it needs; the router decides where it runs. Neither knows about the other.
> - **Execution / Resources**: model weights are large, licensed, and versioned. Keeping
>   them behind a registry means one place enforces pinning, checksums and licence tiers.
>
> The test of a good boundary: *can I change one side without reading the other?*

## 2.3 Core components

### Job Manager
Owns job lifecycle: create, queue, run, pause, resume, cancel, archive. Persists state
so an interrupted session resumes. One job = one source image and its configuration.

### Pipeline Runner
Resolves the stage graph for the job's category, executes stages in dependency order,
writes each artifact, runs applicable quality gates, and updates the manifest. Handles
OOM by catching the failure, reducing working resolution one step, and retrying once
(NFR-R2) before surfacing it.

> 📚 **Teaching point — treat OOM as control flow, not as a crash**
>
> On most hardware, CUDA out-of-memory means a bug. On profile `dev`'s 3.4 GB it is a
> *routine, expected outcome* that depends on the input image's dimensions, which model
> variant loaded, and whether the previous stage released its memory cleanly.
>
> So the runner catches `torch.cuda.OutOfMemoryError` explicitly, empties the cache,
> steps the working resolution down one tier (1024 → 768 → 512), and retries once. Only
> then does it surface a failure — naming the stage and the resolutions attempted, so the
> operator gets a decision rather than a stack trace.
>
> A subtlety worth knowing: PyTorch's caching allocator does not return freed memory to
> the driver by default, so VRAM can look full when it is logically free. Fragmentation
> can also cause OOM at a total *below* capacity, because no single contiguous block is
> large enough. `torch.cuda.empty_cache()` between stages is not optional here.

### Stage Registry
Each stage is declared, not coded into the runner:

```yaml
- id: tryon
  inputs:  [model_image, garment_image, pose_map, parse_map]
  outputs: [tryon_image]
  vram_gb: 8.0             # ← matched against the active profile, not a fixed budget
  licence_tier: research   # ← blocks commercial export if enforced
  workflow: workflows/tryon_catvton.json
  gates: [colour_fidelity, structure_retention, anatomy]
  policy: prefer_local     # ← → cloud on `dev` (3.4 GB), → local on `ref` (15 GB)
```

Nothing in this declaration names a machine. `vram_gb: 8.0` is a fact about the stage;
whether that resolves to local or remote execution is a fact about the active profile
(AD-9). The same file is correct before and after a GPU upgrade.

> 📚 **Teaching point — declarative vs imperative**
>
> The imperative version of this is `if stage == "tryon": run_tryon(...)` inside the
> runner. It works, and it rots — every new stage edits the runner, every model swap
> risks breaking an unrelated stage, and nothing outside the runner can *answer questions*
> about the pipeline.
>
> Declared metadata is queryable. The router reads `vram_gb` to decide placement. The
> export step reads `licence_tier` to decide whether commercial output is permitted. The
> UI reads `inputs`/`outputs` to draw the artifact tree. The runner reads the graph to
> derive execution order. One declaration, four consumers, none of which needed to be
> anticipated when the stage was written.

### Backend Router
Compares a stage's declared VRAM against the **active hardware profile**
([NFR-H1](03-non-functional-requirements.md)) and applies the stage's policy. Policy is
fixed; placement is not — the same policy resolves differently per profile.

| Stage | Line | Policy | Resolves on `dev` (3.4 GB) | Resolves on `ref` (15 GB) |
|---|---|---|---|---|
| segment, matte | both | `local_only` | local | local |
| refine, export | both | `local_only` | local | local |
| landmark, fit, occlude | jewellery | `local_only` | local | local |
| scene, relight, composite | both | `prefer_local` | local, SD1.5 @ 768 px | local, SDXL or Flux fp8 |
| plate **creation** | jewellery | `prefer_local` | → cloud (one-time only) | local |
| model, identity | apparel | `prefer_local` | → cloud | local |
| tryon | apparel | `prefer_local` | → cloud | local |

`local_only` stages are pinned regardless of profile — that is a privacy decision, not a
capability one, and it is why the raw product photo never leaves the machine even when
the GPU could not have handled the rest.

> 📚 **Teaching point — policy is intent, placement is a consequence**
>
> Notice that upgrading the GPU changed **no policy in this table**. Every apparel stage
> was already `prefer_local`; on 4 GB that escalated to cloud, and on 16 GB it resolves
> locally. Nothing was rewritten.
>
> That is the whole point of separating the two. A policy encodes what you *want* —
> "run this here unless the hardware can't" — and the router works out what that means
> today. Had the routing table instead said `remote_only` for try-on because it happened
> not to fit in 4 GB, the hardware upgrade would have required editing pipeline
> configuration to recover capability that was already available.
>
> The operating economics follow from placement, and they are worth reading off directly:
>
> | | Profile `dev` | Profile `ref` |
> |---|---|---|
> | Jewellery line | Fully local, zero marginal cost | Fully local, zero marginal cost, ~3× faster |
> | Apparel line | Cloud per image — cost and data egress | Fully local, zero marginal cost |
>
> One GPU purchase converts the apparel line from a per-image operating cost into a
> fixed capital cost, and eliminates sending the garment catalogue to a third party. That
> is the actual return on the upgrade, and it is only visible because VRAM requirements
> are declared data (AD-4) rather than buried in code.

> 📚 **Teaching point — why three policies rather than "auto"**
>
> A single automatic rule ("run locally if it fits") sounds simpler but hides decisions
> the operator must own.
>
> - `local_only` is a **privacy** statement: this data never leaves the machine, even if
>   remote would be faster. Correct for segmentation, which handles the raw product photo.
> - `remote_only` is a **deliberate offload** statement: always run this elsewhere,
>   regardless of local capability — for batch jobs that should not occupy the
>   workstation, or a model tier above the local profile (FR-10.3d).
> - `prefer_local` is a **cost/quality** statement: run locally when the active profile
>   can serve it, escalate when it cannot.
>
> Note what `remote_only` is *not*: a statement that a stage is too big for today's GPU.
> That belongs in `vram_gb`, where the router can re-evaluate it when hardware changes.
> Encoding a temporary hardware limit as a permanent policy is the mistake that makes an
> upgrade fail to deliver its benefit.
>
> The failure mode this design prevents is the worst one: silently sending a customer's
> product catalogue to a third party because an automatic rule decided local was slow.
> Hence FR-10.5 — data egress requires explicit, first-time opt-in.

### Artifact Store
Content-addressed by job. Every stage output is a file plus a small metadata record
(producing stage, model hash, seed, duration, backend). Enables resume and regenerate,
and makes the manifest a complete audit trail.

> 📚 **Teaching point — content addressing**
>
> Instead of naming an artifact `background.png`, name it by a hash of everything that
> determined it: `sha256(stage_id + input_hashes + parameters + model_revision)`.
>
> Three properties fall out for free:
>
> 1. **Automatic caching.** Change nothing, and the hash matches an existing file — skip
>    the stage. On a pipeline where one stage costs 90 seconds, this is the difference
>    between iterating and waiting.
> 2. **Correct invalidation.** Change the background prompt and the scene hash changes,
>    which changes the composite hash, which changes the export hash — but segmentation's
>    hash is untouched, so the expensive matting work is preserved.
> 3. **Provenance.** Any output file can be traced back to the exact inputs and model
>    revision that produced it, which is what makes FR-11.2 (reproducibility) achievable
>    rather than aspirational.
>
> This is the same idea as a build cache (Bazel, Nix), applied to image generation.

### Quality Gates
Pure functions over artifacts returning `pass | warn | block` with a reason string.
Independently testable, and runnable retroactively over past jobs when a threshold
changes.

> 📚 **Teaching point — the measurements behind the gates**
>
> - **ΔE2000 (CIEDE2000)** — perceptual colour difference. Ordinary RGB distance is a bad
>   proxy for what the eye notices; CIEDE2000 is calibrated against human perception.
>   Rules of thumb: ΔE < 1 imperceptible; 1–2 visible only on close comparison; 2–3.5
>   visible at a glance; > 5 reads as a different colour. NFR-Q2's limit of 3.0 sits right
>   at the edge of "a customer would notice side by side".
> - **SSIM (structural similarity)** — compares luminance, contrast and local structure
>   rather than raw pixel differences. Appropriate for asking "is this the same weave and
>   print" while tolerating legitimate lighting changes.
> - **Cosine similarity** on face embeddings — described in §1.7.
>
> Two design rules make gates trustworthy. First, gates are **pure functions over
> artifacts**: no model state, no side effects, so they're unit-testable with fixture
> images and re-runnable over historical jobs after a threshold change. Second, a blocked
> image is **retained with its reason**, never silently discarded (FR-8.6) — a gate that
> deletes evidence can't be debugged or calibrated.

### Model Registry
Single source of truth for weights: repository, revision hash, checksum, file size,
VRAM requirement, licence tier, and the adapter that loads it. Nothing downloads or
loads outside the registry (NFR-M2, NFR-S5).

> 📚 **Teaching point — pin revisions, and prefer `safetensors`**
>
> Two failure modes this prevents.
>
> **Silent drift.** Model repositories are mutable. A checkpoint referenced by name can
> be replaced upstream, and your pipeline starts producing different images with no code
> change and no error. Pinning to a revision hash makes the weights part of your
> versioned configuration.
>
> **Arbitrary code execution.** The legacy `.ckpt` format is a Python pickle. Loading one
> *executes code* from the file. Downloading a checkpoint from an untrusted source and
> loading it is equivalent to running an unknown executable. The `safetensors` format is
> pure tensor data with no execution path — which is why NFR-S5 requires it.

### Identity Store *(apparel line)*
Per-persona: reference image, face embedding, generation seed, attribute set, rights
affirmation, creation date. Local SQLite plus files. Biometric data — governed by
NFR-S4.

### Plate Library *(jewellery line)*
The jewellery equivalent of the Identity Store, and the component that makes AD-7
practical. Each plate is a body-part image — hand/wrist, neck/décolletage, ear, finger —
stored with everything downstream stages need precomputed:

```yaml
- id: wrist_frontal_medium_01
  body_part: wrist
  image: plates/wrist_frontal_medium_01.png
  alpha:  plates/wrist_frontal_medium_01_alpha.png   # for occlusion clipping
  landmarks:                                          # computed once, cached
    wrist_axis: [[412, 780], [598, 742]]
    wrist_width_px: 186
  scale_reference_mm: 58.0    # true wrist width — anchors FR-6J.3.2
  light: { direction: [-0.4, 0.7, 0.6], temp_k: 4800 }
  skin_tone: medium
  approved: true              # only approved plates reach production output
  approved_by: operator
```

> 📚 **Teaching point — why a *library* rather than generation per image**
>
> Three reasons, in increasing order of importance.
>
> **Cost.** Twenty plates generated once, versus one generation per catalogue image.
> Over a thousand-SKU catalogue that is a 50× difference in GPU spend.
>
> **Consistency.** Reusing the same plate means every bangle in the collection sits on
> the same wrist under the same light. That is NFR-Q8 achieved structurally rather than
> chased image by image.
>
> **Risk.** Hands are the single thing diffusion models are worst at, and you have asked
> for bangles and rings — the two products that *require* a hand in frame. Generating a
> fresh hand per image means rolling the dice on six fingers every time. Generating
> twenty and keeping the good ones inverts that: you inspect once, then never again.
> The `approved` flag is the whole mechanism — an unvetted plate cannot reach output.
>
> This is the same insight as AD-3 and content addressing, applied to a different axis:
> **do expensive, risky work once and cache the verified result.**

## 2.4 Data flow — Stage A

```
source.jpg
   ├─[ingest]──────► normalised.png + manifest entry
   ├─[segment]─────► mask.png              (binary subject mask)
   ├─[matte]───────► alpha.png             (8-bit soft matte, spill-suppressed)
   ├─[scene]───────► background.png        (from aesthetic preset + aspect ratio)
   ├─[relight]─────► subject_relit.png     (matched to background light estimate)
   ├─[composite]───► composite.png         (+ contact shadow, edge refinement)
   │                    │
   │              [gate: colour_fidelity]  ── ΔE2000 vs source product region
   ├─[refine]──────► refined.png           (tiled upscale ≥ 2048 px)
   └─[export]──────► out/{preset}/final.{jpg,png,webp} + manifest.json
```

> 📚 **Teaching point — why this order**
>
> The ordering is not arbitrary; each step exists because of the one before it.
>
> - **segment before matte** — matting is expensive and only needs to solve the thin
>   boundary band. Cheap segmentation tells it where that band is.
> - **scene before relight** — you cannot match the subject's lighting to a background
>   that doesn't exist yet. The background is generated first specifically so its light
>   direction and colour temperature can be estimated and matched.
> - **relight before composite** — relighting operates on the isolated subject. Doing it
>   after compositing would mean the model re-renders the background too, which is both
>   wasteful and a colour-drift risk.
> - **composite before refine** — upscaling is the last image-altering step. Upscaling
>   earlier means every subsequent stage pays 4× the pixel cost, which on this GPU is
>   the difference between viable and not.
> - **gates before export** — obviously, but worth stating: a gate that runs after the
>   file is written to the output folder has failed at its job.

## 2.5 Data flow — Stage B-A (apparel)

```
alpha.png (garment cutout) ──┐
persona (from Identity Store)│
   ├─[model]────────────────►│ model.png       (generated human, identity applied)
   ├─[parse]────────────────►│ parse.png, pose.json
   ├─[tryon]───────────────► │ tryon.png       (garment warped onto model)
   │                          │
   │        [gate: structure_retention] ── garment print/texture vs source
   │        [gate: anatomy]             ── hands, limbs, digits
   ├─[identity]────────────► identity_locked.png
   │        [gate: identity]            ── cosine vs persona embedding
   ├─[composite]──────────► placed into Stage A background (FR-6.7)
   ├─[refine]─────────────► refined.png
   └─[export]─────────────► out/...
```

> 📚 **Teaching point — two things to notice here**
>
> **The stages share segmentation work.** Stage B's garment input is Stage A's alpha
> matte, not a fresh cutout. One expensive matting operation serves both branches — a
> direct benefit of the artifact store, and the reason the graph forks *after* `matte`
> rather than duplicating it.
>
> **Identity runs after try-on, not before.** The try-on model regenerates a large image
> region and will subtly alter the face in the process. Locking identity first and then
> running try-on would let try-on undo the lock. Applying identity as a final restoration
> pass, then verifying it, is the ordering that actually holds NFR-Q4.

## 2.5b Data flow — Stage B-J (jewellery)

No diffusion appears anywhere in the product path. Every step below is deterministic.

```
alpha.png (product cutout, from shared matte)
plate     (selected from Plate Library — already has alpha, landmarks, scale ref)
product dimensions (bangle inner Ø / chain length / ring size — operator-entered)
   │
   ├─[landmark]──► anchor.json      cached on the plate; wrist axis, neck curve,
   │                                earlobe point, or finger axis
   ├─[fit]───────► fitted.png       scale to TRUE physical size, then cylindrical /
   │                    │           perspective warp onto the anatomy's curve
   │              [gate: scale]     ±5% vs declared dimensions — NFR-Q10
   │
   ├─[occlude]───► placed.png       clip by plate alpha so the rear arc of a bangle and
   │                    │           the back span of a chain fall BEHIND the anatomy;
   │                    │           add contact shadow + ambient occlusion
   │              [gate: occlusion] no product pixels in occluded regions — NFR-Q11
   │
   │              [gate: product_integrity]  composite matches source cutout
   │              [gate: framing]            no garment, no identifying face — NFR-Q12
   │
   └──► rejoins the shared spine: scene → relight → composite → refine → export
```

> 📚 **Teaching point — the three things that make this look real**
>
> Composite a bangle naively onto a photo of a wrist and it reads as a sticker. Three
> specific corrections fix it, and they matter in this order:
>
> **1. Occlusion.** A bangle is a closed loop around a cylinder — roughly half of it is
> behind the arm. Draw the whole loop on top and the illusion dies instantly. This is why
> the plate's alpha is stored, and why FR-6J.4.2 asks for front/back separation of the
> product. The eye is unforgiving about depth ordering, far more than about lighting.
>
> **2. Scale.** Rendered too large, the piece looks toy-like and misrepresents what
> ships. This is the only failure mode on this list the customer cannot detect until the
> parcel arrives, which is why NFR-Q10 is a hard gate rather than a warning, and why
> FR-6J.3.3 blocks export when dimensions are missing.
>
> **3. Contact shadow and ambient occlusion.** The same grounding cue as FR-4.3, at a
> much smaller scale — a soft dark line where metal meets skin, and a subtle darkening
> in the gap beneath a chain. Cheap to compute, and its absence is what makes an
> otherwise correct composite feel weightless.
>
> Note what is *not* on this list: generating anything. Realism here comes from geometry
> and light, not from a model's imagination.

> 📚 **Teaching point — the hardest remaining problem is reflection**
>
> Gold and faceted stones are almost entirely specular — what you see is the *environment*
> reflected off them. A piece photographed on white acrylic under a softbox has that
> studio baked into its highlights: rectangular catchlights, a bright even ground.
>
> Composite it onto a warm hand in a lamplit courtyard and the reflections describe a
> room that isn't there. Fabric tolerates relighting because it is mostly diffuse; metal
> does not, because its appearance *is* the reflection.
>
> There is no clean automated fix within AD-7's constraint that the product must not be
> regenerated. The pipeline's answer is honesty rather than cleverness: relight in the
> luminance domain only (FR-6J.5.2), preserve the highlights, and **flag** the image when
> source highlights contradict the scene's light direction (FR-6J.5.3) so a human
> decides. Longer term the real fix is upstream — shoot products under a lighting setup
> that matches your background presets, so the reflections agree by construction.

## 2.6 Technology stack

| Layer | Choice | Note |
|---|---|---|
| Language | Python 3.11 | Best compatibility across the CV/diffusion ecosystem on Windows |
| Inference engine | ComfyUI (headless, API mode) | AD-1 |
| Diffusion library | `diffusers` | For stages better expressed as direct code than as a graph |
| UI | Gradio | Local-first, minimal code, good image widgets |
| CLI | Typer | |
| Config | Pydantic + YAML | Validated config, typed manifests |
| Image I/O | Pillow, OpenCV, `pillow-heif` | HEIC support per FR-1.1 |
| Colour science | `colour-science` | ΔE2000 for NFR-Q2 |
| Storage | Filesystem + SQLite | No server dependency |
| Env management | `uv` or Conda | CUDA/PyTorch pinning per NFR-M3 |
| Testing | pytest + golden-image fixtures | Regression on a fixed test set |

Specific model choices are in [doc 05](05-model-selection.md).

> 📚 **Teaching point — why Python 3.11 and pinned CUDA specifically**
>
> Not 3.12 or 3.13: parts of the CV ecosystem ship compiled extensions and lag new Python
> releases, and on Windows a missing wheel means compiling from source with MSVC — the
> most common way this kind of project loses a day.
>
> The PyTorch/CUDA pairing must be pinned and documented (NFR-M3). PyTorch bundles its own
> CUDA runtime, so the versions that matter are the *PyTorch build* and your *driver*, not
> a system CUDA toolkit. A mismatch surfaces as `torch.cuda.is_available() == False` with
> no explanation — hence NFR-R5's requirement to detect and report this at startup rather
> than at first inference.

> 📚 **Teaching point — golden-image testing**
>
> Generative pipelines can't be tested with exact-match assertions; sampler
> non-determinism and driver differences make bit-identical output unrealistic. The
> workable approach:
>
> - **Fixed test set** — a small, representative set of source images kept in the repo.
> - **Golden outputs** — accepted results committed alongside them.
> - **Perceptual comparison** — assert new output is *within tolerance* of golden, using
>   the same metrics as the gates (ΔE2000, SSIM), not pixel equality.
> - **Gate-level unit tests** — gates are pure functions, so they get ordinary strict
>   tests with hand-constructed fixtures. Test the measurement precisely; test the
>   generation loosely.

## 2.7 Remote backend — RunPod serverless

**Decided: RunPod serverless**, running the same ComfyUI container image as the local
backend.

The deciding factor is AD-6. RunPod executes *your* image with *your* models and *your*
workflow JSON, so local and remote are the same implementation on different hardware —
not two implementations that drift. Billing is per-second, and you retain control over
which model licences run, which matters given the constraints in
[doc 08](08-licensing-and-compliance.md).

Rejected alternatives, recorded so the decision can be revisited rather than re-argued:

- **Google Cloud (Vertex AI / Compute Engine).** Equivalent workflow parity and stronger
  enterprise controls, but heavier setup, GPU quota requests, and higher cost for bursty
  single-operator use. Reconsider if the workload becomes continuous rather than bursty.
- **Hosted model APIs (Replicate, fal.ai).** Lowest setup effort, but a different
  implementation from the local path — violates AD-6 directly. Acceptable only as a
  stopgap.
- **A second LAN machine with a larger GPU.** Best privacy, but the desktop upgrade to
  profile `ref` addresses the same need permanently and better.

### What the remote backend is *for*, after the upgrade

At profile `dev` the remote backend is a necessity — the apparel line cannot run at all
without it. At profile `ref` it becomes optional, and its role changes to three things:

1. **Burst capacity.** Processing a 200-SKU collection overnight without occupying the
   workstation.
2. **Model tiers above local.** Flux at full precision, or an IDM-VTON-class try-on that
   is tight in 16 GB.
3. **One-time jobs.** Plate library generation, and LoRA training in Phase 3.

> 📚 **Teaching point — cold starts dominate the economics**
>
> Serverless GPU pricing is per-second, which makes the *cold start* — spinning up a
> container and loading 10–20 GB of weights — often larger than the inference itself. A
> 60-second try-on can sit behind a 90-second cold start.
>
> Three levers: bake weights into the container image rather than downloading at start;
> keep a worker warm during an active batch and let it expire after; and batch a whole
> collection into one session rather than paying the start cost per image. This is why
> FR-10.7 asks for cost reporting — without it you cannot tell whether your pipeline
> costs ₹2 or ₹40 per image, and that difference decides whether the project is viable.
>
> Note how the upgrade interacts with this. Once `ref` handles single images locally,
> the remote backend is used almost exclusively for *batches* — which is precisely the
> access pattern where cold-start cost amortises to nothing. The upgrade doesn't just
> remove cloud cost; it removes the worst-shaped cloud cost.

## 2.8 Deliberately deferred

- Distributed or multi-GPU execution.
- A plugin API for third-party stages.
- Any server or multi-user deployment.
- Custom CUDA kernels or model quantisation research — use what upstream ships.

---

# Part III — Glossary

| Term | Meaning |
|---|---|
| **Alpha matte** | Per-pixel transparency, 0–255, allowing partial foreground. Distinct from a binary mask |
| **Artifact** | A file output by one pipeline stage and consumed by later ones |
| **Attention slicing** | Computing attention in chunks to reduce peak memory |
| **Checkpoint** | A file of trained model weights. Prefer `.safetensors` over `.ckpt` |
| **ControlNet** | Auxiliary network conditioning generation on structure (depth, pose, edges) |
| **Content addressing** | Naming a file by a hash of what produced it, enabling caching and invalidation |
| **Cosine similarity** | Angle-based similarity between vectors, −1 to 1. Used to compare face embeddings |
| **DAG** | Directed acyclic graph — the shape of the pipeline, allowing branching |
| **Denoising strength** | In img2img, how much of the original to discard. 0 = unchanged, 1 = ignored |
| **ΔE2000 (CIEDE2000)** | Perceptual colour-difference metric calibrated to human vision |
| **Embedding** | A fixed-length vector representing an image or face in a learned space |
| **fp16 / fp32** | 16- vs 32-bit float precision. fp16 halves memory; speeds up only on tensor-core GPUs |
| **Human parsing** | Per-pixel semantic labelling of a person (hair, torso, arms, clothing) |
| **Inpainting** | Regenerating only the masked region of an image |
| **IP-Adapter** | Conditions generation on a reference *image* instead of text |
| **Latent space** | The 8×-compressed representation diffusion actually operates in |
| **LoRA** | Small trainable weight deltas that adapt a base model to a style or subject |
| **OOM** | Out of memory. On this hardware, an expected condition, not a crash |
| **Pose keypoints** | Skeleton joint coordinates describing body orientation |
| **`safetensors`** | Tensor-only weight format with no code-execution path |
| **Sequential CPU offload** | Streaming model layers from RAM to GPU one at a time. Large memory saving, 3–10× slower |
| **Spill suppression** | Removing colour bounced onto subject edges from the original background |
| **SSIM** | Structural similarity — compares structure and contrast rather than raw pixels |
| **Step** | One denoising iteration. 20–50 typical; the main speed/quality dial |
| **Tensor cores** | Dedicated matrix-multiply hardware. **Absent on the GTX 1650** |
| **Tiled VAE** | Decoding the final image in overlapping tiles to cap memory |
| **Trimap** | Three-region map (definite fg / definite bg / unknown) guiding matting |
| **UNet** | The denoising network — the largest and most-executed component |
| **VAE** | Encodes pixels to latents and decodes back. Source of the final memory spike |
| **VRAM** | GPU memory. The binding constraint of this entire project |
