# 09 — Roadmap

## 9.1 Strategy

The project is built in three steps, defined by *what hardware is available when* — not
by which features are most interesting. The upgrade to profile `ref` is roughly three to
four months out, so **nothing may block on it.**

| Step | Compute | Delivers | Timing |
|---|---|---|---|
| **Step 1** | Local (`dev`) **+ paid cloud (`cloud`)** | **Business 1 complete** — flower sets and Diwali decor (M2a), then bangle stacks (M2b). Includes the remote backend (M3) and wrist plates (M4) | Start now |
| **Step 3** | Upgraded desktop (profile `ref`) | Nothing new. Everything already built now runs locally, faster and free | ~3–4 months out |

> **Correction, 2026-08-22 — Step 2 has been merged into Step 1.** This
> document previously said Business 1 ran "entirely on the current GTX 1650",
> with cloud as burst capacity to reach for once M2a shipped. Measured on the
> card, it does not: BiRefNet fp32 at 1024 px exhausts the 4 GB, and fp16 fits
> but returns an all-NaN alpha, because the Swin backbone overflows in half
> precision and Turing (`sm_75`) has no usable bf16 path. Matting is the first
> stage of the shared spine and nothing can skip it, so **cloud is the only
> path to first output, not burst capacity.** The numbers are in
> `docs/11-implementation.md` §11.1. The step numbering is left alone — Step 3
> keeps its name so every other reference to it stays valid.

> **Priority as of 2026-08-21:** Business 1 (bangles, flower jewellery, Diwali decor) is
> prioritised. Business 2 (apparel — gowns and lehengas) is **deprioritised and paused**.
> Milestones M5 and ME relate to apparel and are on hold; nothing in Business 1 depends
> on them. Doc 08 (licensing) drops from blocking to background, since Business 1 needs
> no try-on or face-identity model.

**Step 3 delivers no new features by design.** If the upgrade required building anything,
the profile abstraction (AD-9, NFR-H1a, FR-10.3b) would have failed. Step 3 is a
validation milestone, not a development one.

> The sequencing consequence: build against `dev` and `cloud` as though the upgrade will
> never come. Treat it as pure margin — faster, cheaper, more private — rather than as a
> capability you are waiting on.

## 9.2 Cloud provider — the honest position

`cloud` is set to **RunPod serverless** (see [Architecture §2.7](04-architecture.md)),
and that stands. But since Google and Microsoft were both raised, here is the comparison
plainly:

| Provider | Fit | Verdict |
|---|---|---|
| **RunPod serverless** | Runs your own ComfyUI container — identical workflow JSON, identical models, identical results to local. Per-second billing. No quota bureaucracy. | **Chosen.** The only option that satisfies AD-6 cheaply |
| **Google Cloud** (Compute Engine / Vertex AI) | Same workflow parity is achievable, but GPU quota requests, higher hourly cost, and far more setup for bursty single-operator use | Reconsider only if the workload becomes continuous, or if you already hold GCP credits |
| **Microsoft Azure** (NC/ND-series, Azure ML) | Same profile as Google Cloud — capable, heavier, pricier for this pattern | Same verdict |
| **Google Colab Pro+** | Paid, cheap and accessible, but session-based with timeouts and no stable endpoint | Not viable for a pipeline backend. Useful for **exploratory work and Phase 3 LoRA training experiments**. Not for deliverables — see M4 |

The reason the hyperscalers lose here is not capability, it is shape. They are built for
continuous workloads with reserved capacity. Yours is bursty and occasional — a few
hundred images, then nothing for days. Per-second serverless matches that; a reserved
GPU VM bills while you sleep.

### Free-tier compute — Kaggle and Colab

Both offer real GPU capacity at no cost, and both have the same two disqualifiers as a
production backend.

| | Kaggle | Colab (free) |
|---|---|---|
| GPU | P100 16 GB, or 2x T4 16 GB | T4 16 GB, variable availability |
| Quota | ~30 GPU-hours/week | Variable, unguaranteed |
| Session | 12 h, then wiped | Shorter, disconnects on idle |
| Stable endpoint | No | No |
| Commercial use | **Prohibited by terms** | Restricted on the free tier |

