# ARCHITECTURE

Diagrams of what was actually built. `docs/04-architecture.md` is the design
written *before* any code existed and still describes intent; this describes
the shipped system, and where the two disagree this one is right.

> Diagrams are Mermaid. GitHub renders them inline — read this on
> `github.com/Parthesh10/product-image-augmentation`. In VS Code you need the
> Markdown Preview Mermaid extension.

---

## 1. System context

Where the work happens, and what crosses the network.

```mermaid
flowchart LR
    subgraph OP["Operator machine (profile: dev)"]
        direction TB
        CLI["cli.py<br/>batch runner"]
        UI["ui.py<br/>Gradio"]
        RUN["PipelineRunner"]
        STG["7 CPU stages<br/>numpy + PIL"]
        ART[("work/<br/>artifacts + manifest")]
        OUT[("output/<br/>JPEG exports")]
    end

    subgraph MODAL["Modal serverless (profile: cloud)"]
        direction TB
        MT["Matter<br/>BiRefNet fp32"]
        RS["Restorer<br/>Real-ESRGAN x4"]
        VOL[("Volume<br/>imgaug-weights")]
    end

    PHOTOS[/"Business 1 Photos/<br/>181 WhatsApp copies"/]

    PHOTOS --> CLI & UI
    CLI & UI --> RUN --> STG
    STG -- "PNG bytes over HTTPS" --> MT & RS
    MT & RS -- "alpha / restored PNG" --> STG
    MT & RS -.-> VOL
    STG --> ART & OUT

    classDef cloud fill:#1f3a93,stroke:#0d1f4d,color:#fff
    classDef local fill:#f6efe3,stroke:#7a2418,color:#3b0e0a
    class MT,RS,VOL cloud
    class CLI,UI,RUN,STG,ART,OUT local
```

**The load-bearing decision is how little crosses the boundary.** Only two
calls leave the machine, both stateless bytes-in/bytes-out. Everything else —
backdrop generation, relighting, shadow, compositing, gating, export,
colourways — is numpy and PIL running locally. That keeps the billable
surface tiny, and it means a network failure costs you a matte, not a job.

**Why there is no local GPU path.** The GTX 1650 has 4 GB. BiRefNet fp32 at
1024px exceeds it, and fp16 returns an all-NaN alpha because the Swin backbone
overflows — which fails *silently*, since NaN cast to `uint8` is a black mask
that reads as "found nothing". Turing has no usable bf16. Offering `dev` as a
matting target would only produce quiet garbage. `docs/11-implementation.md`
§11.1.

---

## 2. Class diagram

```mermaid
classDiagram
    direction TB

    class Context {
        +str job_id
        +Path source_path
        +JobConfig cfg
        +ArtifactStore store
        +JobManifest manifest
        +Image source
        +ndarray alpha
        +Image product
        +Image background
        +Image composited
        +ndarray composited_alpha
        +dict exports
        +dict extra
        +warn(msg)
    }

    class JobConfig {
        +Graph graph
        +MaterialClass material
        +str background
        +list presets
        +str profile
        +restore auto_or_bool
        +list colourways
        +bool reuse_alpha
        +Path alpha_override
    }

    class StageRegistry {
        -dict _stages
        +register(name) decorator
        +get(name) Stage
        +names() list
    }

    class PipelineRunner {
        +run(ctx, stage_names, on_progress) JobManifest
    }

    class ArtifactStore {
        +Path dir
        +list artifacts
        +image(stage, name, img)
        +mask(stage, name, alpha)
        +json(stage, name, data)
    }

    class JobManifest {
        +str job_id
        +str backend
        +list~StageRecord~ stages
        +list~GateResult~ gates
        +list warnings
        +list outputs
        +str status
        +passed() bool
        +write(path)
    }

    class MattingBackend {
        <<abstract>>
        +str name
        +matte(img)* ndarray
        +restore(img) Image
        +health() dict
    }
    class ModalBackend
    class LocalCpuBackend

    class ThreadProfile {
        +float hue
        +float chroma
        +float lightness
        +float spread
        +float coverage
    }

    MattingBackend <|-- ModalBackend
    MattingBackend <|-- LocalCpuBackend
    PipelineRunner --> StageRegistry : resolves names
    PipelineRunner --> Context : threads through stages
    Context *-- JobConfig
    Context *-- ArtifactStore
    Context *-- JobManifest
    JobManifest o-- GateResult
    JobManifest o-- StageRecord
    Context ..> MattingBackend : only matte/restore
    ThreadProfile <.. Context : colourways stage
```

