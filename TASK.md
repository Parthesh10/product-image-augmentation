# TASK — state of play

Working log for picking this up in a fresh conversation, written so that
conversation needs none of this one's context. Last updated **2026-08-23**.

Two separate projects live under `Business 1/`. Both are covered here because
they share a subject and got worked on together.

| Project | Path | Repo |
|---|---|---|
| Jewellery storefront | `Business 1/jwelery-business/` | `github.com/Parthesh10/jwelery-business` |
| Image augmentation pipeline | `Business 1/Image Augmentation/` | `github.com/Parthesh10/product-image-augmentation` |

---

## 0. Read this first

**The operator UI may still be running** at `http://127.0.0.1:7860`
(`.venv\Scripts\python.exe -m imgaug.ui`, launched from a PowerShell window).
Check before starting a second copy — two Gradio instances fighting over the
library index is not a state anyone wants to debug.

**There are uncommitted local changes, and they are not mine.** `config.py`
and `library.py` carry an in-progress feature — an "archive at source"
mechanism — written directly in the IDE, not by me, this session. See §7 for
the full account. Decide what to do with them (commit, keep editing, or ask a
fresh session to finish them) before touching either file. `git diff` shows
the current state.

**The library has moved during this session, by hand.** Independently of
anything built here, 87 photographs were sorted into a new
`Business 1 Photos/Archive low quality/` folder and the 6 previously-loose
photographs were filed into their proper family folders. The counts in §6 and
§8 below reflect the library **as measured earlier in this session, before
that sort** (180 photographs, 37 unrenderable) — they are the numbers that
motivated the sort, not a description of the library as it stands now. Run
`python -m imgaug.library --status` for the current true count; it was **94**
active photographs the last time it was checked, and may have moved again.

**Everything below this point that is marked done has been committed and
pushed**, except where a section says otherwise. Branch
`fr-2.5-manual-mask-correction` on `product-image-augmentation`, 13 commits
ahead of `main`, all pushed to `origin`. Nothing has been merged to `main`.
`jwelery-business` has not been touched by me at all this session — see §5.

---

## 1. PRIORITY BOARD

**P0** blocks something else. **P1** is next. **P2** is real but waits on a
dependency. **P3** is worth doing and blocks nothing. The *Owner* column
matters as much as the priority: several of these cannot be done by anyone
but you, and pretending otherwise is how they stay open for months.

| # | Pri | Task | Owner | Note |
|---|---|---|---|---|
| 1 | **P0** | `modal setup` + `modal deploy modal_app.py` | **You** — OAuth, cannot be run by an agent | Blocks a batch run over the full library. Does **not** block the operator loop any more — see §9 |
| 2 | **P0** | Decide what to do with the uncommitted `IGNORED_SOURCE_DIRS` / `drop_ignored()` changes | **You** | §7. Written by you, not committed. `git diff` to review |
| 3 | **P1** | Triage what remains after the archive sort | **You** | The contact sheet (§10) and the archive-folder mechanism (§7) are both built; the judgement calls are still yours |
| 4 | **P1** | Choose the brand name | **You** | Storefront launch. `site.ts` still reads `'Brand Name TBD'`. Three places change together — see §5 |
| 5 | **P2** | M2b bangle stacks — forearm landmarks, occlusion, stack order | Me, next session | Gated on a wrist plate library that does not exist. Largest family (~122 of 180 pre-sort) |
| 6 | **P2** | Batch the whole library and wire outputs into the storefront | Me, next session | Depends on 1 and 3 |
| 7 | **P2** | Diffusion backgrounds for the decor line | Me, next session | `DiffusionBackground` is the seam and raises today |
| 8 | **P3** | Docs 05, 06, 08 — never written | Me, next session | Nothing blocks on them. Links removed so nothing points at a missing file |
| 9 | **P3** | Redraw or merge ARCHITECTURE §2 / §2b if the spine and the operator layer ever start sharing types | Me, next session | Not yet needed — they still share none |

### Storefront, separately — read §5 before acting on any of these