**Why neither can be the `cloud` backend:**

1. **Notebooks are not servers.** The Backend Router (FR-10) needs an addressable
   endpoint. An interactive browser session is not one.
2. **Sessions are wiped.** Model weights are 40-80 GB (NFR-H3); re-downloading them each
   session consumes the session.
3. **Commercial use is prohibited.** Output from this project goes onto a live
   storefront selling real products (A-4). That is commercial use, by the same reasoning
   that makes research-only model licences a blocker. Free tiers are not a route around
   either constraint.

**What they are genuinely good for — the learning motivation (S1.1a):**

- **Test-driving profile `ref` before buying it.** P100 and T4 are both 16 GB, the same
  VRAM tier as the planned RTX 5070 Ti. Before committing to the purchase, verify on
  free compute whether CatVTON-class try-on fits comfortably in 16 GB, whether it
  handles a lehenga's two-piece structure at all, and how slow SDXL runs at 1024 px.
- **Answering the largest open question in the apparel line** — whether Indian garments
  work out of the box — at zero cost and zero commercial exposure.
- **Experimenting with model behaviour** stage by stage, which is exactly what the
  learning motivation asks for.

**Rule:** free tiers are for evaluation and learning. Anything whose output reaches the
storefront runs on paid compute. The plate library (M4) is a commercial deliverable and
therefore runs on RunPod, not Kaggle - it is roughly 20 images, once, for a few dollars.

**None of this is locked in.** `cloud` is a backend behind an interface (AD-6). Switching
providers is a credentials-and-endpoint change, not a rewrite. Do not over-invest in the
decision.

---

## 9.3 Step 1 — Local (profile `dev`)

**Step 1 ends with a shippable product for the jewellery business.**

Everything here runs on the current GTX 1650 **except matting**, which needs a
≥16 GB device and therefore runs on `cloud` (§11.1). Treat `dev` as an
authoring and preview profile: ingest, restore, background, relight,
composite, gates, export and colourways all run on it at full speed, and only
the one billable call leaves the machine. The former Step 2 milestones M3 and
M4 are part of this step and are listed under §9.4.

### ME — Profile `ref` evaluation *(free compute, deprioritised)*
**Paused along with the apparel line.** Its questions are all about garment try-on, which
is no longer next. Revive it when apparel is reprioritised, or earlier if a GPU purchase
decision needs answering sooner.

Not on the critical path, and not a prerequisite for anything. It runs alongside M0-M2
on Kaggle's free tier and answers two questions that would otherwise be answered by
spending money.

- Does CatVTON-class try-on fit comfortably in 16 GB, or is it tight?
- Does IDM-VTON-class fit at all, and at what resolution?
- **Does try-on handle an evening gown and a lehenga at all?** The two-piece structure
  and dupatta drape are the largest open unknown in the apparel line (A-2, FR-6.6a)
- How slow is SDXL at 1024 px on a 16 GB card, versus Flux fp8?
- Which candidate models are actually usable, feeding [doc 05](05-model-selection.md)

**Constraint:** evaluation only. No output from this milestone reaches the storefront -
Kaggle's terms prohibit commercial use (S9.2). Test against sample garments, not
catalogue stock destined for sale.

**Acceptance:** a written finding on whether 16 GB is sufficient for the apparel line,
and whether gowns and lehengas work out of the box. Both answers change what gets built
in M5 - and the first one validates or overturns the RTX 5070 Ti purchase before the
money is spent.

### M0 — Foundation
Repository, environment, and the skeleton everything else hangs from.

- Python 3.11 environment with pinned CUDA/PyTorch (NFR-M3)
- ComfyUI headless, driven over its API (AD-1)
- Stage Registry, Pipeline Runner, Artifact Store, Job Manifest (AD-3, AD-4)
- Model Registry with revision pinning and checksums (NFR-M2, NFR-S5)
- Hardware profile detection and selection (FR-10.3a, FR-10.3b)
- Startup diagnostic reporting GPU, driver, profile, and `sm` capability (NFR-R5, NFR-M3a)

