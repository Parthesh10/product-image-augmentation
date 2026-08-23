# Image Augmentation Pipeline

An open-source, locally-hosted image pipeline that turns flat product photographs into
finished e-commerce and campaign imagery. It serves **two separate businesses** whose
imagery is never combined:

**Jewellery line** — bangles, necklaces, earrings, rings. The real product is
composited onto a curated body-part plate: a hand, a wrist, a neck, an ear. Only the
relevant body part is shown, never a full model and never a garment. No diffusion
touches the product, so the piece a customer sees is the piece that ships.

**Apparel line** — evening gowns and lehengas / langas. The garment is rendered onto an
AI-generated human model whose face comes from a reusable reference identity, so one
"model" carries an entire catalogue.

Both lines share a common spine: isolate the product, generate a backdrop from an Indian
visual-aesthetic library, match the lighting, upscale, export.

Stages are backend-agnostic; the execution target is a config choice (AD-6, FR-10).
Matting runs on Modal serverless, because it is the one stage that needs a GPU and the
current card cannot run it — see **[doc 11 §11.1](docs/11-implementation.md)**.
Everything else is numpy and PIL and runs on the operator's machine.

## Why

Two purposes, both first-class:

1. **Learning** — building this is how the owner learns computer vision, diffusion
   models and production ML pipelines. The process is part of the deliverable, which is
   why [Architecture](docs/04-architecture.md) explains mechanism rather than only
   decisions, and why stages are assembled from open components rather than hidden
   behind a hosted API.
2. **Commerce** — the output replaces listing photography on a live e-commerce
   storefront. This makes model licensing binding rather than precautionary, and makes
   product truth (colour, scale) a returns-and-trust issue rather than a cosmetic one.

Where the two conflict, the rule is **learn on the spine, buy on the edges**: build and
understand what defines the product — matting, fitting, occlusion, compositing,
relighting — and use off-the-shelf infrastructure for everything that teaches nothing
about images. See [Vision & Scope §1.1a](docs/01-vision-and-scope.md).

---

## Document index

| # | Document | What it covers |
|---|---|---|
| 01 | [Vision & Scope](docs/01-vision-and-scope.md) | Problem, goals, non-goals, users, phasing |
| 02 | [Functional Requirements](docs/02-functional-requirements.md) | Numbered FRs for every pipeline stage |
| 03 | [Non-Functional Requirements](docs/03-non-functional-requirements.md) | Performance, VRAM budgets, quality gates, reliability |
| 04 | [Architecture](docs/04-architecture.md) | Component design, data flow, execution backends |
| 05 | *Model & Repository Selection* | **Not written.** Candidate models, VRAM, licences. Partly overtaken — the models actually chosen are recorded in doc 11 |
| 06 | *Aesthetic Specification* | **Not written.** The 13 shipped backdrops are defined in `src/imgaug/backgrounds.py` |
| 07 | [Data Model](docs/07-data-model.md) | Folder layout, `index.json`, `manifest.json`, the caches, and what is deliberately not in git |
| 08 | *Licensing & Compliance* | **Not written.** Dropped from blocking to background when the apparel line was paused — Business 1 needs no try-on or identity model |
| 09 | [Roadmap](docs/09-roadmap.md) | Milestones with acceptance criteria |
| 10 | [Input Image Assessment](docs/10-input-image-assessment.md) | What the real sample photos are, and the corrections they force |
| 11 | [Implementation](docs/11-implementation.md) | What was built, and the hardware assumption it overturned |

Docs 05, 06 and 08 are listed because other documents reference them by number
and a gap in the sequence reads as a mistake. They are unwritten, not missing:
the links are removed rather than left pointing at files that do not exist.

---

## Scope

**Business 1 — prioritised.** Three product families. The table below is the
original assessment sample ([doc 10](docs/10-input-image-assessment.md)); the
library now holds 94 photographs — 180 imported, 86 discarded as low
quality (see *Discarding a photograph* below):

| Family | Assessment sample | Full library | Treatment | Needs a body part? |
|---|---|---|---|---|
| **Bangles** (silk thread chooda) | 18 | 68 | Stack fitted along the forearm, per-bangle occlusion | Yes — wrist plate |
| **Flower jewellery** (bridal sets) | 6 | 15 | Flat-lay, background replaced | No |
| **Diwali decor** (Shubh Labh door hangings) | 4 | 5 | Placed in a doorway or wall scene | No — architectural |

**Business 2 — deprioritised.** Apparel (evening gowns, lehengas / langas) is paused. It
needs 16 GB of VRAM and has unresolved model-licensing questions; neither blocks
Business 1.

- **Interface:** local Gradio web UI in the browser.
- **Compute:** everything except matting runs on the current GTX 1650. Matting runs on
  Modal — the card cannot run the model at all (doc 11 §11.1).
- Product lines never mix — no image contains both apparel and jewellery. Sarees are out
  of scope.

## Build strategy

Three steps, defined by available compute. The GPU upgrade is ~3–4 months out, so
**nothing blocks on it.**

