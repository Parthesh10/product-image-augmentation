# 03 — Non-Functional Requirements

## 3.1 Hardware profiles

**The pipeline is not designed against one machine.** It targets a set of declared
hardware profiles, and the Backend Router matches each stage's declared VRAM
requirement against the *active* profile at runtime (AD-4, FR-10.1). Changing hardware
changes a config value, not the architecture.

| Profile | Hardware | Usable VRAM | Role |
|---|---|---|---|
| `dev` | GTX 1650 (Turing TU117), 4 GB — **current machine** | ~3.4 GB | Development and the jewellery line. Degraded mode for apparel. |
| `ref` | **RTX 5070 Ti desktop, 16 GB GDDR7** — reference spec | ~15 GB | **The profile the project is designed against.** Runs both lines end to end, locally. |
| `max` | RTX 5090, 32 GB GDDR7 | ~30 GB | Headroom: Flux at full precision, LoRA training, multiple models resident. Not planned. |
| `cloud` | **RunPod serverless**, 24–80 GB | varies | Overflow, burst capacity, and anything above the local profile. |

### Reference spec — decided

**`ref` = RTX 5070 Ti, 16 GB, desktop form factor.** The reasoning, recorded so it can
be re-evaluated rather than re-argued:

- **16 GB is the capability threshold.** It is the point at which garment try-on,
  model generation and identity all fit, so the entire pipeline runs locally.
- **The 5070 Ti and 5080 both ship 16 GB.** They differ in CUDA cores (8,960 vs 10,752)
  and power (300 W vs 360 W), not memory. VRAM decides capability; compute decides only
  speed. The 5070 Ti therefore reaches the same profile for less money, and the 5080's
  ~20% compute advantage is a speed purchase, not a capability one.
- **Desktop, not laptop.** Mobile variants carry less VRAM than their desktop namesakes,
  so a laptop card sharing a name can land in `dev` rather than `ref`. Desktop also
  sustains long batch runs without thermal throttling, and leaves the current laptop
  available as a second machine.
- **RTX 5090 (32 GB) is the only genuine step up** and is recorded as `max` but not
  planned. Revisit only if Flux at full precision or Flux LoRA training becomes
  necessary.
- An RTX 5080 SUPER with 24 GB has been reported but its launch has repeatedly slipped.
  Not planned around.

### Target system (profile `ref`)

The GPU is the only component that meaningfully constrains this workload. The rest of
the build should be adequate, not maximal — money spent on CPU here buys almost nothing.

| Component | Requirement | Note |
|---|---|---|
| GPU | RTX 5070 Ti, 16 GB, 300 W TGP | Requires a 12V-2×6 / 12VHPWR connector or the supplied adapter |
| PSU | 750 W recommended | Headroom over the 300 W card plus transients |
| CPU | Any current 6–8 core desktop part | Diffusion is GPU-bound. Do not overspend |
| RAM | **32 GB minimum**, 64 GB if training | CPU offload, large working images, and ComfyUI's own footprint |
| Storage | 2 TB NVMe SSD | Model weights are 40–80 GB (NFR-H3); artifacts accumulate per job |
| OS | Windows 11 | Linux is not precluded (NFR-M4) |

### Current machine (profile `dev`)

| Component | Spec | Consequence |
|---|---|---|
| GPU | GTX 1650 (Turing TU117), 4 GB GDDR5 | ~3 TFLOPS FP32. **No tensor cores** — fp16 halves memory but delivers minimal speedup. No bf16, no fp8, no FlashAttention-2. |
| VRAM usable | ~3.4 GB (Windows WDDM reserves the rest) | Budget against 3.4 GB, not 4 GB. |
| CPU | i7-9750H, 6C/12T, mobile | Fine for the jewellery line's CPU-bound stages; unusable for diffusion. |
| RAM | 16 GB | Enough for CPU offloading of one large model. |
| Thermals | Laptop chassis | Sustained load throttles; batch runs are slower per image than single runs. |

> On profile `dev`, the jewellery line runs fully and the apparel line does not run at
> all locally. That asymmetry disappears at `ref`.

