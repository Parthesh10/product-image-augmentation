# 10 — Input Image Assessment

Assessment of the 28 sample photographs in [`Business 1 Photos/`](../Business%201%20Photos/),
reviewed 2026-08-21. This records what the real inputs look like and the corrections they
force on requirements written before any samples existed.

**Headline: four assumptions in the existing docs are wrong. One hard problem I flagged
turns out to be much smaller than expected, and two of the three product families need no
plate library at all — which makes them shippable a full milestone earlier than planned.**

---

## 10.1 What the products actually are

| Folder | Count | What it is | Worn on a body? |
|---|---|---|---|
| **Bangles** | 18 | Silk-thread-wrapped bangles with kundan/stone work, sold as matched **stacks** (chooda) | Yes — wrist / forearm |
| **Flower Jwelery** | 6 | Artificial rose and foam bridal sets — choker, necklace, earrings, maang tikka, haathphool, hair vine | Yes, but across **many** body parts at once |
| **Diwali Decor** | 4 | "Shubh Labh" door hangings and toran latkans, with pearl, gota and floral work | **No** — hung on a door frame or wall |

A business card visible in one frame reads *"Customize Silk Thread Bangles Jewelery,
Saree, Lehenga & Gift Packing"*, consistent with the two business lines already scoped.

---

## 10.2 Correction 1 — the material is diffuse, not specular

**This retires the hardest problem in the jewellery line.**

[FR-6J.5](02-functional-requirements.md) and the reflection teaching point in
[Architecture §2.5b](04-architecture.md) were written assuming gold and faceted
gemstones — surfaces that are almost entirely specular, where appearance *is* the
reflected environment, and where compositing into a new scene produces reflections
describing a room that is not there. I called it the hardest remaining problem.

**None of these products are that.** Silk thread is matte and fibrous. Foam and fabric
roses are fully diffuse. Gota, pearl beads and plastic-set kundan are mildly reflective
at most, and are small elements set into a diffuse field.

Consequences:

- The metal-reflection risk drops from **project-shaping to minor** across all three
  families. Luminance-domain relighting should be sufficient.
- FR-6J.5.3 (flag contradicting highlights) and FR-6J.5.5 (suppress studio reflections)
  drop from **M** to **S**, and return to **M** only if genuinely metallic products
  (real gold, faceted stones) are added later.
- A **material class** field is needed per product — `silk_thread`, `floral`, `beadwork`,
  `metal` — with relighting treatment selected from it rather than applied uniformly.

---

## 10.3 Correction 2 — only one of three families needs a body part

The jewellery line was designed around body-part plates: hand, wrist, neck, ear, finger.
That machinery is needed for **one** of the three families.

| Family | Needs a plate? | Treatment |
|---|---|---|
| Bangles | **Yes** | Hand/wrist plate, landmark fitting, per-bangle occlusion |
| Flower Jwelery | **No** (recommended) | Flat-lay on a styled surface, background replaced |
| Diwali Decor | **No** | Composited into a **doorway or wall scene** — architectural, not anatomical |

**This is the most consequential finding in the assessment.** Flat-lay products need only
ingest, matte, background, relight, composite, refine, export — every one of which is
already in **M1's shared spine**, and all of which run on the current GTX 1650.

They need no plate library, no landmark detection, no fitting, no occlusion logic. They
do not depend on M3 or M4. **M1 alone ships them.**

### Flower jewellery — why flat-lay

A single set is 6–8 components spanning head, ears, neck, hands and waist. It collides
directly with FR-6J.2.1 (show only the relevant body part) — one set cannot be rendered
on one body part.

Three options were possible: a component-per-image gallery, a flat-lay, or relaxing the
framing rule to a partial-model crop. **Flat-lay is recommended as the default.** These
are bought as sets, so showing the set intact communicates the product better than six
disconnected crops — and it is how they are already being photographed. Reserve
component-on-body renders for hero pieces later.

### Diwali decor — the deferred line is back

Door hangings are not worn. They need placement against a **door frame, wall, or
entrance** with appropriate scale and a cast shadow. This is the "home decor" category
from the original brief, marked deferred in [doc 01](01-vision-and-scope.md) — it is now
live, and it is a **third stage graph**, distinct from both apparel and body-worn
jewellery.

The good news: architectural placement is *easier* than anatomical placement. A door
frame is a plane, not a curved deformable surface. No landmarks, no occlusion by
anatomy, no per-piece warping — just scale, perspective, and a contact shadow.

---

## 10.4 Correction 3 — bangles are stacks, not single pieces

FR-6J assumes one product anchored at one landmark. **Almost no bangle sample is a single
bangle.** They are matched stacks of roughly 8–20 covering a span of forearm.

Fitting a stack requires:

- Placement along the **forearm axis**, not at a single wrist point
- Stack ordering, spacing, and the taper of the forearm along its length
- Occlusion resolved **per bangle** — each ring passes behind the arm independently
- Total stack width derived from bangle count and individual thickness