**A stage is a function, not a class.** `Stage = Callable[[Context], Context]`.
There is no base class to subclass and no lifecycle to implement — a stage
reads what it needs off the context, adds what it produces, and returns it. A
graph is therefore a *list of strings*, which is what lets `graphs.py` be data
rather than code.

**Only `matte` and `restore` know a backend exists.** That is the entire
surface of the local/remote split, and it is why moving from Modal to anything
else is a class in `backends.py`, not a redesign.


### 2b. The operator layer's types

Section 2 is the pipeline spine. These are the types the layer above it moves
around — added 2026-08-23, and kept as a second diagram rather than folded into
the first because they have almost no overlap: the spine knows nothing about
any of them, and that is the point.

```mermaid
classDiagram
    direction LR

    class Photo {
        +str sha
        +str filename
        +str family
        +str status
        +str category
        +str slug
        +str reason
        +str chosen_run
        +float imported_at
        +float decided_at
        +path()
    }

    class Variation {
        +str name
        +str backdrop
        +int seed
        +float margin
        +float hang_height
        +float centre_x
        +float centre_y
        +float shadow_opacity
        +float shadow_blur
        +for_graph(graph) Variation
        +describe() str
    }

    class Candidate {
        +str run_id
        +Variation variation
        +list exports
        +bool passed
        +dict gates
        +list warnings
        +float seconds
        +str error
        +label() str
    }

    class Screened {
        +str sha
        +int width
        +int height
        +str status
        +short_edge() int
        +unrenderable() bool
    }

    Photo "1" --> "0..*" Candidate : generates
    Candidate --> Variation : rendered with
    Photo --> Screened : measured as
    Variation ..> JobConfig : overrides at render time
```

**`Photo` is the index row, not the file.** Its `sha` is the sha256 of the
file's bytes, which is why two copies of one photograph under different names
are one `Photo` and why editing a photograph makes a different one.

**`Variation` resolves before it is used.** `for_graph()` fills every `None`
from the graph's defaults, so the stages never carry `None` handling and a
resolved variation can be written into a manifest as the literal record of
what produced an image.

**`Candidate` carries its failures.** A render that missed its gates comes
back with the numbers, and one that could not run at all comes back with
`error` set. Neither is dropped: the operator decides whether a delta-E of 3.1
matters for this piece, and a silently missing candidate just looks like a bug.

---

## 3. The stage graph

```mermaid
flowchart TD
    A["ingest<br/><i>load, EXIF-orient, quality gate</i>"]
    B{"short edge<br/>&lt; 1400px?"}
    C["restore<br/><i>Real-ESRGAN x4 + Lab colour guard</i>"]
    D["matte<br/><i>BiRefNet → alpha, then decontaminate</i>"]
    E["background<br/><i>procedural backdrop</i>"]
    F["relight<br/><i>luminance only, budget-solved</i>"]
    G["composite<br/><i>place, shadow, refine edge</i>"]
    H["gates<br/><i>ΔE2000, framing, integrity</i>"]
    I["export<br/><i>one compose per preset</i>"]
    J{"colourways<br/>requested?"}
    K["colourways<br/><i>recolour thread, compose, export</i>"]
    L(["exports + manifest"])

    A --> B
    B -- yes --> C --> D
    B -- no --> D
    D --> E --> F --> G --> H --> I --> J
    J -- yes --> K --> L
    J -- no --> L

    style C fill:#1f3a93,color:#fff
    style D fill:#1f3a93,color:#fff
    style H fill:#a97213,color:#fff
    style K fill:#7a2418,color:#fff
```

Blue stages call the GPU backend. `restore` and `colourways` are both no-ops
unless asked for, so the same `SPINE` list serves every graph.

**Three graphs, two of which are identical.** `flat_lay` and `decor` run the
same stages; the difference is entirely inside `composite`, which branches on
`cfg.graph` to decide placement and shadow opacity. A door frame is a plane,
not a deformable curved surface, so it needs no landmark machinery —
`docs/10-input-image-assessment.md` §10.3, the finding that let two of three
product families ship a milestone early. `bangle_stack` is deliberately empty
and raises with what it would need.