### NFR-H1 — VRAM requirement per stage

Each stage declares a VRAM requirement. The Backend Router compares it against the
active profile and routes accordingly. ✅ runs; ⚠️ runs degraded (reduced resolution,
CPU offload, or a smaller model tier); ❌ must route elsewhere.

| Stage | Needs | `dev` 3.4 GB | `ref` 15 GB | `max` 30 GB |
|---|---|:--:|:--:|:--:|
| **Shared spine** | | | | |
| Segmentation / matting | 1.5–2.5 GB | ✅ | ✅ | ✅ |
| Background — SD1.5-class @ 768 px | ~2.5 GB | ✅ | ✅ | ✅ |
| Background — SDXL @ 1024 px | ~7 GB | ⚠️ offload | ✅ | ✅ |
| Background — Flux.1 fp8 | ~12 GB | ❌ | ✅ | ✅ |
| Background — Flux.1 fp16 | ~24 GB | ❌ | ❌ | ✅ |
| Relighting | ~3 GB | ⚠️ | ✅ | ✅ |
| Upscale (tiled) | ~1.5 GB | ✅ | ✅ | ✅ |
| Face restoration | ~1 GB | ✅ | ✅ | ✅ |
| **Jewellery line** | | | | |
| Landmark detection (hand / face / ear) | ~0.2 GB, CPU | ✅ | ✅ | ✅ |
| Fit & perspective warp | none — geometry | ✅ | ✅ | ✅ |
| Occlusion & contact shadow | none — compositing | ✅ | ✅ | ✅ |
| Plate generation *(one-time, ~20 images ever)* | ~8 GB | ❌ | ✅ | ✅ |
| **Apparel line** | | | | |
| Model generation (SDXL + identity adapter) | ~9 GB | ❌ | ✅ | ✅ |
| Human parsing + pose | ~2 GB | ✅ | ✅ | ✅ |
| Garment try-on (CatVTON-class) | ~8 GB | ❌ | ✅ | ✅ |
| Garment try-on (IDM-VTON-class) | ~14 GB | ❌ | ⚠️ tight | ✅ |
| **Training (optional, Phase 3)** | | | | |
| SD1.5 LoRA | ~10 GB | ❌ | ✅ | ✅ |
| SDXL LoRA | ~15 GB | ❌ | ⚠️ tight | ✅ |
| Flux LoRA | ~24 GB+ | ❌ | ❌ | ✅ |

**What each profile unlocks:**

- **`dev` (today).** The jewellery line runs end to end — its middle stage is
  deterministic compositing, not diffusion, so landmarks, warping and alpha compositing
  are cheap and largely CPU-bound. The apparel line does not run locally at all. Plate
  creation is the single exception, and it is a **one-time cost of ~20 images for the
  life of the catalogue** — rent an hour of GPU, or photograph real hands and necks
  instead (FR-6J.1.6).
- **`ref` (16 GB).** Both lines run entirely locally, including SDXL backgrounds, model
  generation, identity, and CatVTON-class try-on. Per-image cloud cost drops to zero.
  This is the profile the project is designed against.
- **`max` (32 GB).** Adds Flux at full precision, LoRA training for aesthetic
  consistency, heavier try-on models, and enough headroom to keep several models
  resident instead of loading and unloading between stages — which materially shortens
  wall-clock time per image.

### NFR-H1a — No stage may assume a profile

A stage declares what it needs; it must not hardcode a device, a precision, or an
offload strategy. Optimisations that exist only to survive `dev` (sequential CPU
offload, forced 768 px working resolution, SD1.5 substitution for SDXL) are **profile-
conditional settings**, never baked into stage logic. The same workflow definition must
run unmodified on all four profiles, differing only in the settings the profile supplies.

> This is what makes the hardware upgrade a config change rather than a rewrite, and it
> is the direct payoff of AD-4 and AD-6 in [Architecture](04-architecture.md).

### NFR-H2 — Concurrency and residency
Exactly one GPU stage executes at a time on the local backend. Idle VRAM after a
completed job must return to within 200 MB of baseline; a leak across ten sequential
jobs is a defect.