**Acceptance:** a no-op stage graph executes end to end, writes artifacts, records a
manifest, and reports the active profile as `dev`.

### M1 — Shared spine
The stages both product lines use. Built once, used by everything after.

- Ingest with format, orientation, colour-space and size validation (FR-1)
- Segmentation and matting with soft alpha and spill suppression (FR-2)
- Manual mask correction in the UI (FR-2.5) — the escape hatch that makes the pipeline
  usable in production
- Background generation from aesthetic presets, SD1.5-class at 768 px (FR-3)
- Relighting, contact shadow, edge refinement, composite (FR-4)
- Tiled upscale and export with marketplace presets (FR-7)
- Gradio UI with per-stage progress, intermediate artifacts, and per-stage regeneration
  (FR-9)

**Acceptance:** a product photograph goes in, a composited image on a generated
background comes out, in under 3 minutes, with every intermediate artifact inspectable.
Colour-fidelity gate passes at ΔE2000 ≤ 3.0 (NFR-Q2).

### M2a — Flat-lay and decor *(ships first)*
Revised after reviewing the real samples ([doc 10](10-input-image-assessment.md)). Two of
the three Business 1 families need **no plate, no landmarks, no fitting and no
occlusion** — only the shared spine plus a background. They therefore ship a full
milestone earlier than originally planned, and depend on nothing beyond M1.

- **Flat-lay graph** for flower jewellery sets: the set stays laid out as photographed,
  only the background is replaced (C-3)
- **Decor graph** for Diwali door hangings: placed against a doorway or wall scene with
  correct scale, perspective and cast shadow (C-4). Architectural placement — a plane,
  not a deformable curved surface, so no landmark machinery is needed
- Material class per product driving relighting treatment (C-1)
- Input quality gate warning on WhatsApp-compressed sources (C-6)
- Gates: colour fidelity, product integrity, framing

**Acceptance:** a flower set and a Diwali door hanging each render on a generated
background, ΔE2000 ≤ 3.0 (NFR-Q2), no visible composite edge at 100% zoom (NFR-Q1).
**10 of 28 catalogue samples shippable — first output onto the storefront.**

### M2b — Bangle stack fitting
The largest family (18 of 28) and the only one needing the full plate machinery.

- Wrist/forearm landmark detection (FR-6J.3.1)
- **Stack fitting** — placement along the forearm axis with stack ordering, spacing and
  taper, not single-piece anchoring (C-5). Harder than FR-6J.3.4 as originally scoped
- True-scale fitting from bangle inner diameter and count per stack (FR-6J.3.2)
- **Per-bangle** occlusion clipping — each ring passes behind the arm independently
  (FR-6J.4)
- Luminance-only relighting; diffuse silk thread makes this straightforward (C-2)
- Gates: scale, occlusion, product integrity, framing (FR-6J.6)
- Manual position/rotation/scale adjustment (FR-6J.3.5)

**Blocked on:** an approved wrist plate. Develop against **photographed** reference
plates (FR-6J.1.6) rather than waiting for M4 — one sample already shows bangles on a
mehendi-decorated hand, which is a usable starting reference. This also de-risks M4 by
proving the fitting pipeline before any generation is involved.

**Acceptance:** a bangle stack renders correctly on an approved wrist plate. Scale within
±5% (NFR-Q10), zero occlusion violations (NFR-Q11), zero garment or identifying face in
output (NFR-Q12). **Step 1 complete — Business 1 fully shippable.**

---

## 9.4 Step 1, continued — Cloud (profile `cloud`)

*Formerly "Step 2". Merged into Step 1 on 2026-08-22 — M3 is a prerequisite of
M2a, not a follow-on from it, because matting cannot run locally at all.*

### M3 — Remote backend
- RunPod serverless endpoint running the same ComfyUI container image (AD-6)
- Backend Router resolving `prefer_local` against the active profile (FR-10.3)
- Data-egress warning with explicit first-time opt-in (FR-10.5)
- Clear failure when unavailable or uncredentialed — never a silent local fallback that
  will OOM (FR-10.6)
- Cost and elapsed-time reporting per remote execution (FR-10.7)