**Why `restore` runs before `matte` and not after.** The matte gets a cleaner
edge to cut against, and upscaling *after* matting would upscale the alpha
too — blurring exactly the boundary the rest of the pipeline works to keep
sharp.

---

## 4. Sequence of one job

```mermaid
sequenceDiagram
    autonumber
    participant U as CLI / Gradio
    participant R as PipelineRunner
    participant S as stage fn
    participant B as MattingBackend
    participant M as Modal (A10G)
    participant A as ArtifactStore

    U->>R: run(ctx, stages_for(graph))
    loop each stage name
        R->>R: t0 = perf_counter()
        R->>S: stage(ctx)
        alt stage is matte or restore
            S->>B: matte(img) / restore(img)
            B->>M: PNG bytes over HTTPS
            M-->>B: alpha / restored PNG
            B-->>S: ndarray / Image
        end
        S->>A: image() / mask() / json()
        S-->>R: ctx (mutated)
        alt raised
            R->>R: record failed + traceback
            R-->>U: manifest(status=failed)
        end
        R->>R: record StageRecord(ok, seconds)
    end
    R->>A: write manifest.json
    R-->>U: JobManifest
```

**Failure is recorded, not raised.** A stage that throws produces a manifest
with `status=failed`, the offending stage named, and every artifact written up
to that point still on disk. Debugging a composite failure almost always means
looking at the matte three stages earlier, so the intermediates are the
product, not a side effect.

---

## 5. Colour fidelity — the closed loop

The single most load-bearing piece of behaviour. NFR-Q2 promises the shipped
colour matches the listing within ΔE2000 3.0; a bangle that arrives a
different red is a return.

```mermaid
flowchart TD
    S["product, un-relit"] --> W["compute wanted correction<br/>ratio + gradient"]
    W --> C1["apply at t = 1.0"]
    C1 --> M{"ΔE2000 vs un-relit<br/>≤ 0.6 × budget?"}
    M -- yes --> OK["keep full strength"]
    M -- no --> BS["bisect t over 14 iterations"]
    BS --> M2{"cost(t) ≤ budget?"}
    M2 -- no --> BS
    M2 -- yes --> BO["keep t, warn with the number"]
    OK --> G["gates stage measures<br/>source vs composited"]
    BO --> G
    G --> P{"≤ 3.0?"}
    P -- yes --> PASS([pass])
    P -- no --> FAIL([recorded as FAIL])

    style M fill:#a97213,color:#fff
    style M2 fill:#a97213,color:#fff
    style FAIL fill:#7a2418,color:#fff
```

**This exists because the naive version failed.** Luminance-only relighting was
assumed sufficient — chroma is never touched, so hue cannot drift. But matching
a product to a *dark* backdrop moves L\* far enough on its own to blow the
budget: the first decor render measured **ΔE2000 6.35**, visibly warming the
pearls.

The fix was not to loosen the gate. `relight` now computes the correction it
wants, measures what that costs, and bisects its own strength until it fits —
reserving 40% of the budget for compositing and the JPEG encode. The same
piece then passed at **2.42**, with the manifest recording *"backed off to 33%
strength… full strength cost 5.94"*. A product on a light backdrop still gets
the full correction; one on a dark backdrop gets what it can afford.

The gate samples **only fully-opaque pixels**. Edge pixels are a blend of
product and old background, so including them would measure the backdrop
change and fail a correct composite.

---

## 6. Colourway generation

```mermaid
flowchart TD
    P["matted product + alpha"] --> PT["profile_thread()<br/>chroma-weighted circular histogram"]
    PT --> TP["ThreadProfile<br/>hue, chroma, spread, coverage"]
    TP --> CV{"coverage<br/>&lt; 2%?"}
    CV -- yes --> SKIP["skip + warn<br/><i>neutral piece, no thread colour</i>"]
    CV -- no --> MB["membership()"]

    subgraph MEM["three falloffs, multiplied"]
        H["hue<br/>window = 1.6×spread + 6"]
        CA["absolute chroma<br/>protects pearl + silver"]
        CR["chroma ÷ thread chroma<br/>protects gold at the same hue"]
    end

    MB --> MEM
    MEM --> RC["recolour()<br/>rotate h, scale C, keep L"]
    RC --> CMP["compose onto backdrop"]
    CMP --> EX["export --colourway-NAME.jpg<br/>is_preview: true"]

    style CR fill:#a97213,color:#fff
    style EX fill:#7a2418,color:#fff
```

