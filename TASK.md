# TASK — state of play

Working log for picking this up in a fresh conversation. Last updated
**2026-08-23**.

Two separate projects live under `Business 1/`. Both are covered here because
they share a subject and got worked on together.

| Project | Path | Repo |
|---|---|---|
| Jewellery storefront | `Business 1/jwelery-business/` | `github.com/Parthesh10/jwelery-business` |
| Image augmentation pipeline | `Business 1/Image Augmentation/` | `github.com/Parthesh10/product-image-augmentation` |

---

## PRIORITY BOARD

Every open task, ranked. **P0 blocks something else; P1 is next; P2 is real but
waiting on a dependency; P3 is worth doing and blocks nothing.** The *Owner*
column matters as much as the priority — four of these cannot be done by me at
all, and pretending otherwise is how they stay open for months.

| # | Pri | Task | Owner | Blocks / note |
|---|---|---|---|---|
| 1 | **P0** | `modal setup` + `modal deploy modal_app.py` | **You** — OAuth, I cannot run it | A batch over 180 photographs. Not the retry loop any more (see §E.4) |
| 2 | **P0** | Send the phone originals as **Document**, not Photo | **You** | **37 of 180 photographs are unusable without this** — measured, see §F. No longer a "free win"; it is a blocker |
| 3 | ~~P0~~ | ~~R1 — a source of variation~~ **DONE 2026-08-23** | Me | `variations.py` + `candidates.py`. A set of 4 renders on one matte |
| 4 | ~~P0~~ | ~~Operator UI: pick → generate → compare → choose → file~~ **DONE 2026-08-23** | Me | `operator_ui.py`, the "Operator" tab. R4 and R5 landed with it |
| 5 | **P1** | Triage the 180 photographs: ~20 watermarked, 6 with faces | **You** — the sheet is built, the calls are yours | Publishing anything new. `--sheet` gives you all 180 on one page; see §H for why nothing is auto-flagged |
| 6 | ~~P1~~ | ~~R4 — "mock on a model" disabled with its reason~~ **DONE** | Me | Shipped inside the operator tab, with Diffusion backdrop alongside it |
| 7 | ~~P1~~ | ~~R7 — `sync.py`, the one-way handoff~~ **DONE 2026-08-23** | Me | Stages into `library/sync-outbox/` + a groups proposal. Never writes to the storefront |
| 7b | ~~P1~~ | ~~Library growth: re-import, reconcile, prune, near-duplicates, replace~~ **DONE** | Me | New photographs and duplicate cleanup, see §G |
| 8 | **P2** | M2b bangle stacks — forearm landmarks, occlusion, stack order | Me | Gated on a wrist plate library that does not exist. Largest family |
| 9 | **P2** | Batch the whole catalogue and wire outputs into the storefront | Me | Depends on 1, 4, 5 |
| 10 | **P2** | Diffusion backgrounds for the decor line | Me | `DiffusionBackground` is the seam and raises today |
| 11 | **P3** | Choose the brand name | **You** | Storefront launch. Three places change together |
| 12 | **P3** | Docs 05, 06, 08 — never written | Me | Nothing. **Doc 07 is now written**; 05/06/08 unlinked so no reference points at a missing file |
| 13 | ~~P3~~ | ~~FR-3.2: 12 backdrop presets minimum~~ **DONE 2026-08-23** | Me | Was 9, now 13. Four new registers: wood, ceremonial green, warm pale, decor textile |
| 14 | ~~P3~~ | ~~Doc 07 Data Model; ARCHITECTURE §10; one test command~~ **DONE** | Me | 61 tests across 8 files run by `tests/run_all.py` |
| 15 | ~~P3~~ | ~~ARCHITECTURE §2's class diagram predates the operator layer~~ **DONE** | Me | §2b added for `Photo`, `Variation`, `Candidate`, `Screened`. Kept separate because the spine and the operator layer share no types |
| 16 | ~~P3~~ | ~~`work/` grows without bound~~ **DONE** | Me | `--clean-work [KEEP]`, keeps the most recent. Was 955 MB across 141 job dirs this session alone |

### Storefront, separately