| Step | Compute | Delivers |
|---|---|---|
| **1** | Current machine (`dev`) + `cloud` for matting | The complete jewellery line, end to end — shippable. **Revised:** `dev` alone cannot do this ([doc 11 §11.1](docs/11-implementation.md)) |
| **2** | Paid cloud (`cloud`) | **Merged into Step 1** — matting is a prerequisite, not a follow-on. Then plate creation and apparel |
| **3** | Upgraded desktop (`ref`) | Nothing new — everything already built, now local and free |

Step 3 delivers no new features *by design*. If the upgrade required building anything,
the profile abstraction has failed. Full milestones and acceptance criteria in
[Roadmap](docs/09-roadmap.md).

## Hardware profiles

The pipeline targets a set of declared profiles, not one machine. Stages declare what
they need, profiles declare what's available, and the router matches them — so changing
GPU is a config change, not a redesign.

| Profile | Hardware | Usable VRAM | What it runs |
|---|---|---|---|
| `dev` | GTX 1650, 4 GB — **current machine** | ~3.4 GB | Authoring and preview only. **Cannot run matting**: fp32 OOMs, fp16 returns all-NaN ([doc 11 §11.1](docs/11-implementation.md)) |
| `ref` | **RTX 5070 Ti desktop, 16 GB — reference spec** | ~15 GB | Both lines, fully local |
| `max` | RTX 5090, 32 GB — recorded, not planned | ~30 GB | Adds Flux at full precision and LoRA training |
| `cloud` | **Modal serverless, A10G** | 24 GB | Matting for every job. Not burst capacity — the only path to first output |

Local and remote run side by side by design — neither is a fallback for the other
(FR-10.2). Stages declare VRAM requirements; profiles declare capabilities; the router
matches them. **A GPU upgrade is a config change, not a redesign** (AD-9).

> **Why the 5070 Ti:** it and the RTX 5080 both ship **16 GB**, differing by ~20% in
> compute. For this workload VRAM decides what can run at all and compute only decides
> how fast — so they have identical capability, and the 5080 is a speed purchase. 16 GB
> is the threshold where garment try-on, model generation and identity all fit locally.
> Desktop rather than laptop because mobile variants carry less VRAM than their desktop
> namesakes. Target system spec and the Blackwell toolchain requirement are in
> [Non-Functional Requirements §3.1](docs/03-non-functional-requirements.md).

## Status

**M0, M1 and M2a are built and produce passing output**, and there is now a
working **operator layer** on top of them — a photo library, a variation
engine, candidate generation, manual mask correction, and a one-way handoff
into the storefront. A flower-jewellery set renders on a generated backdrop at
ΔE2000 = 1.70 against a 3.0 budget, with every intermediate artifact
inspectable. See **[doc 11](docs/11-implementation.md)** for the pipeline and
**[ARCHITECTURE §10](ARCHITECTURE.md)** for the operator layer.

**61 tests, one command:** `.venv\Scripts\python.exe tests
un_all.py`.

### Running it

The package is not pip-installed into the venv, so **`PYTHONPATH` must point at
`src`** or every command fails with `ModuleNotFoundError: No module named
'imgaug'`. In PowerShell:

```powershell
cd "e:\Claude Workspace\Business 1\Image Augmentation"
$env:PYTHONPATH="src"

# The operator UI on localhost — opens a browser at http://127.0.0.1:7860
.venv\Scripts\python.exe -m imgaug.ui
```

Ctrl+C in the terminal stops it. Three tabs:

- **Operator** — the working loop. Pick an unprocessed photograph, generate a
  set of candidates, compare them against their gate results, choose one and
  file it into a category, or reject it with a reason. Queue labels flag the
  photographs that are too small to render before you wait for one.
- **Correct a matte** — the FR-2.5 brush, for the ~1 image in 10 the model
  gets wrong. Green adds to the matte, red erases.
- **Run one (advanced)** — a single graph run with every intermediate shown.

Pick `local_cpu` as the backend until `modal setup` has been run.

Everything else:

```powershell
$env:PYTHONPATH="src"

.venv\Scripts\python.exe -m imgaug.cli --health          # check the backend
.venv\Scripts\python.exe -m imgaug.cli --family flower_jewellery --limit 3
.venv\Scripts\python.exe -m imgaug.cli --list-colourways

# Bangles auto-route to the bangle_stack graph, which is M2b and NOT BUILT.
# Without --graph flat_lay the run exits 0 having silently skipped the image.
.venv\Scripts\python.exe -m imgaug.cli --path "Business 1 Photos\Bangles\<file>.jpeg" `
    --graph flat_lay --backend local_cpu

# The whole suite: 8 files, 61 tests, about a minute
.venv\Scripts\python.exe tests\run_all.py

# work/ keeps every intermediate of every run and grows fast -
# a variation set of four writes four job directories at a time
.venv\Scripts\python.exe -m imgaug.cli --clean-work --dry-run
.venv\Scripts\python.exe -m imgaug.cli --clean-work 10

