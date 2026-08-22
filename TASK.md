# TASK — state of play

Working log for picking this up in a fresh conversation. Last updated
**2026-08-22**.

Two separate projects live under `Business 1/`. Both are covered here because
they share a subject and got worked on together.

| Project | Path | Repo |
|---|---|---|
| Jewellery storefront | `Business 1/jwelery-business/` | `github.com/Parthesh10/jwelery-business` |
| Image augmentation pipeline | `Business 1/Image Augmentation/` | `github.com/Parthesh10/product-image-augmentation` |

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
- [ ] 2 commits are local-only; the rest were pushed by something on the
      machine that is not me (see §C)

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
- [x] **Procedural backdrop library** (`backgrounds.py`) — 9 presets, linear
      light, deterministic
- [x] **CIEDE2000 colour gate** (`color.py`) — agrees with scikit-image to
      1e-14 over 20k random pairs; `tests/test_color.py`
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

### Pending — pipeline

- [ ] **`modal setup` + `modal deploy modal_app.py`.** Blocking everything
      cloud. I cannot run the OAuth flow. Until then only `--backend
      local_cpu` works, at 90–170 s an image instead of ~20 s.
- [ ] **The restoration layer has never run.** Written and wired, imports
      clean, but Real-ESRGAN has not executed once — neither on Modal (no
      account) nor on CPU (would take many minutes a frame). The RRDBNet
      definition loading the official `params_ema` checkpoint strictly is the
      specific thing to verify first. Run:
      `python -m imgaug.cli --path <file> --restore always --backend local_cpu`
- [x] ~~Colourways through the full pipeline~~ — verified. 9 stages, all
      gates pass, 8 previews written. See the table above.
- [ ] Gradio UI has not been launched once
- [ ] M2b bangle stack fitting — forearm landmarks, per-bangle occlusion,
      stack ordering. Gated on a wrist plate library that does not exist
- [ ] FR-2.5 manual mask correction — named in M1 as "the escape hatch that
      makes the pipeline usable in production"
- [ ] Diffusion backgrounds — `DiffusionBackground` is the seam, raises today
- [ ] Batch the whole catalogue and wire outputs into the storefront

### Known-wrong docs

`README.md` and `docs/09-roadmap.md` said Business 1 "runs entirely on the
current GTX 1650". It does not — see `docs/11-implementation.md` §11.1. The
README has been corrected; **doc 09 has not been.**

- [ ] Update `docs/09-roadmap.md` to merge Step 2 into Step 1
- [ ] Docs 05, 06, 07, 08 were never written

---

## C. Repo state

### `product-image-augmentation`

- [ ] **`git init`, first commit, push to
      `git@github.com:Parthesh10/product-image-augmentation.git`** — not done
      yet at time of writing
- **`Business 1 Photos/` is gitignored on purpose.** 181 files, and among them
  ~20 carrying another vendor's watermarks and 6 showing customers' faces.
  Pushing those to GitHub is worse than putting them on the site. Decide
  deliberately before changing this.

### `jwelery-business`

Something on this machine pushes after commits — the reflog shows two
`update by push` entries I did not run, and no git hook or Claude hook exists
in the repo. Probably a VS Code Sync. Worth knowing, because it means commits
reach GitHub without an explicit push.

---

## D. The one free win, still not taken

Every source photo is a WhatsApp copy: median short edge 964 px, EXIF
stripped, JPEG artifacts on every edge. The originals on the phone are
3000–4000 px.

**Send them as Document, not Photo.** Zero cost, and every stage of both
projects inherits the difference. The restoration layer exists to make the
best of copies — it infers detail, it does not recover it. Real originals beat
it outright.