| # | Pri | Task | Owner |
|---|---|---|---|
| S1 | **P0** | Decide on `catalogue-carousels-and-colours` — merge or leave | **You** |
| S2 | **P1** | Fill `instagram`, `email`, shop address in `site.ts` | **You** |
| S3 | **P1** | Launch-blocking pages: bangle sizing / delivery (R19), returns (R20) | Me, needs your policy |
| S4 | **P2** | Rewrite the About page in the family's own words | **You** |

**Done this session: 3, 4, 6, 7, 7b, and the triage sheet for 5.** Next for me: **7** (`sync.py`), then a
resolution-aware assist for 5. Items 1, 2, 5 and 11 are yours and nothing I do
can substitute for them — and item 2 is now measurably blocking 37 photographs
(§F), not merely improving them.

---

## A. Jewellery storefront — DONE

Next.js 15 catalogue site, migrated from a cloned boutique repo.

- [x] **Brand config repointed** (`ae98f72`) — `src/lib/site.ts` is the only
      file with business details in it
- [x] **Catalogue schema re-shaped around jewellery** (`d8f5180`) —
      `CATEGORIES`, `OCCASIONS`, `MATERIALS` (was `FABRICS`), `WORK_TYPES`;
      `fabric` → `material` throughout; boutique's 72 garment photos removed
- [x] **Page copy rewritten** (`6ad5106`) — fittings and 8–10 week commissions
      → bangle sizing and 7–10 day lead times
- [x] **Catalogue built from real photos** (`b467b1d`) — 37 products from 84 of
      the 181 source photos
- [x] **Docs updated** (`6fd8a3d`)
- [x] **WhatsApp number set to 9301333345** (`5b6809e`)
- [x] **Festival palette** (`7e3ac5a`) — maroon + marigold on warm cream;
      fixed 3 pre-existing WCAG AA contrast failures on the way through
- [x] **Mobile overflow fixed** (`1a09d71`) — `/catalogue` had a document
      scrollWidth of 1098px on a 390px viewport

#### On the branch `catalogue-carousels-and-colours` — not merged, not pushed

Four commits off `main`, written in a session that did not update either
TASK.md. They typecheck and build clean (46 pages, 37 product routes) and all
168 image references resolve to tracked files. Merging is an open decision.

- [x] **Photos filed by category** (`93f61d4`) —
      `public/products/<category>/<slug>/`. This is the layout §E.2 below
      assumes, so the operator UI's filing step is now a file move rather than
      a translation.
- [x] **Colour selector** (`a1cad25`) — `ColorSelector.tsx`, plus
      `COLOR_SWATCHES` / `THREAD_PALETTE` in `src/types/product.ts`. Swatches
      only; it rewrites the WhatsApp deep link and shows no generated imagery.
- [x] **Carousels** (`8f915bf`) on the catalogue and product pages
- [x] **Docs** (`5905e80`) — `CLAUDE.md`, `README.md`, `docs/design.md`,
      `docs/requirements.md`. Both TASK.md files were missed and have since
      been brought up to date.

### Pending — storefront

- [ ] **Choose the brand name.** `site.ts` says `'Brand Name TBD'`, url is
      `example.netlify.app`, product codes are `XX-`. Three places change
      together; the header comment in `site.ts` lists them. Shortlist from the
      naming round: Khanak Bazaar, Jhilmil Bazaar, Utsav Ghar.
- [ ] Fill `instagram`, `email`, and the shop address in `site.ts`
- [ ] Rewrite the About page paragraphs in the family's own words (marked TODO
      in `src/app/about/page.tsx`)
- [ ] Triage the remaining 97 source photos in `public/products/_unsorted/`
- [ ] **Do not publish** without checking: ~20 Diwali photos carry another
      vendor's "Item No. / Price" watermarks; 6 show customers' faces
- [ ] Write the two launch-blocking pages: remote bangle sizing / delivery
      (R19) and returns policy (R20)
- [ ] **Decide what happens to `catalogue-carousels-and-colours`** — merge to
      `main`, or leave it as a branch. Nothing blocks the merge technically.
- [ ] **Five commits are local-only and the branch has never been pushed.**
      `origin/main` is still at `1a09d71` (see §C)

---

## B. Image augmentation pipeline

### Done

- [x] **M0 Foundation** — stage registry, pipeline runner, artifact store, job
      manifest, hardware profiles (`src/imgaug/pipeline.py`, `config.py`)