Model residency is profile-dependent, not fixed: on `dev`, weights are loaded before a
stage and released after it, because nothing else fits. On `ref` and `max`, frequently
used models stay resident up to a profile-declared budget, since repeated load/unload
cycles dominate wall-clock time once VRAM is no longer scarce. This is a profile
setting, never a stage-level decision (NFR-H1a).

### NFR-H3 — Disk
Model weights will occupy 40–80 GB. The installation must let the operator choose the
weights directory (a different drive from the application), verify free space before
download, and report per-model disk usage.

---

## 3.2 Performance targets

Targets are per image, at 1024 px working resolution, on the specified backend, after
model load. First run of a session pays an additional model-load cost.

| Stage | Backend | Target | Hard ceiling |
|---|---|---|---|
| Ingest + validation | Local CPU | < 2 s | 5 s |
| Segmentation + matting | Local GPU | < 15 s | 45 s |
| Background generation | Local GPU | < 90 s | 5 min |
| Relight + composite | Local GPU | < 60 s | 3 min |
| Model generation (apparel) | Remote | < 30 s | 2 min |
| Garment try-on (apparel) | Remote | < 60 s | 3 min |
| Landmark + fit + occlude (jewellery) | Local CPU | < 5 s | 20 s |
| Upscale to 2048 px | Local GPU | < 45 s | 2 min |
| **Jewellery line end-to-end** | `dev` local | **< 3 min** | 8 min |
| **Apparel line end-to-end** | `dev` + cloud | **< 5 min** | 12 min |
| **Jewellery line end-to-end** | `ref` local | **< 60 s** | 3 min |
| **Apparel line end-to-end** | `ref` local | **< 2 min** | 6 min |

### NFR-P1 — Model load
Cold model load must not exceed 60 s from local disk. Frequently-used small models
(segmentation, face detection) may stay resident if their combined footprint is under
1 GB.

### NFR-P2 — UI responsiveness
The UI must remain interactive during a run. Progress updates at least every 3 s.
Cancellation takes effect within 10 s.

### NFR-P3 — Batch throughput
Phase 3 target: 50 images unattended overnight without operator intervention, with
per-item failures isolated so one bad image does not stop the queue.

---

## 3.3 Quality requirements

