"""Modal deployment: the GPU half of the pipeline.

Only matting needs a GPU. Background generation, relighting, shadow,
compositing and export are numpy and PIL, and run wherever the operator is
sitting. Keeping the remote surface to one function is deliberate — it is the
cheapest thing to bill for, the easiest thing to reason about, and it means a
network outage costs you the matte, not the whole job.

Why fp32 on a 24 GB card rather than fp16 on the local 4 GB one:
BiRefNet's Swin backbone overflows in fp16 and returns an all-NaN alpha
(measured on the GTX 1650, 2026-08-22). fp32 @1024 needs more memory than
that card has. So fp32 here is not a quality upgrade — it is the only
configuration that produces a valid alpha at all.

Deploy:   modal deploy modal_app.py
One-off:  modal run modal_app.py --image-path "Business 1 Photos/.../x.jpeg"
"""

from __future__ import annotations

import io

import modal

MODEL_ID = "ZhengPeng7/BiRefNet-matting"
MODEL_REVISION = "57f9f68b43ba337c75762b14cf3075d659007268"  # NFR-S5: pinned

app = modal.App("imgaug-matting")

image = (
    modal.Image.debian_slim(python_version="3.11")
    .pip_install(
        "torch==2.5.1",
        "torchvision==0.20.1",
        index_url="https://download.pytorch.org/whl/cu121",
    )
    .pip_install(
        "transformers==4.46.3",
        "timm==1.0.11",
        "kornia==0.7.3",
        "einops==0.8.0",
        "pillow==11.0.0",
        "numpy==2.1.3",
        "scipy==1.14.1",
        "huggingface-hub==0.26.2",
    )
    .env({"HF_HOME": "/weights"})
    # The RRDBNet definition ships from src/, so the container and the local
    # CPU backend cannot drift apart. /root is on sys.path inside Modal.
    .add_local_file("src/imgaug/esrgan.py", "/root/esrgan.py")
)

# Weights are downloaded once and kept. Re-downloading 850 MB per call is the
# thing that makes notebook backends unusable for this (roadmap §9.2).
weights = modal.Volume.from_name("imgaug-weights", create_if_missing=True)


@app.cls(
    gpu="A10G",
    image=image,
    volumes={"/weights": weights},
    timeout=600,
    scaledown_window=120,  # keep warm briefly; a catalogue run is bursty
)
class Matter:
    @modal.enter()
    def load(self) -> None:
        import torch
        from transformers import AutoModelForImageSegmentation

        self.torch = torch
        self.model = AutoModelForImageSegmentation.from_pretrained(
            MODEL_ID, revision=MODEL_REVISION, trust_remote_code=True
        )
        self.model = self.model.to("cuda").float().eval()
        torch.set_float32_matmul_precision("high")
        weights.commit()

    @modal.method()
    def matte(self, image_bytes: bytes, infer_size: int = 1024) -> bytes:
        """Product photo in, 8-bit alpha PNG out at the source resolution."""
        import numpy as np
        import torch
        from PIL import Image
        from torchvision import transforms

        im = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        tf = transforms.Compose(
            [
                transforms.Resize((infer_size, infer_size)),
                transforms.ToTensor(),
                transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
            ]
        )
        x = tf(im).unsqueeze(0).to("cuda")

        with torch.no_grad():
            pred = self.model(x)[-1].sigmoid().float().cpu()

        arr = pred[0, 0].numpy()
        if not np.isfinite(arr).all():
            raise RuntimeError(
                "matting returned non-finite alpha — model ran in reduced precision"
            )

        alpha = Image.fromarray((arr * 255).astype("uint8"), "L").resize(
            im.size, Image.LANCZOS
        )
        buf = io.BytesIO()
        alpha.save(buf, format="PNG", optimize=True)
        return buf.getvalue()

    @modal.method()
    def health(self) -> dict:
        import torch

        return {
            "cuda": torch.cuda.is_available(),
            "device": torch.cuda.get_device_name(0),
            "vram_gb": round(torch.cuda.get_device_properties(0).total_memory / 1e9, 1),
            "dtype": str(next(self.model.parameters()).dtype),
            "model": MODEL_ID,
            "revision": MODEL_REVISION[:8],
        }


@app.local_entrypoint()
def main(image_path: str = "", out_path: str = "alpha.png") -> None:
    """Smoke test: matte one file and report timing."""
    import pathlib
    import time

    if not image_path:
        print("pass --image-path")
        return
    src = pathlib.Path(image_path)
    m = Matter()
    print("health:", m.health.remote())
    t0 = time.perf_counter()
    alpha = m.matte.remote(src.read_bytes())
    print(f"matted {src.name} in {time.perf_counter() - t0:.1f}s -> {out_path}")
    pathlib.Path(out_path).write_bytes(alpha)


# ---------------------------------------------------------------- restoration

@app.cls(
    gpu="A10G",
    image=image,
    volumes={"/weights": weights},
    timeout=900,
    scaledown_window=120,
)
class Restorer:
    """Real-ESRGAN x4, for sources whose originals no longer exist.

    This does not recover information — nothing can. It infers plausible
    detail and, more usefully here, removes the JPEG blocking and mosquito
    noise that WhatsApp's re-encode left on every edge. That matters twice
    over: the export looks better, and the matte gets a cleaner edge to cut,
    which is why this runs *before* matting rather than after.
    """

    @modal.enter()
    def load(self) -> None:
        import pathlib

        import torch

        from esrgan import build_rrdbnet, fetch_weights, load_weights

        ckpt = pathlib.Path("/weights/RealESRGAN_x4plus.pth")
        # Commit only when this container was the one that fetched it; the
        # Volume already holds the file on every later cold start.
        downloaded = not ckpt.exists()
        fetch_weights(ckpt)
        if downloaded:
            weights.commit()

        self.model = load_weights(build_rrdbnet(), ckpt).to("cuda").eval()
        self.torch = torch

    @modal.method()
    def restore(self, image_bytes: bytes, tile: int = 384, pad: int = 24) -> bytes:
        """4x upscale with tiled inference. Returns PNG."""
        from PIL import Image

        from esrgan import restore_tiled

        im = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        out = restore_tiled(self.model, im, device="cuda", tile=tile, pad=pad)
        buf = io.BytesIO()
        out.save(buf, format="PNG", optimize=True)
        return buf.getvalue()

    @modal.method()
    def health(self) -> dict:
        import torch

        return {
            "cuda": torch.cuda.is_available(),
            "device": torch.cuda.get_device_name(0),
            "model": "RealESRGAN_x4plus",
        }