- [x] **M1 Shared spine** — ingest → restore → matte → background → relight →
      composite → gates → export → colourways
- [x] **M2a Flat-lay and decor graphs** — both run and pass their gates
- [x] **Modal backend** (`modal_app.py`) — BiRefNet fp32 matting on A10G,
      weights on a Volume
- [x] **local_cpu backend** — BiRefNet on CPU in a separate interpreter, so
      the pipeline can be exercised with no account and no spend
- [x] **Procedural backdrop library** (`backgrounds.py`) — **13 presets**,
      linear light, deterministic. FR-3.2 asks for 12 at Phase 1; it was 9
      until 2026-08-23. The four added fill registers the first nine missed —
      wood, ceremonial green, a warm pale for the peach and blush pieces, and
      a textile backdrop for decor, which had four architectural presets and
      nothing else
- [x] **CIEDE2000 colour gate** (`color.py`) — agrees with scikit-image to
      1.9e-13 over 20k random pairs; `tests/test_color.py`
- [x] **Budget-aware relighting** — solves for its own strength against the ΔE
      budget instead of assuming a fixed one
- [x] **Restoration layer** (`esrgan.py`, `stages.restore`) — Real-ESRGAN x4
      with tiled inference and a Lab colour guard
- [x] **Colourway generation** (`recolour.py`, `stages.colourways`) — 10
      thread colours, gold/kundan/pearl protected by an adaptive hue window
      plus a chroma-ratio term
- [x] **Gradio UI** (`ui.py`) and **CLI** (`cli.py`)
- [x] **docs/11-implementation.md** — what was built and what it overturned

### Verified working

Run with `--backend local_cpu` (slow but no account needed):

| Test | Result |
|---|---|
| Flower set, flat_lay, ivory_studio | passes, ΔE2000 **1.70** |
| Shubh Labh hanging, decor, teak_doorway | passes, ΔE2000 **2.42** |
| Red chooda, 10 colourways (direct) | gold bands and kundan hold across all 10 |
| Red chooda, full pipeline + 8 colourways | passes, ΔE2000 **1.42**, 8 previews written |
| CIEDE2000 conformance | passes |
| **Red bangle, flat_lay + `--restore always`** | **passes, ΔE2000 1.555**, 465s (restore ~360s of it) |

### Pending — pipeline

- [ ] **`modal setup` + `modal deploy modal_app.py`.** Blocking everything
      cloud. I cannot run the OAuth flow. Until then only `--backend
      local_cpu` works, at 90–170 s an image instead of ~20 s.
- [x] **The restoration layer has now run** (2026-08-22, `local_cpu`).
      `build_rrdbnet()` loads the official `params_ema` checkpoint strictly and
      cleanly — 702 tensors on both sides, 0 missing, 0 unexpected, 0 shape
      mismatches. Output verified real, not the silent-failure mode: no NaN,
      not all-black, full 256-level histogram, and the overlapped tiling leaves
      no seams (gradient at the tile boundaries is *below* the frame average).
      A 1280x853 source took ~360s on CPU; the full 9-stage run was 465s and
      passed every gate at ΔE2000 1.555.

      Two things the run turned up:

      - **`WEIGHTS_SHA256` was wrong**, and nothing referenced it — the
        constant was declared once and never used, so both download paths
        fetched the weights unverified. The declared value shares a
        45-character prefix with the real digest and then diverges, which is
        what a hash written from memory looks like rather than a hash of a
        different file. The checkpoint itself is genuine: two independent
        downloads agree byte for byte at 67,040,989 bytes. Corrected, and
        `fetch_weights()` in `esrgan.py` now actually enforces it for both
        backends. Downloads also land on a `.part` file and rename only on
        completion — the old `if not ckpt.exists()` treated an interrupted
        download as finished.
      - **Bangles auto-route to `bangle_stack`**, which is unbuilt M2b, so the
        obvious command exits 0 having done nothing. Pass `--graph flat_lay`
        explicitly. Worth knowing before batching the catalogue.
- [x] ~~Colourways through the full pipeline~~ — verified. 9 stages, all
      gates pass, 8 previews written. See the table above.
