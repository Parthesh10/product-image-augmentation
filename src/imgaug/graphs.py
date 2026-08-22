"""Stage graphs (C-3, C-4, C-5).

A graph is a list of stage names, so it is data rather than code. Two of the
three Business 1 families need only the shared spine — that is the finding
from doc 10 §10.3 that lets them ship a milestone early.
"""

from __future__ import annotations

from .config import Graph

SPINE = [
    "ingest",
    "restore",     # no-op unless the source is below the quality threshold
    "matte",
    "background",
    "relight",
    "composite",
    "gates",       # the base render is gated before any preview is derived
    "export",
    "colourways",  # no-op unless colourways were requested
]

GRAPHS: dict[Graph, list[str]] = {
    # Flower sets: laid out as photographed, background replaced. Nothing else.
    Graph.FLAT_LAY: SPINE,
    # Door hangings: same spine. The difference is entirely in placement and
    # shadow, which `composite` branches on — a door frame is a plane, so no
    # landmark or occlusion machinery is needed (doc 10 §10.3).
    Graph.DECOR: SPINE,
    # M2b. Deliberately absent rather than half-built: a bangle stack needs
    # forearm-axis placement, per-bangle occlusion, stack ordering and taper,
    # plus an approved wrist plate that does not exist yet (C-5, doc 10 §10.4).
    Graph.BANGLE_STACK: [],
}


def stages_for(graph: Graph) -> list[str]:
    names = GRAPHS[graph]
    if not names:
        raise NotImplementedError(
            f"the {graph.value} graph is M2b and is not built. It needs forearm "
            "landmark detection, stack fitting and per-bangle occlusion, and it is "
            "gated on a wrist plate library that does not exist yet (doc 10 §10.4, "
            "roadmap M2b). Bangles can still be run through the flat_lay graph to "
            "get a clean cut-out on a backdrop — that is what the shop photographs "
            "already show, just without a hand."
        )
    return list(names)