**The third falloff is there because measurement demanded it.** A fixed 34°
hue window let gold trim in at **90% membership** — mustard turned the gold
bands olive, royal blue and purple tinted them. Measuring the red chooda showed
the thread occupying 30–50° at C\*≈50 while the gold sat 30–90° away at
C\*≈25, consistently about half. So the window became data-derived, and a
chroma-*ratio* term was added to catch the case hue cannot separate at all —
a mustard thread with gold kundan puts both at the same angle.

**Lightness is never touched**, which is what keeps the weave, the
inter-bangle shadows and the stone highlights intact. The piece stays
recognisably the same object in a different thread rather than a flat fill.

### On product truth

The README says no diffusion touches the product. Recolouring is in tension
with that and is included for one specific reason: **this shop makes to order
in the customer's colour.** A colourway is a preview of a real orderable
option, not a photograph of stock that does not exist.

Two constraints keep it honest, both enforced in code rather than left to
intention:

1. Every preview carries `is_preview: true` and `derived_from` in the
   manifest. The storefront must label them; they are not interchangeable with
   the base render.
2. Only the thread moves. Kundan, gota and pearls are bought components and
   are not customisable — recolouring them would misrepresent the piece.

---

## 7. Deployment

```mermaid
flowchart TB
    subgraph DEV["Operator machine"]
        VENV[".venv<br/>modal, pillow, numpy, gradio<br/><b>no torch</b>"]
        SRC["src/imgaug/"]
        ESR["esrgan.py"]
    end

    subgraph CPU["Fallback interpreter"]
        BIR[".venv-birefnet<br/>torch CPU<br/>90-170s per image"]
    end

    subgraph MOD["Modal"]
        IMG["Image<br/>torch 2.5.1 + cu121<br/>transformers, timm"]
        MC["Matter @ A10G"]
        RC2["Restorer @ A10G"]
        V[("Volume: imgaug-weights<br/>BiRefNet 850MB<br/>RealESRGAN 64MB")]
    end

    SRC --> VENV
    ESR -- "add_local_file()" --> IMG
    ESR -- "shipped to worker" --> BIR
    VENV -- "ModalBackend" --> MC & RC2
    VENV -- "LocalCpuBackend" --> BIR
    IMG --> MC & RC2
    MC & RC2 --> V

    style MOD fill:#1f3a93,color:#fff
    style MC fill:#0d1f4d,color:#fff
    style RC2 fill:#0d1f4d,color:#fff
    style V fill:#0d1f4d,color:#fff
```

**The operator environment has no torch.** That is deliberate and it is why
the local install is seconds rather than a 3 GB download — the only stage
needing it runs elsewhere.

**`esrgan.py` has exactly one definition, shipped to both consumers.** Modal
gets it via `add_local_file()` into `/root`; the CPU worker gets it written
into its temp directory. The `realesrgan` pip package was rejected because it
depends on `basicsr`, which imports
`torchvision.transforms.functional_tensor` — removed in torchvision 0.17.
Carrying sixty lines of architecture is cheaper than pinning the whole image
back several years.

**Weights live on a Volume, downloaded once.** This is the direct answer to
why notebook backends were rejected for this workload: their sessions get
wiped and 850 MB re-downloads each time (`docs/09-roadmap.md` §9.2).

---

## 8. Artifacts on disk

```
work/<job_id>/
  01-ingest-source.png
  02-ingest-meta.json
  03-restore-x4-<w>x<h>.png        ← only when restore ran
  04-matte-alpha-raw.png
  05-matte-product-decontaminated.png
  06-background-<preset>.png
  07-relight-lit-<material>.png
  08-composite-alpha-refined.png
  09-composite-result.png
  manifest.json          ← stages, timings, gates, warnings, outputs

output/
  <stem>--square.jpg              ← the photographed piece
  <stem>--portrait_4x5.jpg
  <stem>--colourway-<name>.jpg    ← previews, is_preview in the manifest
```

Every intermediate is written and recorded. `manifest.json` is the record of
what was done — enough to reproduce a run or to argue with its result.