- [x] **Gradio UI has now been launched** and serves — both tabs render and
      every component resolves. Launching it turned up that `theme=` on the
      `gr.Blocks` constructor is ignored in Gradio 6 (it moved to `launch()`),
      so the UI had been rendering unthemed; fixed. Still superseded by the
      operator UI in **§E**, but the correction tab is the part that survives
      that rewrite — the loop is the same whatever picks the photograph.
- [ ] M2b bangle stack fitting — forearm landmarks, per-bangle occlusion,
      stack ordering. Gated on a wrist plate library that does not exist
- [x] **FR-2.5 manual mask correction — built** (2026-08-23, branch
      `fr-2.5-manual-mask-correction`). One brush, two colours: green adds to
      the matte, red erases. Strokes are feathered by default, because a hard
      brush would punch a binary hole in a matte the rest of the pipeline
      built to have soft edges (FR-2.2) and the composite would show a
      stair-stepped outline wherever the operator painted.

      It rides on a new `alphacache` (FR-2.8), which is the more reusable
      half: mattes are keyed on **source pixels**, not filename, so two copies
      of a photo share one and an edited photo invalidates it. Backend and
      infer size are in the key too, so a `local_cpu` matte is never silently
      substituted for a Modal one. Corrected mattes live in their own
      namespace, always win, and are **never clobbered by a later automatic
      run** — that asymmetry is the whole point, since a human looked at that
      one.

      Measured: cold 88.5s, warm **13.5s**, with byte-identical gate values,
      so the cached alpha is the same alpha and ~75s of matting is gone. This
      also delivers §E.3 R2 ahead of the operator UI — a four-variation retry
      set now costs one GPU call, not four.

      `--alpha PATH` and `--fresh-matte` on the CLI; a "Correct a matte" tab
      in `ui.py`. 10 tests in `tests/test_maskedit.py`.
- [ ] Diffusion backgrounds — `DiffusionBackground` is the seam, raises today
- [ ] Batch the whole catalogue and wire outputs into the storefront

### Known-wrong docs

`README.md` and `docs/09-roadmap.md` said Business 1 "runs entirely on the
current GTX 1650". It does not — see `docs/11-implementation.md` §11.1.

- [x] **`docs/09-roadmap.md` corrected** (2026-08-22) — Step 2 merged into
      Step 1, with the reason stated inline: M3 is a *prerequisite* of M2a,
      not a follow-on, because matting cannot run locally at all. §9.3 now
      says `dev` is an authoring and preview profile that runs every stage
      except matting. The step *numbering* was deliberately left alone — Step 3
      keeps its name so every other reference to it stays valid.
- [x] **`docs/01-vision-and-scope.md` corrected** (2026-08-22) — the
      jewellery/apparel comparison table carried the same disproved claim in
      two rows ("Fully local" on `dev`, "Zero marginal cost on any profile").
      This one was not on the known-wrong list; found by sweeping every doc for
      the claim rather than trusting the list.
- [x] **Doc 07 (Data Model) written** (2026-08-23) — the four stores and how
      badly each is to lose, `index.json`, `manifest.json` and the `is_preview`
      flag, the two caches, and what is deliberately not in git. It documents
      shipped code rather than intent, which is why it could be written now and
      05/06/08 still cannot.
- [ ] Docs 05, 06, 08 were never written. **The links to them are gone** —
      README lists them as unwritten, and the 11 cross-references in docs 01,
      02, 04 and 09 are plain text now, so nothing points at a file that does
      not exist.

---

## C. Repo state

### `product-image-augmentation`

- [x] **`git init`, first commit, pushed** to
      `git@github.com:Parthesh10/product-image-augmentation.git` (`fc3b543`,
      26 files, `main`)
- **`Business 1 Photos/` is gitignored on purpose.** 181 files, and among them
  ~20 carrying another vendor's watermarks and 6 showing customers' faces.
  Pushing those to GitHub is worse than putting them on the site. Decide
  deliberately before changing this.

### `jwelery-business`

Something on this machine pushes after commits — the reflog shows two
`update by push` entries I did not run, and no git hook or Claude hook exists
in the repo. Probably a VS Code Sync. Worth knowing, because it means commits
reach GitHub without an explicit push.

It has **not** pushed the recent work. As of 2026-08-22:

```
origin/main                        1a09d71
main                               5ae621c   (1 ahead of origin/main)
catalogue-carousels-and-colours    5905e80   (4 ahead of main, no upstream)
```

