# 07 — Data Model

What is on disk, what each file is authoritative for, and which of those
records a person is allowed to lose.

Written 2026-08-23, after the library, the alpha cache and the operator loop
were built. Unlike docs 05, 06 and 08 — which describe work not yet done —
everything here describes shipped code, and every path in it exists.

---

## 7.1 The four stores

The project keeps four separate things on disk, and confusing them is the
mistake worth designing against. They differ in how bad it is to lose them.

| Store | Path | Losing it costs | Tracked in git |
|---|---|---|---|
| **Archive** | `Business 1 Photos/` | The photographs. Irreplaceable | No — see §7.6 |
| **Library** | `library/` | Every decision about them | No — same reasoning |
| **Cache** | `~/.cache/imgaug/` | Money and time, not information | No |
| **Scratch** | `work/`, `output/` | Nothing | No |

`work/` and `output/` are regenerable by definition — every file in them is a
pure function of a source photograph and a job config. The archive and the
library are not, and the difference in how carefully each is treated follows
from that and nothing else.

---

## 7.2 `library/` — the working set

```
library/
  incoming/                      flat, immutable. One copy of every photograph
  approved/
    <category>/                  storefront slugs, not ours
      <product-slug>/
        source.<ext>             a copy of the original, never a move
        selected/                what the operator chose. This is what ships
        manifest.json            provenance for the selected set
  candidates/
    <sha8>/run-01/ run-02/ ...   everything generated, kept
  sync-outbox/                   staged for the storefront (§7.5)
  index.json                     the status of every photograph
  contact-sheet.html             generated; regenerable
```

**`incoming/` is flat.** The obvious alternative — mirroring the three family
folders — makes the family a property of a location, so correcting a wrong
guess means moving a file. It is a field in `index.json` instead.

**There is no `rejected/`.** A rejected photograph does not move. Moving it is
exactly the case where provenance is lost and hardest to recover, and rejection
is a status plus a reason, not a location.

**Filenames are `<sha8>-<slug><ext>`.** The hash prefix makes the file
self-identifying if the index is ever lost, and makes two photographs with the
same original name impossible to confuse.

---

## 7.3 `index.json` — the state

The folders are a view; this is the state (§E.3 R8). It is written atomically
via a `.tmp` file and `os.replace`, because a half-written index means
rebuilding every decision by hand.

```json
{
  "version": 1,
  "updated_at": 1755900000.0,
  "photos": {
    "<sha256>": {
      "sha": "<sha256>",
      "filename": "022d5a5d-img-20200115-wa0050-jpg.jpeg",
      "family": "bangles",
      "status": "new | approved | rejected",
      "category": "bridal-chooda",
      "slug": "peach-rose-latkan-chooda",
      "reason": "another vendor's Item No. watermark",
      "chosen_run": "run-02",
      "gates": {},
      "imported_at": 1755899000.0,
      "decided_at": 1755899500.0
    }
  }
}
```

**Keyed on the sha256 of the file's bytes.** Not the filename, and not a
generated id. Two copies of one photograph under different names are one
entry; editing a photograph makes it a different one. Both are the behaviour
you want, and neither falls out of a path-based key — it is what collapsed the
181 source files into 180 photographs on the first import.

`family` may be `null`. Six photographs sit loose at the top of the archive
with no folder to infer it from, and inventing one would be worse than leaving
it blank.

`reason` is mandatory on rejection. Six months on, "rejected" with no reason is
indistinguishable from "not got to yet".

### Rebuilding it

The index is *rebuildable but not free*: `incoming/` gives you every
photograph and its hash, and `approved/` gives you every filing, but the
rejections and their reasons exist nowhere else. That asymmetry is why
`--prune` keeps entries that carry a decision unless told `--prune-decided`.

---

## 7.4 `manifest.json` — provenance that ships

Written into each product folder when the operator files a render.