These are the acceptance criteria that make output commercially usable. They are
enforced by the gates in [FR-8](02-functional-requirements.md#fr-8--quality-gates).

| ID | Property | Threshold | Rationale |
|---|---|---|---|
| NFR-Q1 | Matte edge accuracy | No visible halo, rim, or stair-stepping at 100% zoom | Visible cutout edges are the most common tell of an automated pipeline |
| NFR-Q2 | Product colour fidelity | Mean ΔE2000 ≤ 3.0 over the product region; max ≤ 6.0 | Above ΔE 3 the shift is visible side by side; a customer receiving a differently-coloured item is a returns and trust problem |
| NFR-Q3 | Print/texture retention | Structural similarity of the garment region ≥ 0.80 against the warped source | Guards against the try-on model regenerating a plausible-but-wrong print |
| NFR-Q4 | Face identity consistency | Cosine similarity ≥ 0.65 against the persona embedding | Below this the catalogue visibly features different people |
| NFR-Q5 | Anatomy | Zero tolerance on extra/missing digits or limbs in accepted output | Non-negotiable; a single six-fingered hero image is a brand incident |
| NFR-Q6 | Output resolution | ≥ 2048 px long edge, ≥ 300 dpi metadata for print profiles | Marketplace and print minimums |
| NFR-Q7 | Compression | JPEG exports show no visible banding in gradient backgrounds | Generated gradients band badly at low quality settings |
| NFR-Q8 | Aesthetic consistency | Images in one collection share light direction, colour register and framing | A catalogue must look like one shoot |
| NFR-Q10 | **Jewellery scale accuracy** | Rendered product size within ±5% of true physical size, resolved against the plate's scale reference | A bangle rendered 20% oversized misrepresents the product. Unlike a colour shift, the customer cannot see this is wrong until the parcel arrives |
| NFR-Q11 | **Jewellery occlusion correctness** | Zero product pixels drawn over a region the anatomy should occlude | A chain rendered in front of the neck instead of behind it is the single clearest tell that an image is composited |
| NFR-Q12 | **Line separation** | No apparel output contains jewellery; no jewellery output contains a garment or an identifying face | The two lines are separate businesses (FR-1.6a) and must not cross-contaminate |

### NFR-Q9 — Manual intervention rate
Across a 50-image representative test set, ≤ 10% of outputs should require manual mask
correction or a full regeneration. This is the headline measure of whether the pipeline
is production-ready or a demo.

---

## 3.4 Reliability

- **NFR-R1.** A stage failure must not lose completed work. Every intermediate artifact
  is written to disk before the next stage begins, and a failed job resumes from the
  last good artifact.
- **NFR-R2.** CUDA out-of-memory is an expected condition on this hardware, not a crash.
  It must be caught, reported with the stage and the attempted resolution, and offered a
  reduced-resolution retry.
- **NFR-R3.** Remote backend failures (network, quota, credentials) surface as actionable
  messages naming the cause. No silent retries beyond two attempts with backoff.
- **NFR-R4.** Model downloads resume after interruption and verify checksums before use.
- **NFR-R5.** The application starts and reports a clear diagnostic when the GPU is
  unavailable or the driver is mismatched, rather than failing at first inference.

## 3.5 Usability

- **NFR-U1.** Installation completes from a documented sequence of commands on a clean
  Windows 11 machine, in under an hour on a 50 Mbps connection.
- **NFR-U2.** Every error message states what failed, why, and what to do next.
- **NFR-U3.** No ML terminology in the primary operator UI. "Denoising strength" is a
  maintainer setting; the operator sees "how much to change the background".
- **NFR-U4.** Destructive actions (delete persona, clear outputs) require confirmation.

## 3.6 Security & privacy

- **NFR-S1.** The UI binds to `127.0.0.1` only. Exposing it on a network interface
  requires explicit configuration and an explicit warning.
- **NFR-S2.** Product images and reference faces never leave the machine unless a stage
  is routed to the remote backend, and that routing is disclosed in the UI per FR-10.5.
- **NFR-S3.** Remote backend credentials are stored outside the repository, read from
  environment or a git-ignored file, and never written into job manifests or logs.
- **NFR-S4.** Face embeddings are biometric data. They are stored locally, never
  transmitted to a remote backend unless that backend performs the identity stage, and
  are deleted with their persona.
- **NFR-S5.** Model weights are downloaded only from pinned, checksummed sources. No
  arbitrary code execution from downloaded checkpoints — prefer `safetensors`, never
  load pickled checkpoints from untrusted sources.
- **NFR-S6.** Output images carry no EXIF from the source, including GPS.

## 3.7 Maintainability & portability

- **NFR-M1.** Pipeline stages are independently replaceable. Swapping the segmentation
  model must not require changes outside its adapter.
- **NFR-M2.** Every model is registered in a manifest recording its source, revision
  hash, licence tier, VRAM requirement and adapter class. Nothing is hardcoded in
  pipeline logic.
- **NFR-M3.** Python dependencies are locked. CUDA and PyTorch versions are pinned and
  documented, since this is where reproducibility on Windows most often breaks.
- **NFR-M3a.** **Blackwell requires a recent toolchain.** The RTX 50-series reports
  compute capability `sm_120`, which older PyTorch builds do not contain kernels for.
  A build compiled against CUDA 12.8 or newer is required; an older build will install
  cleanly, detect the GPU, and then fail at first inference with a "no kernel image is
  available" error rather than anything that names the real cause. Verify `sm_120`
  support at environment setup, and surface it in the startup diagnostic (NFR-R5). The
  same applies to ComfyUI's bundled dependencies and to any custom node shipping
  precompiled CUDA extensions.
- **NFR-M4.** The system targets Windows 11 primarily, with no deliberate barrier to
  Linux. Path handling must be OS-agnostic from the start.
- **NFR-M5.** Structured logs per job, retained for 30 days, sufficient to reconstruct
  a failure without reproducing it.