Working tree clean. Five commits exist only on this machine.

**Before any push, re-check the photo hazard.** `public/products/_unsorted/`
is gitignored and the 97 untriaged photos — including the ~20 carrying another
vendor's watermarks and the 6 showing customers' faces — are untracked and stay
that way. The 168 tracked files are the 84 curated photos plus thumbnails.
Verified 2026-08-22; verify again if the ignore rules change.

---

## D. The one free win, still not taken

Every source photo is a WhatsApp copy: median short edge 964 px, EXIF
stripped, JPEG artifacts on every edge. The originals on the phone are
3000–4000 px.

**Send them as Document, not Photo.** Zero cost, and every stage of both
projects inherits the difference. The restoration layer exists to make the
best of copies — it infers detail, it does not recover it. Real originals beat
it outright.

> **Measured 2026-08-23, and it is worse than "still not taken".** 37 of the
> 180 photographs are 502 px on the short edge, below the 512 px floor, and
> `ingest` refuses them outright — 21% of the library cannot produce a
> catalogue image at all. Restoration cannot rescue them; `ingest` rejects
> them before it would ever run. Full census in **§F**.

---

## F. Resolution census — 2026-08-23

Measured across all 180 photographs in the library, against the floors in
`config.THRESHOLDS`.

| Band | Count | What it means |
|---|---|---|
| **< 512 px short edge** | **37** | **Rejected outright.** `ingest` raises; no render is possible |
| 512–1023 px | 57 | Runs, warns. Restoration helps; it does not recover detail |
| ≥ 1024 px | 86 | Clean |

All 37 rejects are **502 px**, all in the bangles family, and almost all from a
single WhatsApp batch (`IMG-20200115-WA00xx`). That is 21% of the library that
cannot produce a catalogue image at all — not "would look better with
originals", but *cannot run*.

This is what moves §D from a nice-to-have to item 2 on the board. The
restoration layer cannot help here either: it infers plausible micro-detail, it
does not recover discarded information, and `ingest` refuses these before it
would ever be reached.

Worth knowing when triaging: one of the photographs that *does* clear the bar
comfortably is 3024×4032 — a genuine original that reached the set somehow. So
the originals do exist, at least for some pieces.

---

## G. Adding and replacing photographs

The library is not a one-shot import — new photographs arrive, and existing
ones get replaced when a better copy of the same piece turns up. All of this is
on `python -m imgaug.library`.

**More photographs arrive.** Drop them anywhere under `Business 1 Photos/` and
re-import. Content addressing means only the new ones are added; existing
entries and every decision made against them are untouched.

```powershell
.venv\Scripts\python.exe -m imgaug.library --import
```

**Duplicates.** Two kinds, and they need different handling.

*Byte-identical* copies never enter the library twice — the import keys on
content, which is how 181 files became 180 photographs on the first run.

*Near*-duplicates — two frames of the same piece, a crop, a re-save at a
different quality — have different bytes and the same picture, so a hash
cannot see them. `--near-duplicates` groups them with a perceptual hash
(dHash, which survives a WhatsApp re-encode better than an average hash
because a re-encode moves absolute brightness far more than it moves local
gradients).

```powershell
.venv\Scripts\python.exe -m imgaug.library --near-duplicates      # distance 6
.venv\Scripts\python.exe -m imgaug.library --near-duplicates 10   # looser
```

**It reports and never merges.** Which of two frames of one bangle set is the
keeper is a judgement about the photograph, not about the file, and getting it
wrong silently deletes the better shot. Reject the loser with a reason instead
— the file stays on disk either way.

**Replacing a photograph with a better copy.** This is the one that matters for
the 37 rejects in §F: the 502px WhatsApp copy is unusable, the original off the
phone is not, and it is the same piece. Importing the original fresh gives it a
new identity and loses whatever category, slug or status was already recorded.

```powershell
.venv\Scripts\python.exe -m imgaug.library --replace <sha8...> "path\to\original.jpg"
```

The entry keeps its identity and its decisions; the old file is kept beside it
as `.superseded`, because a swap made against the wrong entry is otherwise
unrecoverable.