**Acceptance:** the same workflow JSON produces comparable output locally and remotely.
A stage that exceeds the local profile routes to cloud automatically, with cost reported.

### M4 — Plate library
The first real cloud job, and a small one.

- Generate ~20 body-part plates: hand/wrist, neck/décolletage, ear, finger, across at
  least two skin tones (FR-6J.1.1, FR-6J.1.2)
- Human review and approval of every plate (FR-6J.1.4)
- Precompute and cache alpha, landmarks, scale reference, light estimate (FR-6J.1.3,
  FR-6J.1.5)

**Acceptance:** every plate approved by a human, with complete metadata. Total cloud
spend for this milestone should be a few dollars — it is ~20 images, once, ever.

### M5 — Apparel line *(deprioritised — paused)*

> **On hold as of 2026-08-21.** Business 2 is paused in favour of Business 1. Nothing in
> Steps 1 or 3 depends on this milestone. Retained in full so it can be resumed without
> re-derivation. The licensing question below remains its first blocker whenever it
> restarts.

- Model generation with reusable identity persona and identity library (FR-5)
- Human parsing and pose estimation (FR-6.4)
- Garment try-on for gowns and lehengas/langas (FR-6)
- Identity lock applied *after* try-on, then verified (FR-5.6)
- Gates: colour fidelity, structure retention, anatomy, identity (FR-8)

**Blocked on:** the licensing question in [doc 08](08-licensing-and-compliance.md). Both
try-on and face identity are the categories where the strongest open-source models are
research-only. **Resolve this before building M5, not after** — no amount of engineering
undoes a model you cannot ship.

**Acceptance:** a gown and a lehenga each render on a consistent model identity. Print
retention ≥ 0.80 (NFR-Q3), identity similarity above threshold (NFR-Q4), zero anatomy
failures (NFR-Q5). **Cloud work complete.**

---

## 9.5 Step 3 — Upgraded desktop (profile `ref`)

### M6 — Upgrade validation
No new features. The entire milestone is proving the abstraction held.

- Detect the RTX 5070 Ti and select profile `ref` automatically (FR-10.3b)
- Verify PyTorch built against CUDA 12.8+ with `sm_120` kernels (NFR-M3a) — the most
  likely thing to go wrong on day one
- Confirm every `prefer_local` stage now resolves to local with **zero configuration
  changes**
- Enable profile-conditional settings for `ref`: SDXL/Flux backgrounds, full working
  resolution, model residency instead of load/unload (NFR-H2)
- Re-baseline performance targets against `ref` (NFR §3.2)

**Acceptance:** both product lines run end to end with no cloud calls and no edits to
any stage definition. If any stage required a code change, NFR-H1a was violated and that
is the defect to fix.

---

## 9.6 Phase 3 — Throughput and consistency

Not part of the three steps. Sequenced after them, and only if the earlier work is stable.

- Batch queue: 50 images unattended overnight, per-item failure isolation (NFR-P3)
- Aesthetic LoRA trained on curated Indian reference imagery — only if presets and
  IP-Adapter leave visible inconsistency. Climb the training ladder from the bottom
- Expanded plate and persona libraries
- Per-brand preset packs, exportable and importable (FR-11.5)

---

## 9.7 Sequencing rules

Four rules that keep the steps from collapsing into each other:

1. **Never block Step 1 on Step 3.** The upgrade is months away and may slip. Anything
   built for `dev` must be genuinely useful on `dev` — with the one measured exception
   that matting is not among the things `dev` can do (§9.1).
2. **Never build a `dev` workaround into stage logic.** CPU offload, reduced resolution
   and model substitution are profile settings (NFR-H1a). This is what makes Step 3 a
   validation milestone rather than a rewrite.
3. **Resolve licensing before building the apparel line**, not after. It is the one
   constraint neither hardware nor cloud spend can solve.
4. **Build the shared spine once, under deterministic conditions.** The jewellery line
   exercises ingest, matting, background, relight and export without generative
   uncertainty, so spine bugs are distinguishable from model behaviour. This is the
   strongest practical argument for jewellery-first.
