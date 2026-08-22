"""R1 — a source of variation, so "retry / more results" can mean something.

The pipeline is deterministic by design, and that is worth keeping: backdrops
are seeded from the job id and relight solves to a fixed answer, so the same
input gives the same output and a gate failure is reproducible. The cost is
that pressing retry today returns a byte-identical image.

The fix is not to make the pipeline random. It is to name the handful of
things that may legitimately differ between two acceptable renders of the same
product, and let the operator move through them:

- **the backdrop** — preset and seed. Cheapest, and by far the biggest visible
  change
- **placement** — how much margin a flat-lay leaves, how high a decor piece
  hangs, and where the centre sits
- **the contact shadow** — opacity and softness

Relight strength is deliberately *not* in here. It already solves for itself
against the ΔE budget (`stages.relight`), and letting a variation override
that would let the operator pick a render that fails NFR-Q2 because it looked
nicer. The budget is not a preference.

**Every field defaults to the value the pipeline used before this module
existed.** A `Variation()` with no arguments reproduces the previous output
exactly — that is what makes this safe to introduce underneath working
graphs, and `tests/test_variations.py` pins it.

Variation sets are generated, not random: `make_set` walks a deliberate
spread so four candidates differ in ways an operator can actually choose
between, rather than four samples from a distribution that might all land in
the same place.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from .config import Graph

#: Defaults per graph, lifted verbatim out of `stages._place` and
#: `stages.compose`. Changing a number here changes every render that does not
#: override it, which is the point of them being in one place.
GRAPH_DEFAULTS = {
    Graph.DECOR: {
        "hang_height": 0.62,
        "centre_y": 0.34,
        "shadow_opacity": 0.30,
    },
    Graph.FLAT_LAY: {
        "margin": 0.10,
        "centre_y": 0.50,
        "shadow_opacity": 0.38,
    },
}
FALLBACK = GRAPH_DEFAULTS[Graph.FLAT_LAY]


@dataclass(frozen=True)
class Variation:
    """One set of choices. `None` means "whatever this graph does by default"."""

    name: str = "default"
    backdrop: str | None = None
    seed: int = 0
    margin: float | None = None
    hang_height: float | None = None
    centre_x: float = 0.50
    centre_y: float | None = None
    shadow_opacity: float | None = None
    #: Blur radius as a fraction of the frame's short edge.
    shadow_blur: float = 0.018

    def for_graph(self, graph: Graph) -> "Variation":
        """Resolve every `None` against the graph's defaults.

        Done once, up front, so the stages never carry `None` handling and a
        resolved Variation can be written into the manifest as the literal
        record of what produced an image.
        """
        d = GRAPH_DEFAULTS.get(graph, FALLBACK)
        return replace(
            self,
            margin=self.margin if self.margin is not None else d.get("margin", 0.10),
            hang_height=(
                self.hang_height if self.hang_height is not None else d.get("hang_height", 0.62)
            ),
            centre_y=self.centre_y if self.centre_y is not None else d["centre_y"],
            shadow_opacity=(
                self.shadow_opacity
                if self.shadow_opacity is not None
                else d["shadow_opacity"]
            ),
        )

    def describe(self) -> str:
        bits = [self.backdrop or "job backdrop", f"seed {self.seed}"]
        if self.margin is not None:
            bits.append(f"margin {self.margin:.0%}")
        if self.centre_y is not None and abs(self.centre_y - 0.5) > 1e-6:
            bits.append(f"centre-y {self.centre_y:.2f}")
        if self.shadow_opacity is not None:
            bits.append(f"shadow {self.shadow_opacity:.2f}")
        return " · ".join(bits)


DEFAULT = Variation()


def make_set(
    graph: Graph,
    backdrops: list[str],
    n: int = 4,
    *,
    base: Variation | None = None,
) -> list[Variation]:
    """`n` variations that differ in ways worth comparing.

    The first is always the job's own settings, so the operator can see what
    they would have got anyway and pick it without a special case. The rest
    move the backdrop first, because that is the change they will actually
    notice; placement and shadow shift more gently underneath.

    Spreads are walked rather than sampled. Four random draws can easily land
    in the same corner of the space and give the operator four near-identical
    images to choose between, which is worse than one.
    """
    if n < 1:
        raise ValueError("a variation set needs at least one member")
    base = base or Variation()
    is_decor = graph is Graph.DECOR

    out = [replace(base, name="as configured")]
    if n == 1:
        return out

    # Nudges applied in order. Each entry is (backdrop index, placement delta,
    # shadow delta) — small, deliberate, and different from its neighbours.
    steps = [
        (1, -0.02, +0.04),
        (2, +0.03, -0.06),
        (3, -0.04, +0.09),
        (4, +0.05, -0.03),
        (5, +0.00, +0.12),
        (6, -0.06, -0.09),
    ]
    pool = [b for b in backdrops if b] or [base.backdrop or "ivory_studio"]

    for i in range(1, n):
        bi, place_d, shade_d = steps[(i - 1) % len(steps)]
        backdrop = pool[bi % len(pool)]
        v = replace(
            base,
            name=f"variant {i}",
            backdrop=backdrop,
            seed=base.seed + i * 101,
            shadow_opacity=_clamp(
                (base.shadow_opacity if base.shadow_opacity is not None
                 else GRAPH_DEFAULTS.get(graph, FALLBACK)["shadow_opacity"]) + shade_d,
                0.10, 0.55,
            ),
        )
        if is_decor:
            v = replace(
                v,
                hang_height=_clamp(
                    (base.hang_height if base.hang_height is not None else 0.62) + place_d,
                    0.40, 0.80,
                ),
            )
        else:
            v = replace(
                v,
                margin=_clamp(
                    (base.margin if base.margin is not None else 0.10) + place_d,
                    0.03, 0.24,
                ),
            )
        out.append(v)
    return out


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(x)))