**When files move or vanish.** `--reconcile` reports the three ways the index
and the disk can disagree — indexed files that are gone, gone files that carry
a decision, and files in `incoming/` that nothing indexes. `--prune` drops the
dead entries but **keeps any that carry a decision**, because an approval or a
rejection is work someone did; `--prune-decided` drops those too, deliberately.

---

## H. Triage — and why nothing is auto-flagged

`python -m imgaug.triage --sheet` writes `library/contact-sheet.html`: all 180
photographs on one page, grouped by family, at 400px — big enough to spot a
burned-in price or a face. Click a hash to copy it, then reject with a reason.
The page is fully self-contained and makes no network request, because it
carries thumbnails of the photographs that must never be published and a page
referencing them by path would leak them the moment it was shared.

**It flags resolution and nothing else.** That is deliberate, and the reason is
worth recording so nobody spends the afternoon I spent.

Three watermark detectors were built and all three thrown away:

1. *Text-shaped structure* — runs of small, high-contrast, similar-height blobs
   on a common baseline. Flagged **131 of 180**. Kundan stones, beadwork and
   pom-poms are exactly that, so "looks like type" describes most of the
   library.
2. *The badge the text sits on* — a solid near-uniform rectangle laid over the
   photograph, on the theory that a camera does not produce flat slabs. Down to
   26 of 180, but checking by eye showed the hits were plain red cloth and bare
   walls, which are also flat.
3. *Inset badges only*, requiring a brightness step at the border, since cloth
   runs off the frame edge and a badge does not. This lost the clearest true
   positive — a price badge that happened to sit against the edge — while
   keeping three false ones.

Each was plausible; none was usable. The signal is **semantic** — it is a
price, in a language, meaning this is someone else's listing — and every proxy
for it is a property these photographs already have in abundance. Doing it
properly needs OCR, and there is none in either environment.

A screen that is wrong in both directions is worse than no screen: it gets
trusted for a week and ignored afterwards, including on the ones that matter.

Faces are the same answer for a stronger reason. There is no face model here
— no cv2, no mediapipe, no facenet — and the obvious substitute is worse than
nothing on this particular set, because skin-tone area cannot separate a
customer's face from the wrist that is wearing the bangles, which is what most
of these photographs are *of*.

If this becomes worth automating, the honest route is OCR (`--find "Item No"`)
rather than another geometric heuristic.

---

## E. NEXT UP — operator UI with a review-and-file workflow

**Status: specified, not started. Do not begin without reading §E.3.**

A localhost UI where the operator picks an unprocessed photo, chooses what to
do to it, reviews the result, retries until happy, and files the winner into
the catalogue.

This supersedes the current `ui.py`, which can already select a source, run a
graph and show every intermediate. What it cannot do is the part that makes it
a *tool* rather than a demo: retry, compare, choose, and file.

### E.1 Requirements as given

1. Categorise the image folder structure properly.
2. Add a folder for unprocessed images.
3. Operator selects an unprocessed image, then picks operations — background
   removal, colour augmentation, mock on a model, add background, etc.
4. If the operator dislikes a result, they can retry or ask for more results.
5. On submit, the chosen image is filed into its category folder, and every
   image gets a dedicated folder holding all of its augmented results.

### E.2 Proposed layout

Reconciling (1), (2) and (5). Category slugs are taken from the storefront's
`CATEGORIES` in `src/types/product.ts` so the handoff is a copy, not a
translation — the storefront has already reorganised its photos into
`public/products/<category>/<slug>/`, and matching that shape means filing is
a file move.

```
library/
  incoming/                          ← (2) unprocessed. Originals, immutable.
  rejected/                          ← triaged out, with a reason in the index
  approved/
    <category>/                      ← (1) e.g. bridal-chooda, toran, kada
      <product-slug>/                ← (5) one folder per product
        source.jpg                   ← copy of the original
        selected/                    ← what the operator chose. Ships.
          square.jpg
          portrait_4x5.jpg
          colourway-<name>.jpg
        candidates/                  ← (4) everything generated, kept
          run-01/ run-02/ ...
        manifest.json                ← provenance for the selected set
  index.json                         ← status of every image in the library
```

### E.3 Refinements — mine, not yours. Reject freely.

**R1 — "Retry / more results" needs a source of variation, and today there
isn't one.** The pipeline is deterministic by design: procedural backdrops are
seeded from the job id, and relight solves to a fixed answer. Pressing retry
right now returns a byte-identical image. Before (4) means anything, decide
what varies:

- backdrop preset and seed (cheapest, biggest visible change)
- placement — margin, scale, and for decor the hang height
- shadow softness and opacity
- relight strength, within whatever the ΔE budget allows

Suggest the UI generate a **variation set of 3–4 at once** rather than one at
a time, so the operator compares rather than iterates blind.

**R2 — never re-matte on retry.** Matting is the only billable call. A retry
that changes the backdrop must reuse the cached alpha. `JobConfig.reuse_alpha`
already exists and is currently unused — wire it up, key the cache on a hash
of the source bytes, and a variation set of four should cost exactly one GPU
call, not four.

**R3 — never move the originals.** Requirement (2) reads as "move files
between folders as they progress". Moving is destructive and loses provenance
the moment anything goes wrong. Keep `incoming/` immutable, copy on approve,
and track status in `index.json`. The folders stay meaningful; the originals
stay safe.

**R4 — "mock on a model" is not available and the UI must say so, not hide
it.** For bangles this is M2b: forearm landmarks, per-bangle occlusion, stack
fitting — gated on a wrist plate library that does not exist. For apparel it
is Business 2, paused. Show the option disabled with the reason on hover.
A silently missing option gets asked about repeatedly; a disabled one with a
reason answers itself.

**R5 — present operations as a pipeline, not a checklist.** The order is
fixed (restore → matte → background → relight → composite → colourways) and
some entries depend on others — colour augmentation needs a matte. An
unordered set of checkboxes invites invalid combinations. Show the spine with
toggles on the optional stages.

**R6 — provenance must travel with the file.** Colourways are previews, not
photographs of stock (see `recolour.py`). When a colourway is filed, its
`is_preview: true` and `derived_from` must land in the product's
`manifest.json`. Losing that flag at the filing step is exactly where it
matters most — it is the moment the image stops being a working file and
starts being something a customer might see.

**R7 — one-way handoff to the storefront.** Filing should write into
`library/approved/`, and a separate explicit sync step copies into the
storefront repo. Do not have the UI write directly into `jwelery-business/` —
a half-finished experiment should never be able to reach a deploy.

**R8 — the index is the state, the folders are the view.** `index.json` (or
SQLite if it grows) holds: source hash, status, category, slug, chosen run,
gate results, timestamps. Rebuildable from the folders if lost, but it is what
makes "show me everything still unprocessed" a query rather than a directory
walk.

### E.5 Progress — 2026-08-23

Built on branch `fr-2.5-manual-mask-correction`:

- [x] **E.1(1) and E.1(2) — the library structure**, in `library.py`.
      `library/incoming/` holds every source photograph, flat and immutable;
      `library/approved/<category>/<slug>/` is the filing destination, using
      the storefront's own category slugs so filing is a move rather than a
      translation. `check_categories()` re-reads the storefront's
      `product.ts` and reports drift — they currently agree.
- [x] **E.1(5) — one folder per product**, holding `source.*`, `selected/`,
      `candidates/run-NN/` and `manifest.json`.
- [x] **R3 — originals are never moved.** Import copies; `Business 1 Photos/`
      stays untouched as the archive. Rejection is a status plus a mandatory
      reason in the index, not a folder move, so there is no `rejected/`
      directory. An empty folder nothing writes to would be worse than none.
- [x] **R6 — provenance survives filing.** `is_preview` and `derived_from`
      are written verbatim into the product's `manifest.json`, with a test.
- [x] **R8 — the index is the state.** `index.json`, written atomically;
      "everything still unprocessed" is a query.
- [x] **R2 — matte reuse**, already delivered with FR-2.5. Retry costs one
      GPU call, not one per variation.
- [x] **FR-2.5 mask correction**, and the Gradio UI made readable — labels
      were rendering as filled purple badges over a dark page, which made the
      chrome louder than the photographs.

Two things the import turned up:

- **Six photographs were unreachable.** The source walker only descended into
  the three known family folders, so the six sitting loose at the top of
  `Business 1 Photos/` could not be selected in the CLI or the UI at all.
  They are in the library now, with no family set, and the UI lists them
  under `(unfiled)`.