`work/` is scratch: every file in it is a pure function of a source
photograph and a job config. The stores that are *not* regenerable — the
library, the index of decisions, and the hand-corrected mattes — are
documented in **[doc 07](docs/07-data-model.md)**, which is organised around
how badly each one is to lose.

---

## 9. Where the diagrams and the code will drift first

Honest list, so this document ages visibly rather than quietly.

**Closed since this list was written (2026-08-22 → 23):**

- ~~`restore` has never executed.~~ It has. `build_rrdbnet()` loads the
  official `params_ema` checkpoint strictly — 702 tensors both sides, nothing
  missing. The digest constant guarding it was wrong and is fixed.
- ~~FR-2.5 manual mask correction is absent.~~ Built; see §10.
- ~~`docs/09-roadmap.md` still says the line runs on the GTX 1650.~~ Corrected,
  along with doc 01, which carried the same claim and was not on the list.

**Still open:**

- **`bangle_stack` is an empty list** in `graphs.py`. §3 shows one graph
  shape; when M2b lands it will need forearm-axis placement, per-bangle
  occlusion and stack ordering, and §3 stops being complete. The operator UI
  shows this option disabled with that reason rather than hiding it.
- **`DiffusionBackground` is a seam that raises.** §3's `background` stage is
  procedural only today — nine presets, all deterministic.
- **§2 and §2b are two diagrams, not one.** The spine and the operator layer
  have almost no overlap, so they are drawn separately. If they ever start
  sharing types, that is the signal to merge them — and also the signal that
  something has leaked across a boundary that was deliberate.

---

## 10. The operator layer

Everything above is the pipeline: photograph in, composited image out. This is
the layer that makes it usable by a person — choose a photograph, produce a
few options, compare them, file the winner. It was added on 2026-08-23 and is
not in §2's class diagram.

```mermaid
flowchart TD
    subgraph store["Library — library/"]
        INC["incoming/<br/>flat, immutable"]
        IDX["index.json<br/>the state"]
        APP["approved/&lt;category&gt;/&lt;slug&gt;/"]
        CAND["candidates/&lt;sha8&gt;/run-NN/"]
    end

    subgraph ui["Operator UI — one localhost page"]
        OP["Operator tab<br/>operator_ui.py"]
        MASK["Correct a matte<br/>maskedit_ui.py"]
        ADV["Run one, advanced<br/>ui.py"]
    end

    subgraph engine["Generation"]
        VAR["variations.py<br/>backdrop, seed, placement, shadow"]
        GEN["candidates.py<br/>N renders, ONE matte"]
        PIPE["The spine<br/>stages.py"]
    end

    subgraph cache["~/.cache/imgaug"]
        AL["alpha/&lt;key&gt;.png"]
        ALC["alpha/&lt;key&gt;.corrected.png<br/>always wins"]
    end

    INC --> OP
    IDX <--> OP
    OP --> VAR --> GEN --> PIPE
    PIPE --> CAND --> OP
    OP -->|approve| APP
    OP -->|reject with a reason| IDX

    PIPE <-->|matte, once per photograph| AL
    MASK --> ALC
    ALC -.->|shadows the model's| AL

    APP --> SYNC["sync.py<br/>reports unless --apply"]
    SYNC --> OUT["sync-outbox/ + groups-proposal.json"]
    OUT -.->|two npm commands, run by a person| STORE["jwelery-business"]

    TRI["triage.py<br/>contact sheet"] --> IDX
```

**Three things this diagram is making a point about.**

*The matte is paid once per photograph, not once per render.* `candidates.py`
runs the whole spine N times, but `alphacache` keys on the source pixels, so a
set of four costs one call to the only billable stage. Measured: 124.8 s for
the first candidate, 59–65 s for each of the next three. That is what makes
"generate another four" a reasonable thing for an operator to click.

*The corrected matte shadows the model's, permanently.* A hand-correction is
the one artifact in the cache that is not derived, and an automatic re-run
will not overwrite it. A run that used one says so in its warnings rather than
using it silently.

*The dotted arrow into the storefront is dotted on purpose.* Nothing in this
repository writes into `jwelery-business/`. `sync.py` stages into an outbox on
our side of the line and prints two npm commands; a person runs them. A
half-finished experiment cannot reach a deploy by accident.
