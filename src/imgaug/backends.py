"""Backend router for the matting stage (FR-10, AD-6).

Matting is the only stage that needs a GPU, so it is the only stage with a
backend. Everything else is numpy and PIL and runs wherever the operator is.

Two backends exist and neither is a fallback for the other (FR-10.2):

  modal      A10G 24 GB, fp32. The production path.
  local_cpu  BiRefNet on CPU in a separate interpreter. Slow (30-90 s an
             image) but needs no network and no account, which makes it the
             way to test the rest of the pipeline without spending anything.

There is deliberately no local *GPU* backend. The GTX 1650 cannot run this
model: fp32 @1024 exceeds 4 GB, and fp16 returns an all-NaN alpha because
BiRefNet's Swin backbone overflows. Offering it as an option would only
produce silent garbage.
"""

from __future__ import annotations

import io
import json
import subprocess
import sys
import tempfile
from abc import ABC, abstractmethod
from pathlib import Path

import numpy as np
from PIL import Image

from .config import ROOT

#: Interpreter used by `local_cpu`. Any env with torch (CPU is fine),
#: transformers, timm, kornia and einops will do.
CPU_INTERPRETER = Path(
    ROOT.parent.parent / "Boutique Business" / ".venv-birefnet" / "Scripts" / "python.exe"
)


class MattingBackend(ABC):
    name: str

    @abstractmethod
    def matte(self, img: Image.Image) -> np.ndarray:
        """Return soft alpha in [0,1] at `img`'s resolution."""

    def restore(self, img: Image.Image) -> Image.Image:
        """Return a 4x restored version of `img`."""
        raise NotImplementedError(f"{self.name} backend cannot restore")

    def health(self) -> dict:
        return {"backend": self.name}


# ---------------------------------------------------------------- modal


class ModalBackend(MattingBackend):
    name = "modal"

    def __init__(self, app_name: str = "imgaug-matting", cls_name: str = "Matter"):
        self.app_name = app_name
        self.cls_name = cls_name
        self._remote = None
        self._restorer = None

    def _cls(self):
        if self._remote is None:
            import modal

            self._remote = modal.Cls.from_name(self.app_name, self.cls_name)()
        return self._remote

    def matte(self, img: Image.Image) -> np.ndarray:
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        alpha_png = self._cls().matte.remote(buf.getvalue())
        alpha = Image.open(io.BytesIO(alpha_png)).convert("L")
        return np.asarray(alpha, dtype=np.float32) / 255.0

    def restore(self, img: Image.Image) -> Image.Image:
        import modal

        if self._restorer is None:
            self._restorer = modal.Cls.from_name(self.app_name, "Restorer")()
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        png = self._restorer.restore.remote(buf.getvalue())
        return Image.open(io.BytesIO(png)).convert("RGB")

    def health(self) -> dict:
        return {"backend": self.name, **self._cls().health.remote()}


# ---------------------------------------------------------------- local cpu

_WORKER = r'''
import sys, json, numpy as np
from PIL import Image
import torch
from transformers import AutoModelForImageSegmentation
from torchvision import transforms

src, dst, size = sys.argv[1], sys.argv[2], int(sys.argv[3])
m = AutoModelForImageSegmentation.from_pretrained(
    "ZhengPeng7/BiRefNet-matting", trust_remote_code=True).eval()
im = Image.open(src).convert("RGB")
tf = transforms.Compose([
    transforms.Resize((size, size)), transforms.ToTensor(),
    transforms.Normalize([0.485,0.456,0.406],[0.229,0.224,0.225])])
with torch.no_grad():
    pred = m(tf(im).unsqueeze(0))[-1].sigmoid().float()
arr = pred[0,0].numpy()
if not np.isfinite(arr).all():
    raise SystemExit("non-finite alpha")
Image.fromarray((arr*255).astype("uint8"), "L").resize(im.size, Image.LANCZOS).save(dst)
print(json.dumps({"ok": True}))
'''


_RESTORE_WORKER = r'''
import sys, pathlib, urllib.request
from PIL import Image
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from esrgan import build_rrdbnet, load_weights, restore_tiled, WEIGHTS_URL

cache = pathlib.Path.home() / ".cache" / "imgaug"
cache.mkdir(parents=True, exist_ok=True)
ckpt = cache / "RealESRGAN_x4plus.pth"
if not ckpt.exists():
    urllib.request.urlretrieve(WEIGHTS_URL, ckpt)

model = load_weights(build_rrdbnet(), ckpt).eval()
out = restore_tiled(model, Image.open(sys.argv[1]), device="cpu", tile=192, pad=16)
out.save(sys.argv[2])
'''


class LocalCpuBackend(MattingBackend):
    name = "local_cpu"

    def __init__(self, interpreter: Path = CPU_INTERPRETER, infer_size: int = 1024):
        self.interpreter = Path(interpreter)
        self.infer_size = infer_size

    def matte(self, img: Image.Image) -> np.ndarray:
        if not self.interpreter.exists():
            raise RuntimeError(
                f"local_cpu backend needs a torch interpreter at {self.interpreter}"
            )
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "in.png"
            dst = Path(td) / "alpha.png"
            worker = Path(td) / "worker.py"
            img.save(src)
            worker.write_text(_WORKER, encoding="utf-8")
            proc = subprocess.run(
                [str(self.interpreter), str(worker), str(src), str(dst), str(self.infer_size)],
                capture_output=True,
                text=True,
                timeout=900,
            )
            if not dst.exists():
                raise RuntimeError(
                    f"local_cpu matting failed:\n{proc.stderr[-1500:]}"
                )
            alpha = Image.open(dst).convert("L")
            return np.asarray(alpha, dtype=np.float32) / 255.0

    def restore(self, img: Image.Image) -> Image.Image:
        """Real-ESRGAN on CPU. Correct but slow — minutes for a full frame.
        Present so the restoration path can be exercised without an account."""
        if not self.interpreter.exists():
            raise RuntimeError(
                f"local_cpu backend needs a torch interpreter at {self.interpreter}"
            )
        esrgan_src = (Path(__file__).parent / "esrgan.py").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as td:
            src, dst = Path(td) / "in.png", Path(td) / "out.png"
            img.save(src)
            (Path(td) / "esrgan.py").write_text(esrgan_src, encoding="utf-8")
            (Path(td) / "worker.py").write_text(_RESTORE_WORKER, encoding="utf-8")
            proc = subprocess.run(
                [str(self.interpreter), str(Path(td) / "worker.py"), str(src), str(dst)],
                capture_output=True, text=True, timeout=3600, cwd=td,
            )
            if not dst.exists():
                raise RuntimeError(
                    "local_cpu restore failed: " + proc.stderr[-1500:]
                )
            return Image.open(dst).convert("RGB")

    def health(self) -> dict:
        return {
            "backend": self.name,
            "interpreter": str(self.interpreter),
            "available": self.interpreter.exists(),
        }


# ---------------------------------------------------------------- router

_BACKENDS: dict[str, type[MattingBackend]] = {
    "modal": ModalBackend,
    "local_cpu": LocalCpuBackend,
}


def get_backend(name: str) -> MattingBackend:
    try:
        return _BACKENDS[name]()
    except KeyError:
        raise KeyError(
            f"unknown matting backend {name!r}; available: {sorted(_BACKENDS)}"
        ) from None


def available() -> list[str]:
    return sorted(_BACKENDS)