- **181 files are 180 photographs.** `Bangles/WhatsApp Image 2026-08-16 at
  13.55.32 (2).jpeg` and `Bangles/WhatsApp Image 2026-08-16 at 14.00.17.jpeg`
  are byte-identical. Content addressing collapsed them; a filename-keyed
  index would have carried the duplicate forever.

`library/` is gitignored, for exactly the reason `Business 1 Photos/` is — it
holds copies of the same photographs, watermarked and identifiable ones
included. `index.json` is excluded with it, because the rejection reasons will
eventually say *why* a photograph was rejected.

- [x] **R1 — a source of variation** (`variations.py`, `candidates.py`).
      The knobs that were hardcoded in `_place` and `compose` — margin, hang
      height, centre, shadow opacity and blur — now come from a `Variation`,
      with backdrop preset and seed alongside them. **Every default reproduces
      the previous constant exactly**, verified two ways: a test asserting an
      absent variation composites byte-identically to an explicit default, and
      a full pipeline run whose gates came back at 1.545 / 0.5957 / 0.9366,
      unchanged.

      Relight strength is deliberately *not* variable. It already solves for
      itself against the ΔE budget, and letting a variation override that
      would let the operator pick a render that fails NFR-Q2 because it looked
      nicer. The budget is not a preference.

      `candidates.generate()` renders a set of 4. Measured on `local_cpu` with
      a 3024×4032 source: **124.8 s for the first, then 59–65 s each** — the
      difference is the matte, paid once. The four came back at ΔE 1.211, 1.20,
      2.261 and 1.146, which is the evidence they are genuinely different
      renders rather than the same image four times.

      A source the pipeline refuses outright stops the set after the first
      attempt, because it will fail identically for every variation — that is a
      property of the photograph, not the backdrop.

### Still to build for §E

- [ ] ~~**R1 — a source of variation.**~~ Done, above. Former note kept for
      the record: Still the blocker for "retry / more
      results": the pipeline is deterministic, so retry returns a
      byte-identical image today. The knobs exist but are hardcoded —
      `_place()` has `margin=0.10` and `cy=0.5` for flat-lay, `target_h=0.62`
      and `cy=0.34` for decor; `compose()` has shadow `opacity` 0.30/0.38 and
      a blur of `0.018 * min(w,h)`; `backgrounds.render()` already takes a
      seed. Lifting those into a `Variation` that rides on `ctx.extra`, with
      defaults identical to today's constants, is the next piece.
- [x] **The operator UI** (`operator_ui.py`, the "Operator" tab). Pick from
      the queue, generate a set, compare against a gate table, choose one,
      name it, file it into a category — or reject it with a reason. Verified
      end to end: filing copied the renders into
      `approved/<category>/<slug>/selected/`, wrote provenance to
      `manifest.json`, dropped the queue from 180 to 179, and left the
      original in `incoming/` untouched.

      The queue labels carry the resolution, so the 37 photographs that cannot
      render are marked `[TOO SMALL 502px]` *before* the operator waits four
      minutes to find out. Selecting one explains why, and that restoration
      cannot help.

      **R5** — operations are the spine with switches on the optional stages,
      not a checklist that would invite invalid combinations. **R4** — "Mock on
      a model" and "Diffusion backdrop" are visible, disabled, and say why.
      **R7** — filing writes only into `library/approved/`; nothing reaches
      the storefront.
- [ ] **R4** — show "mock on a model" disabled with its reason, not hidden.
- [ ] **R7** — `sync.py`, the separate explicit copy into the storefront.

### E.4 Scope note

This is a bigger piece than any single stage built so far, and it depends on
`modal setup` having been done — a review-and-retry loop at 90–170s an image
on the CPU backend is not usable. Sequence it after the Modal deployment, and
after `restore` has been run at least once (§B pending).

> **Partly overtaken, 2026-08-23.** `restore` has now run. And the matte cache
> changes the arithmetic the rest of this note rests on: the 90–170s was
> almost entirely the matting call, which is now paid once per photograph
> rather than once per run. Measured on `local_cpu`, a second pass over the
> same photograph is **13.5s**, and a variation set that only changes backdrop,
> placement or relight does not re-matte at all. A review-and-retry loop at
> 13.5s an iteration is usable. Modal is still needed for the *first* matte of
> each photograph, so it remains the blocker for a batch run over 180 — but it
> is no longer a blocker for building and using the loop itself.