| # | Pri | Task | Owner |
|---|---|---|---|
| S1 | **P1** | Fill `instagram`, `email`, shop address in `site.ts` | **You** |
| S2 | **P1** | Launch-blocking pages: bangle sizing / delivery, returns policy | Needs your policy first |
| S3 | **P2** | Rewrite the About page in the family's own words | **You** |

**Everything marked P0/P1 above that has "Me" as owner has already been done
this session** — see §9 for the full list. What is left in my lane is
genuinely blocked (M2b needs a plate library; the batch needs Modal auth and
your triage calls) or is P3 housekeeping. The fastest way to move this
project forward from here is the four items marked **You**.

---

## 2. Orientation — what actually exists right now

A fresh session should be able to read this section alone and know what to
run.

```powershell
cd "e:\Claude Workspace\Business 1\Image Augmentation"
$env:PYTHONPATH="src"

# The operator UI — pick a photo, generate candidates, compare, file or reject
.venv\Scripts\python.exe -m imgaug.ui
# -> http://127.0.0.1:7860 — three tabs: Operator, Correct a matte, Run one (advanced)

# The whole test suite — 9 files, 67 tests, about a minute
.venv\Scripts\python.exe tests\run_all.py

# Library status, and the maintenance commands (§7)
.venv\Scripts\python.exe -m imgaug.library --status

# The triage contact sheet (§10)
.venv\Scripts\python.exe -m imgaug.triage --sheet
```

Full command reference is in `README.md`. What follows here is the narrative
— why things are the way they are, and what is still open — not a repeat of
the README's usage instructions.

### What is built

- **The pipeline spine** (M0/M1/M2a): ingest → restore → matte → background →
  relight → composite → gates → export → colourways. Two graphs run
  (`flat_lay`, `decor`); `bangle_stack` (M2b) is an empty list, gated on a
  wrist plate library that does not exist.
- **The operator layer**, built this session on top of the spine: a photo
  library with an index of decisions (§6), a variation engine and candidate
  generator that renders a set of options on one matte (§9), a hand-correction
  editor for the ~1-in-10 mattes the model gets wrong, a one-way handoff into
  the storefront that never writes to it directly, and a triage contact sheet.
  See `ARCHITECTURE.md` §10 for the diagram and §2b for the types.
- **Two backends**: `local_cpu` (works today, no account, 90–170 s/image
  cold, ~14 s warm) and `modal` (needs `modal setup`, not yet run).

### What is not built

- **M2b bangle stacks.** The largest family. Needs forearm-axis placement,
  per-bangle occlusion and stack ordering.
- **`DiffusionBackground`.** A seam that raises. The 13 procedural presets
  are what exists.
- **Docs 05, 06, 08.** Never written. Not blocking anything — see §8.

---

## 3. Storefront — read-only, out of scope for this session