```json
{
  "sha": "<sha256 of the source photograph>",
  "source_filename": "0615239c-img-20191201-201314-jpg.jpeg",
  "category": "silk-thread-bangles",
  "slug": "peach-rose-latkan-chooda",
  "run": "run-02",
  "selected": ["...--square.jpg"],
  "filed_at": 1755899500.0,
  "is_preview": false,
  "derived_from": "library/candidates/0615239c/run-02"
}
```

`is_preview` is the field that matters (§E.3 R6). A colourway render is a
**preview, not a photograph of stock** — the piece is wound to order in that
shade, and no such object exists yet. Filing is the moment an image stops
being a working file and starts being something a customer might see, which
makes it exactly the wrong place to drop the flag. `library.approve()` writes
whatever provenance it is given verbatim, and the storefront is expected to
label anything carrying `is_preview: true`.

---

## 7.5 `sync-outbox/` and `groups-proposal.json`

The one-way handoff (§E.3 R7). Nothing in this repository writes into
`jwelery-business/`.

```
library/sync-outbox/<category>/<slug>/NN.jpg
library/groups-proposal.json
```

The proposal carries the fields the storefront's `process-images.mjs` needs
and leaves the ones only a person can write — description, occasions, work
types, colour names, product code — **empty**, with `available: false`. An
invented description reads plausibly and therefore ships; a blank one gets
filled in.

Image base names are predicted rather than assigned, by reimplementing the
storefront's `slugify` and `shortHash` in Python. That duplication is
cross-checked against node in `tests/test_sync.py`; if the JavaScript changes,
that test is where it surfaces, rather than in a `groups.json` entry pointing
at images the encoder never produced.

---

## 7.6 What is not in git, and why

`Business 1 Photos/` and `library/` are both gitignored, for one reason:
roughly 20 of the photographs carry another vendor's watermark and 6 show
customers with recognisable faces. Pushing those to a public repository is
worse than putting them on the storefront, because a deploy can be rolled back
and a git history cannot.

`library/index.json` is excluded with them. It names every file, and the
rejection reasons will eventually record *why* a photograph was rejected —
which, for the six showing customers, is precisely the sentence that should
not be public.

Changing either is a deliberate decision to take after triage, not a
convenience.

---

## 7.7 `~/.cache/imgaug/` — derived, and worth keeping anyway

```
~/.cache/imgaug/
  RealESRGAN_x4plus.pth              67,040,989 bytes, digest-verified
  alpha/<key>.png                    model output
  alpha/<key>.corrected.png          a human's correction. Always wins
```

The alpha key is `sha256(source pixels | backend | infer_size)[:32]`. Backend
and inference size are in it because a `local_cpu` matte and a Modal one are
not interchangeable artifacts, and silently substituting one for the other
would make any backend comparison meaningless.

**A corrected matte is never overwritten by a later automatic run.** It is the
one thing in this directory that is not derived — a person looked at it — and
a re-run that quietly discarded it would stay invisible until the bad edge
reached an export.

Deleting the cache costs one GPU call per photograph and no information.
Deleting `*.corrected.png` costs the hand-correction work, and nothing else
holds it.

---

## 7.8 `work/<job-id>/` — every intermediate

```
work/<job-id>/
  01-ingest-source.png
  02-ingest-meta.json
  03-restore-x4-<w>x<h>.png
  04-matte-alpha-raw.png
  05-matte-product-decontaminated.png
  06-background-<preset>.png
  07-relight-lit-<material>.png
  08-composite-alpha-refined.png
  09-composite-result.png
  manifest.json
```

Numbered by write order, so the sequence reads as the pipeline ran (FR-9).
Kept because the debugging reality is that a composite failure is almost never
in the composite — it is a bad alpha three stages earlier, and the difference
between "the output looks wrong" and "the matte lost the latkans" is being
able to open stage 4.

Job ids are unique per run, so `work/` grows without bound. It is scratch:
delete it whenever.