# Or any one file on its own - each is directly runnable
.venv\Scripts\python.exe tests\test_maskedit.py
```

### The photo library

`library/` is the working set: `incoming/` holds every source photograph,
`approved/<category>/<slug>/` is where a finished product is filed. Originals
are never moved — importing copies, and `Business 1 Photos/` stays untouched
as the archive. Status lives in `library/index.json`, not in which folder a
file sits in. The whole tree is gitignored, for the same reason the photos are.

```powershell
$env:PYTHONPATH="src"

.venv\Scripts\python.exe -m imgaug.library --import       # copy photos in
.venv\Scripts\python.exe -m imgaug.library --status       # counts by status
.venv\Scripts\python.exe -m imgaug.library --unprocessed  # what needs a decision
.venv\Scripts\python.exe -m imgaug.library --check-categories   # drift vs storefront

# As more photographs arrive, or duplicates need clearing out
.venv\Scripts\python.exe -m imgaug.library --near-duplicates   # report look-alikes
.venv\Scripts\python.exe -m imgaug.library --reconcile        # index vs disk
.venv\Scripts\python.exe -m imgaug.library --prune            # drop dead entries
```

**Discarding a photograph.** Move the original into `Business 1 Photos/Archive
low quality/` and the importer stops seeing it — that folder is in
`IGNORED_SOURCE_DIRS` (`config.py`) and is never descended into, so a discard
survives the next `--import`. The copy already inside `library/` is cleared
out separately, matched by content hash so a rename does not hide it:

```powershell
.venv\Scripts\python.exe -m imgaug.library --drop-ignored --dry-run
.venv\Scripts\python.exe -m imgaug.library --drop-ignored
```

It deletes the library copy and its index row, never the original. 86 of the
first 180 went this way — every one of the 37 that fell below the 512 px floor,
plus 49 more the operator did not want — leaving **94** photographs, all of
them renderable.

### Triaging what can be published

Before anything new goes on the site: roughly 20 photographs carry another
vendor's watermark and 6 show customers' faces. This writes all 94 onto one
self-contained page, grouped by family, large enough to judge — a contact
sheet, in the darkroom sense: every frame on one sheet, at a size you can
decide from.

```powershell
.venv\Scripts\python.exe -m imgaug.triage --sheet
```

It marks resolution and **nothing else** — no watermark flag, no face flag.
Three watermark detectors were built and all three were wrong in both
directions; the signal is semantic and needs OCR, which is not available here.
A screen that is wrong both ways gets trusted for a week and ignored after,
including on the ones that matter. TASK.md §H has the full account.

Near-duplicate detection **reports and never merges** — which of two frames of
one piece is the keeper is a judgement about the photograph, not the file.
See TASK.md §G.

### Handing work to the storefront

Filing in the Operator tab writes into `library/approved/` and stops there, on
purpose: a half-finished experiment must not be able to reach a deploy. Taking
it across is a separate step that reports unless you pass `--apply`.

```powershell
.venv\Scripts\python.exe -m imgaug.sync              # what would move
.venv\Scripts\python.exe -m imgaug.sync --apply      # stage it
```

That stages the chosen renders into `library/sync-outbox/` and writes
`library/groups-proposal.json`. It does **not** encode images — the storefront
already owns that, and two encoders would drift. From the storefront:

```powershell
npm run images -- --source="../Image Augmentation/library/sync-outbox"
npm run images -- --from-groups
```

Products arrive with `available: false` and empty description, occasions, work
and colours. Those are left blank rather than invented, because a generated
description reads plausibly enough to ship.


First-time setup, and the two commands that unblock the cloud backend:

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
modal setup                  # one-time, opens a browser. NOT YET DONE.
modal deploy modal_app.py    # ~3 min, downloads weights once
```

Until `modal setup` has been run, `--backend local_cpu` is the only one that
works. It shells out to a separate interpreter that has torch
(`Boutique Business/.venv-birefnet`) and takes 90–170 s an image cold — though
a matte is cached after the first run, so a second pass over the same
photograph is ~14 s.

| Milestone | State |
|---|---|
| M0 Foundation | ✅ Built |
| M1 Shared spine | ✅ Built — ingest → restore → matte → background → relight → composite → gates → export → colourways |
| M2a Flat-lay and decor | ✅ Built — both graphs, material class drives relighting |
| M2b Bangle stacks | ⬜ Not built — needs the wrist plate library |
| **Operator layer** *(not a numbered milestone — added 2026-08-23)* | ✅ Built — photo library, variation engine, candidate generation (one matte, N renders), FR-2.5 mask correction, storefront handoff, triage contact sheet |

| Doc | State |
|---|---|
| 01-04, 09, 10 | ✅ Written |
| 05 Model & Repository Selection | ⬜ Not written — partly overtaken; models actually chosen are in doc 11 |
| 06 Aesthetic Specification | ⬜ Not written — backgrounds are procedural for now (doc 11 §11.4) |
| **07 Data Model** | ✅ **Written 2026-08-23** — the library layout, `index.json`, `manifest.json`, the two caches, and what is deliberately not in git |
| 08 Licensing & Compliance | ⬜ Not written — dropped to background when apparel was paused |
| 11 Implementation | ✅ Written |