**I have not written to this repository at all this session**, on your
instruction ("ignore commits in jwellery business repo, i am manually working
on it"). This section is what I could see by reading `git log`, and nothing
more — I have not inspected the working tree in depth, and this section
should not be trusted the way §6–§10 can be.

The repo has moved substantially past what either project's docs say.
`jwelery-business/TASK.md` itself is dated 2026-08-22 and describes a state
several branches behind current `main`.

```
main (current)     fab326b  Merge pull request #1 from Parthesh10/premium-editorial-redesign
                   c3c4f1f  Update the docs for the shop flag, the owner and the carousels
                   211562c  Modernise the carousels
                   1e40d9b  Gate shop visits, name the owner, add a WhatsApp short-link seam
                   88fa488  Update the docs for the carousels, colours and photo layout
                   0b576aa  Put carousels on the catalogue and product pages
                   ... (the colour selector and category-filed photos from the
                        old catalogue-carousels-and-colours branch, merged)

premium-polish     65fffca  Move the content workflow into the README
  (6 ahead of      a24729c  Add a drop-folder route for adding products, and
   main, pushed)            map photos to colourways
                   f3838db  Rebuild the home page as chapters, and stop
                            repeating the same chooda
                   6683588  Correct the docs for the redesign
                   6c577ae  Stop rendering placeholder contact details, and
                            give the About page room
                   1f8416e  Polish the header, the WhatsApp button and the
                            product page
```

Worth noting: commit hashes for the early jewellery-migration work no longer
match what earlier sessions recorded (`ae98f72` etc.) — the history appears to
have been rewritten at some point (rebase, or a trailer strip like the one
done on the pipeline repo). Do not chase the old hashes; read current `git
log` instead.

`site.ts` as of `main`: `name: 'Brand Name TBD'`, `url:
'https://example.netlify.app'`, `CODE_PREFIX = 'XX'`, `instagram:
'https://instagram.com/'` (placeholder), `email: ''`. The brand name is still
undecided — item 4 on the board.

`premium-polish` already has "a drop-folder route for adding products, and
map photos to colourways" per its own commit message — this may overlap with
or supersede the `sync.py` handoff built on the pipeline side this session
(§9). **Read that commit before building anything that assumes the storefront
has no import mechanism of its own.**

**Recommendation for a fresh session:** open `jwelery-business/TASK.md` and
`jwelery-business/README.md` first, treat them as equally stale, and run `git
log --oneline -20` before believing either.

---

## 4. Pipeline — what shipped before this session

Kept short because it is stable and unlikely to need revisiting; full detail
in `docs/11-implementation.md`.

- **M0 Foundation** — stage registry, pipeline runner, artifact store, job
  manifest, hardware profiles (`pipeline.py`, `config.py`)
- **M1 Shared spine**, all nine stages
- **M2a** both graphs, gates pass
- **Modal backend** (`modal_app.py`) — BiRefNet fp32 on A10G. **Not
  authenticated** — `modal setup` has never been run (item 1 on the board)
- **`local_cpu` backend** — BiRefNet on CPU via a separate interpreter
  (`Boutique Business/.venv-birefnet`), no account needed
- **CIEDE2000 colour gate** — agrees with scikit-image to **1.9e-13** over
  20k random pairs (corrected this session; three documents previously said
  1e-14, which was never actually measured — see §9)
- **Budget-aware relighting** — solves its own strength against the ΔE
  budget rather than assuming a fixed one
- **Restoration** (`esrgan.py`) — Real-ESRGAN x4, tiled, Lab colour guard.
  Verified end to end this session (§9)
- **Colourway generation** (`recolour.py`) — 10 thread colours, an adaptive
  hue window protects gold/kundan/pearl

### Verified working (measured, not assumed)

| Test | Result |
|---|---|
| Flower set, flat_lay, ivory_studio | passes, ΔE2000 **1.70** |
| Shubh Labh hanging, decor, teak_doorway | passes, ΔE2000 **2.42** |
| Red chooda, 10 colourways | gold bands and kundan hold across all 10 |
| Red chooda, full pipeline + 8 colourways | passes, ΔE2000 **1.42** |
| CIEDE2000 conformance | passes; skimage agreement 1.9e-13 |
| Bangle, flat_lay + `--restore always` | passes, ΔE2000 **1.555**, 465 s |
| 4 new backdrops, end to end | all pass; relight backoff behaves as designed |

---

## 5. Repo state

### `product-image-augmentation` (this repo)

```
origin/main                        460e364  (current — main tracks the branch below)
fr-2.5-manual-mask-correction      460e364  (13 commits ahead of main; pushed,
                                             nothing merged to main)
```

Working tree at the start of this documentation pass had two files with
uncommitted changes not written by me — see §0 and §7.

`Business 1 Photos/` and `library/` are both gitignored. §6 has the reason.

### `jwelery-business`

Not touched this session. See §3. Whatever its actual `origin/main` /
local-branch relationship is, verify with `git status -sb` and `git log
--oneline --all -20` rather than trusting any hash recorded here — this
project's history has moved and possibly been rewritten since it was last
read closely.

---

## 6. The photo library

`library/` is the working set. Full schema in **`docs/07-data-model.md`** —
this section is the narrative, that document is the reference.

```
library/
  incoming/                      flat, immutable. One copy of every source
  approved/<category>/<slug>/    source.*, selected/, manifest.json
  candidates/<sha8>/run-NN/      everything generated, kept
  sync-outbox/                   staged for the storefront handoff (§9)
  index.json                     the state — status, family, category, reason
  contact-sheet.html             generated by triage.py, gitignored
```

**Why `incoming/` is flat, why there is no `rejected/` folder, why import
copies rather than moves** — all explained in the module docstring
(`src/imgaug/library.py`) and in doc 07 §7.2. Short version: the index is the
state (R8) and the folders are a view of it, so a wrong guess or a rejection
is a field to edit rather than a file to move, and originals are never
touched.

**Gitignored, on purpose.** Roughly 20 of the original 180 photographs
carried another vendor's watermark and 6 showed customers' faces (this is the
*pre-sort* count — see §0). Pushing copies of those to a public repository is
worse than putting them on the storefront, because a deploy rolls back and a
git history does not. `index.json` is excluded with the images, because
rejection reasons will eventually record *why* a photograph was rejected —
for the six showing customers, precisely the sentence that must not be
public.

**Content-addressed.** Every photograph is keyed on the sha256 of its bytes,
not its filename. Two copies under different names are one entry; editing a
photograph makes a different one. This is what collapsed 181 source files
into 180 unique photographs on the very first import (one exact
byte-duplicate pair in `Bangles/`), and it is what makes re-importing safe —
covered fully in §7.

---

## 7. Growing, archiving and reconciling the library

Everything in this section except the last subsection was built this
session and is committed. The last subsection — the archive-at-source
mechanism — was **built by you, directly, and is not committed.**

### What was built and is committed

```powershell
$env:PYTHONPATH="src"

.venv\Scripts\python.exe -m imgaug.library --import             # add new photos
.venv\Scripts\python.exe -m imgaug.library --near-duplicates    # report look-alikes
.venv\Scripts\python.exe -m imgaug.library --reconcile          # index vs disk
.venv\Scripts\python.exe -m imgaug.library --prune              # drop dead entries
.venv\Scripts\python.exe -m imgaug.library --replace <sha8> "path\to\original.jpg"
```

- **Re-import is idempotent and content-addressed.** Dropping new
  photographs anywhere under `Business 1 Photos/` and re-running `--import`
  adds only what is new; every existing decision is untouched. Pinned by
  `tests/test_sync.py::test_new_photographs_import_without_disturbing_decisions`.
- **Near-duplicates are reported, never merged.** Two frames of one piece, a
  crop, a re-save at another quality — different bytes, same picture, so
  content-addressing cannot see them. `--near-duplicates` groups them with a
  dHash (chosen over an average hash because it survives a WhatsApp
  re-encode, which moves absolute brightness far more than local gradients).
  Which of two frames is the keeper is a judgement about the photograph, not
  the file — getting it wrong by automating it would silently destroy the
  better shot.
- **`--replace` swaps in a better copy without losing decisions.** The path
  for a photograph that was rejected as too small once the original arrives
  off the phone: it keeps the entry's sha-derived identity and every decision
  recorded against it, rather than importing the original as a new,
  unrelated photograph. The superseded file is kept as `.superseded`.
- **`--reconcile` and `--prune`** report and clean up drift between the index
  and the disk. `--prune` keeps any entry carrying a decision unless told
  `--prune-decided`, because an approval or a rejection is work someone did.

### What you built, uncommitted: archive-at-source

`config.py` gained `IGNORED_SOURCE_DIRS: set[str] = {"Archive low quality"}`.
`library.py` gained `_is_ignored()`, `drop_ignored()`, and a `--drop-ignored`
CLI flag, plus `import_incoming()` now skips anything under an ignored
folder outright.

The mechanism: `Business 1 Photos/Archive low quality/` is a real folder now
holding 87 photographs (37 of them the pre-measured unrenderable ones, the
rest presumably judged by eye — via the contact sheet or otherwise). Anything
under it is invisible to `--import` going forward, and `--drop-ignored`
removes the library's existing copies and index rows for anything that
matches by content hash, wherever it was imported from. The originals are
never touched — `Business 1 Photos/` stays the archive of record either way.

**This is good, exactly the mechanism §G of the previous version of this
document was missing, and it is not mine to take credit for or to alter
without checking first.** Two things worth flagging for whoever picks this
up:

1. **It is uncommitted.** `git diff -- src/imgaug/config.py
   src/imgaug/library.py` shows the whole change. Decide whether to commit it
   as-is, keep iterating, or hand it to a fresh session to finish and test.
2. **A small drift was observed and not corrected.** At one snapshot during
   this session, the index held 94 entries but only 88 unique photographs
   existed on disk outside the archive folder — six index rows pointing at
   photographs that had since been moved into `Archive low quality/` after
   the last `--drop-ignored` run. `--reconcile` as currently written would
   **not** catch this (it only checks that an indexed file exists somewhere,
   not that it is not archived), so re-running `--drop-ignored` is the fix,
   not `--reconcile`. This may already be stale by the time it is read —
   re-check rather than trust the number.

---

## 8. Resolution — measured against `THRESHOLDS`, pre-sort

**These numbers describe the library as it stood earlier this session, before
the manual archive sort in §7.** They are the reason the sort happened, kept
here as the record of the measurement rather than as the current count.

| Band | Count (of 180) | Meaning |
|---|---|---|
| < 512 px short edge | 37 | Rejected outright by `ingest`. No render possible |
| 512–1023 px | 57 | Runs, with a warning. Restoration helps but does not recover discarded detail |
| ≥ 1024 px | 86 | Clean |

All 37 rejects were exactly 502 px, all in the bangles family, nearly all
from one WhatsApp batch (`IMG-20200115-WA00xx`). One photograph in the
library — 3024×4032 — is a genuine original, proving the originals exist for
at least some pieces.

**Getting the phone originals off as Document, not Photo, remains the single
highest-value action available and costs nothing.** It is item 3 on the
priority board (folded into the triage item, since the archive-at-source sort
in §7 has already absorbed most of it). Restoration cannot substitute for it: it infers plausible
detail, it does not recover what a WhatsApp re-encode discarded, and for the
37 below the floor `ingest` refuses the file before restoration would ever
run.

---

## 9. What was built this session, in order

Thirteen commits on `fr-2.5-manual-mask-correction`, all pushed. Grouped by
what they delivered rather than by commit, since several commits touched one
piece of work.

**Repo hygiene, first.** All prior history on this repo carried
`Co-Authored-By: Claude` trailers; the full 8-commit history was rewritten to
remove them (trees verified byte-identical before and after) and
force-pushed. Every commit since carries none.

**Checkpoint verification.** `WEIGHTS_SHA256` in `esrgan.py` was wrong and
nothing referenced it — both download paths fetched Real-ESRGAN weights
unverified. The genuine checkpoint (verified via two independent downloads,
byte-identical) loads into `build_rrdbnet()` strictly: 702 tensors, 0
missing, 0 unexpected. `fetch_weights()` now does the download and the
verification in one place for both backends, with atomic `.part`-file writes.

**Documentation corrections.** `docs/09-roadmap.md` and `docs/01-vision-and-scope.md`
both still said Business 1 "runs entirely on the current GTX 1650" — measured
false (doc 11 §11.1: BiRefNet OOMs at fp32, returns all-NaN at fp16 on
Turing). Both corrected; Step 2 merged into Step 1 in the roadmap since
matting is a prerequisite of first output, not a follow-on.

**FR-2.5 manual mask correction**, and the `alphacache` it rides on. One
brush, two colours (green adds, red erases), feathered strokes by default. The
cache keys mattes on source pixels + backend + infer size, and a
hand-corrected matte is never overwritten by a later automatic run. Measured:
88.5 s cold, 13.5 s warm, identical gate values either way.

**The photo library** (§6). All 181 source files imported (180 unique — one
byte-duplicate pair caught); the 6 previously-unreachable loose photographs
(the source walker only descended into three known folders) became reachable
for the first time.

**R1 — the variation engine and candidate generation** (§9 continued). The
literals hardcoded in `_place()` and `compose()` — margin, hang height,
centre, shadow opacity/blur — became a `Variation`, with backdrop preset and
seed alongside them. Every default reproduces the exact prior constant,
verified both by a byte-identical-composite test and by a full pipeline run
returning unchanged gate values. `candidates.generate()` renders a set on one
matte: 124.8 s for the first candidate, 59–65 s for each of the next three.

**The operator UI** (`operator_ui.py`). Pick from the queue → generate → compare
against a gate table → choose → name → file, or reject with a mandatory
reason. R4 (disabled options show their reason), R5 (spine with switches, not
a checklist) and R7 (writes only into `library/approved/`) landed with it.
Queue labels flag unrenderable photographs before a four-minute wait.

**`sync.py`** — the one-way handoff (R7). Reports unless `--apply`; even then
writes only inside `library/`. Predicts the storefront's `slugify`/`shortHash`
output for image base names, cross-checked against the real JavaScript (exact
agreement on 4 cases including spaces and uppercase extensions). Proposal
entries leave description/occasions/colours blank and `available: false`
rather than inventing plausible-sounding copy that would ship unreviewed.
**Note §3: `premium-polish` may have its own import mechanism now — check
before assuming this is still the only path in.**

**Triage** (§10). Three watermark detectors built and discarded — text
structure (131/180 false-positive rate), badge detection (26/180, still
wrong), inset-badge detection (lost the one confirmed true positive). The
signal is semantic and needs OCR, which is unavailable in either environment;
shipping a wrong screen was judged worse than shipping none. The contact
sheet — all photographs, grouped by family, self-contained HTML, resolution
marked — is what shipped instead.

**Backdrop library** — FR-3.2 requires 12 presets minimum; there were 9.
Four added (`walnut_table`, `banana_leaf`, `rose_quartz`, `mustard_cloth`),
each filling a register the first nine missed rather than adding another
cream. Two were retuned after being too dark on the first pass (dark costs
relight budget). All four verified end to end through the real gates.

**Test infrastructure.** `tests/run_all.py` — no prior single command ran
everything; 9 files now run as one, each still independently runnable.
**`scikit-image` cross-check made real** — it sat in `requirements.txt` as
"test-only" with nothing importing it, and the 1e-14 agreement figure had
been carried in a comment, unmeasured, since the day it was written. Actual
figure: 1.9e-13. Corrected everywhere it was claimed.

**`docs/07-data-model.md` written**, and 11 cross-references to the three
still-unwritten docs (05, 06, 08) converted from broken links to plain text.
**`ARCHITECTURE.md`** gained §10 (the operator layer, as a diagram) and §2b
(its types); §9's drift list updated to close four items and add one.

**`work/` housekeeping.** Reached 955 MB / 141 job directories in this
session alone — a candidate set of four writes four job directories per run.
`--clean-work [KEEP]` keeps the most recent (because "the last run looked
wrong" is exactly when you want the evidence still there) and defaults to
10.

**Test count: 67, across 9 files, ~61 seconds, one command.**

---

## 10. Triage

`python -m imgaug.triage --sheet` writes `library/contact-sheet.html`: every
photograph, grouped by family, at 400 px, self-contained (no network request
— it carries images that must never be published, and a page referencing
them by path would leak them the moment it was shared). Click a hash to copy
it, then:

```powershell
.venv\Scripts\python.exe -m imgaug.library --reject <sha8> "reason"
```

**It flags resolution and nothing else.** Full account of why no watermark or
face detector shipped is in §9 above and in `triage.py`'s module docstring —
short version: three watermark heuristics were tried, all were wrong in both
directions, and the signal is semantic (needs OCR, unavailable here). Faces
have no available model in either environment, and skin-tone area cannot
distinguish a customer's face from the wrist wearing the product.

If this becomes worth automating later, the honest route is OCR, not another
geometric heuristic — three were enough to prove the category doesn't work
here.

---

## 11. Known gaps, deliberately left open

- **M2b bangle stacks.** Forearm landmarks, per-bangle occlusion, stack
  ordering. This is the largest family (~122 of the pre-sort 180) and the
  most valuable thing left to build, but it needs a wrist plate library that
  does not exist — not a task to start without that dependency resolved.
- **`DiffusionBackground`.** Raises. 13 procedural presets cover the current
  need.
- **The `IGNORED_SOURCE_DIRS` mechanism (§7) is uncommitted** and has one
  observed drift case not yet reconciled. Highest-priority thing to close
  before doing anything else in the library.
- **Docs 05, 06, 08 remain unwritten.** Nothing currently depends on them.
- **The storefront (§3, §5) has moved past what is known here in detail.**
  Read its own `git log` before acting on anything this document says about
  it.
