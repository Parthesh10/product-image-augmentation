"""Alpha matte cache — FR-2.8, and the thing that makes FR-2.5 possible.

Matting is the only billable call in the pipeline. Everything downstream of it
is deterministic local arithmetic, so re-running a job to try a different
backdrop, a different crop or a different colourway should not pay for the
matte a second time. FR-2.8 asks for the alpha to be persisted as a separate
artifact "so later stages and re-runs reuse it without recomputation"; this is
where that promise is kept.

It is also the mechanism behind manual mask correction (FR-2.5). A corrected
matte is just an alpha that did not come from the model, so the escape hatch
needs no special path through the pipeline — the operator's edit is written
here under the source's own key, and the next run picks it up like any other
cache hit.

**The key is the source pixels, not the filename.** Two copies of one photo
under different names share a matte, and editing a photo invalidates it,
which is the behaviour you want in both cases. The backend name and inference
size are in the key too: a matte from `local_cpu` at 1024 and one from Modal
at 1024 are not interchangeable artifacts, and silently reusing one for the
other would make a backend comparison meaningless.

Corrected mattes are held in a separate namespace and always win. That
asymmetry is deliberate — a human looked at that one.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
from PIL import Image

CACHE_DIR = Path.home() / ".cache" / "imgaug" / "alpha"


def source_key(source: bytes | Path | Image.Image, backend: str, infer_size: int) -> str:
    """Stable key for one (image, backend, size) triple.

    A PIL image is keyed on its raw pixels rather than a re-encode, so the key
    does not move when Pillow's encoder changes.
    """
    h = hashlib.sha256()
    if isinstance(source, Image.Image):
        rgb = source.convert("RGB")
        h.update(b"raw:%d:%d:" % rgb.size)
        h.update(rgb.tobytes())
    else:
        data = Path(source).read_bytes() if isinstance(source, Path) else source
        h.update(b"bytes:")
        h.update(data)
    h.update(b"|%s|%d" % (backend.encode(), infer_size))
    return h.hexdigest()[:32]


def _path(key: str, *, corrected: bool) -> Path:
    return CACHE_DIR / f"{key}{'.corrected' if corrected else ''}.png"


def load(key: str) -> tuple[np.ndarray, bool] | None:
    """Return `(alpha, was_corrected)`, or None on a miss.

    A corrected matte shadows the model's own for the same key. It is never
    overwritten by a later automatic run — see `store`.
    """
    for corrected in (True, False):
        p = _path(key, corrected=corrected)
        if p.exists():
            a = np.asarray(Image.open(p).convert("L"), dtype=np.float32) / 255.0
            return a, corrected
    return None


def store(key: str, alpha: np.ndarray, *, corrected: bool = False) -> Path:
    """Write an alpha to the cache and return its path.

    An automatic result never clobbers a corrected one. The operator fixed
    that matte by hand; a re-run that silently discarded the fix would be the
    single most annoying possible behaviour, and it would be invisible until
    the bad edge turned up in an export.
    """
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    if not corrected and _path(key, corrected=True).exists():
        return _path(key, corrected=True)
    p = _path(key, corrected=corrected)
    Image.fromarray(to_u8(alpha), "L").save(p)
    return p


def to_u8(alpha: np.ndarray) -> np.ndarray:
    """Float alpha in [0,1] to uint8, guarding the NaN case.

    NaN is not hypothetical here. BiRefNet fp16 on Turing returns an all-NaN
    alpha, and `np.float32(nan).astype(np.uint8)` is 0 — a black mask that
    looks exactly like "the model found nothing" (doc 11 §11.1). Anything
    non-finite is forced to 0 explicitly so the failure is at least
    reproducible rather than platform-defined.
    """
    a = np.nan_to_num(np.asarray(alpha, dtype=np.float32), nan=0.0, posinf=1.0, neginf=0.0)
    return np.clip(a * 255.0, 0, 255).round().astype(np.uint8)


def clear(key: str | None = None, *, corrected_too: bool = False) -> int:
    """Drop cached mattes. Returns how many files were removed."""
    if not CACHE_DIR.exists():
        return 0
    pats = [f"{key}*.png"] if key else ["*.png"]
    n = 0
    for pat in pats:
        for p in CACHE_DIR.glob(pat):
            if p.name.endswith(".corrected.png") and not corrected_too:
                continue
            p.unlink()
            n += 1
    return n