This is materially harder than the single-bangle case in FR-6J.3.4, and it is the
*default* case rather than an edge case. It is also now the **only** part of the plate /
landmark / occlusion machinery that Business 1 actually needs.

---

## 10.5 Correction 4 — input quality is the immediate blocker

| Metric | Result |
|---|---|
| Short edge below 1024 px | **20 of 28** |
| Short edge below 512 px | **3 of 28** — would be rejected outright by FR-1.5 |
| Median short edge | 964 px |
| Largest | 1600 × 1204 |
| EXIF present | **None** — fully stripped |
| Distinct aspect ratios | 11 |

Every file is named `WhatsApp Image …`, which explains all of it. **WhatsApp recompresses
photos to roughly 1600 px on the long edge with aggressive JPEG quality and strips all
metadata.** The originals on the phone are almost certainly 3000–4000 px.

**This is the highest-value fix available and it costs nothing:**

- In WhatsApp, send images as **Document**, not **Photo** — this transfers the original
  file uncompressed.
- Or bypass WhatsApp entirely: USB, Google Drive, or any transfer that does not re-encode.

Every downstream stage inherits input quality. Matting a 502 px bangle edge cannot recover
detail that compression destroyed, and upscaling to 2048 px (FR-7.1) from a compressed
964 px source amplifies JPEG artifacts into the product itself.

---

## 10.6 Shooting conditions observed

| Background seen | Segmentation difficulty |
|---|---|
| Newspaper with printed Hindi text | **Worst case** — high-contrast text adjacent to product edges |
| Bare concrete floor | Moderate — low contrast against dark products, visible texture |
| Dark grey / green fabric | **Best of what is there** — good separation, used for the flower sets |
| Bathroom washbasin | High — glossy white, specular highlights, drain hardware in frame |
| Spiral notebook cover (green, branded) | High — branded text and a saturated colour cast onto product edges |
| Plastic storage basket | Not a product shot — bulk inventory |

Lighting is uncontrolled indoor: mixed colour temperature, hard shadows in some frames,
flat and underexposed in others. One frame includes the business card. One shows bangles
worn on a hand with mehendi — useful evidence that on-hand shots are already part of the
workflow, and a candidate reference for the wrist plate.

### Recommended capture standard

Cheap changes, large downstream effect, in priority order:

1. **Transfer originals, not WhatsApp copies.** Zero cost, biggest single gain.
2. **One consistent background** — plain mid-grey or white cloth or card. Eliminates the
   newspaper, notebook and washbasin cases entirely and makes matting near-trivial.
3. **Diffuse window light**, product perpendicular to the light, no direct flash.
4. **One product per frame.** Bulk tray shots have their uses but are not pipeline input.
5. **Consistent orientation and camera distance**, so fitting sees a predictable scale.
6. **Record physical dimensions at capture** — bangle inner diameter and count per stack,
   hanging length for decor. FR-6J.3.3 blocks export without them, and retrofitting
   measurements across a catalogue is far more painful than noting them once.

---

## 10.7 Requirement changes arising

| # | Change | Affects |
|---|---|---|
| C-1 | Add a **material class** per product (`silk_thread`, `floral`, `beadwork`, `metal`); relighting treatment selected from it | FR-1.6, FR-6J.5 |
| C-2 | Downgrade FR-6J.5.3 and FR-6J.5.5 from **M** to **S** for diffuse material classes | FR-6J.5 |
| C-3 | Add a **flat-lay stage graph** — no plate, no landmarks, no occlusion; shared spine only | New graph variant |
| C-4 | Add a **decor stage graph** — architectural placement against a doorway or wall, with scale, perspective and cast shadow | New graph variant; revives the deferred decor line |
| C-5 | Add **bangle stack fitting** — placement along the forearm axis, per-bangle occlusion, stack ordering, spacing and taper | FR-6J.3, FR-6J.4 |
| C-6 | Add an **input quality gate** at ingest: warn on compression artifacts and short edge below 1024 px, naming the WhatsApp cause explicitly | FR-1.5 |
| C-7 | Extend product types beyond `bangle / necklace / earring / ring` to cover **sets** and **decor** | FR-1.6 |
| C-8 | Write **capture guidance** as an operator-facing document | New |

---

## 10.8 Sequencing consequence

The plan had M1 (shared spine) → M2 (jewellery line) → M3 (cloud) → M4 (plate library),
with nothing shippable until M2 completed and M4 supplied approved plates.

**Two of three families now ship at the end of M1.** Flower jewellery sets and Diwali
decor need only the shared spine plus a background — no plate library, no landmark
detection, no fitting, no occlusion. That is 10 of 28 samples, roughly a third of the
current catalogue, deliverable a full milestone earlier and entirely on the existing GPU.

Bangles — the largest family at 18 of 28 — still need the full plate and fitting
machinery, and now need **stack** fitting rather than single-piece fitting, which is
harder than what M2 was scoped for.

**Recommended revision:** split M2 into `M2a — flat-lay and decor` (fast, unblocks
shipping) and `M2b — bangle stack fitting` (harder, gated on the plate library). This
gets output onto the storefront while the harder problem is still being built.
