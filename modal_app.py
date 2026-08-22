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

RESTORE_URL = (
    "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth"
)


def _rrdbnet():
    """Real-ESRGAN's RRDBNet, defined inline.

    The `realesrgan` pip package pulls in `basicsr`, which imports
    `torchvision.transforms.functional_tensor` — removed in torchvision 0.17.
    Pinning around that drags the whole image back years. The architecture is
    sixty lines and the released weights load into it directly, so it is
    cheaper to carry the definition than the dependency.
    """
    import torch
    import torch.nn as nn
    import torch.nn.functional as F

    class ResidualDenseBlock(nn.Module):
        def __init__(self, nf=64, gc=32):
            super().__init__()
            self.conv1 = nn.Conv2d(nf, gc, 3, 1, 1)
            self.conv2 = nn.Conv2d(nf + gc, gc, 3, 1, 1)
            self.conv3 = nn.Conv2d(nf + 2 * gc, gc, 3, 1, 1)
            self.conv4 = nn.Conv2d(nf + 3 * gc, gc, 3, 1, 1)
            self.conv5 = nn.Conv2d(nf + 4 * gc, nf, 3, 1, 1)
            self.lrelu = nn.LeakyReLU(0.2, inplace=True)

        def forward(self, x):
            x1 = self.lrelu(self.conv1(x))
            x2 = self.lrelu(self.conv2(torch.cat((x, x1), 1)))
            x3 = self.lrelu(self.conv3(torch.cat((x, x1, x2), 1)))
            x4 = self.lrelu(self.conv4(torch.cat((x, x1, x2, x3), 1)))
            x5 = self.conv5(torch.cat((x, x1, x2, x3, x4), 1))
            return x5 * 0.2 + x

    class RRDB(nn.Module):
        def __init__(self, nf, gc=32):
            super().__init__()
            self.rdb1, self.rdb2, self.rdb3 = (ResidualDenseBlock(nf, gc) for _ in range(3))

        def forward(self, x):
            return self.rdb3(self.rdb2(self.rdb1(x))) * 0.2 + x

    class RRDBNet(nn.Module):
        def __init__(self, in_ch=3, out_ch=3, nf=64, nb=23, gc=32):
            super().__init__()
            self.conv_first = nn.Conv2d(in_ch, nf, 3, 1, 1)
            self.body = nn.Sequential(*[RRDB(nf, gc) for _ in range(nb)])
            self.conv_body = nn.Conv2d(nf, nf, 3, 1, 1)
            self.conv_up1 = nn.Conv2d(nf, nf, 3, 1, 1)
            self.conv_up2 = nn.Conv2d(nf, nf, 3, 1, 1)
            self.conv_hr = nn.Conv2d(nf, nf, 3, 1, 1)
            self.conv_last = nn.Conv2d(nf, out_ch, 3, 1, 1)
            self.lrelu = nn.LeakyReLU(0.2, inplace=True)

        def forward(self, x):
            feat = self.conv_first(x)
            feat = feat + self.conv_body(self.body(feat))
            feat = self.lrelu(self.conv_up1(F.interpolate(feat, scale_factor=2, mode="nearest")))
            feat = self.lrelu(self.conv_up2(F.interpolate(feat, scale_factor=2, mode="nearest")))
            return self.conv_last(self.lrelu(self.conv_hr(feat)))

    return RRDBNet()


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
        import urllib.request

        import torch

        ckpt = pathlib.Path("/weights/RealESRGAN_x4plus.pth")
        if not ckpt.exists():
            ckpt.parent.mkdir(parents=True, exist_ok=True)
            urllib.request.urlretrieve(RESTORE_URL, ckpt)
            weights.commit()

        sd = torch.load(ckpt, map_location="cpu", weights_only=True)
        sd = sd.get("params_ema", sd.get("params", sd))
        self.model = _rrdbnet()
        self.model.load_state_dict(sd, strict=True)
        self.model = self.model.to("cuda").eval()
        self.torch = torch

    @modal.method()
    def restore(self, image_bytes: bytes, tile: int = 384, pad: int = 24) -> bytes:
        """4x upscale with tiled inference. Returns PNG."""
        import numpy as np
        import torch
        from PIL import Image

        im = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        x = torch.from_numpy(np.asarray(im, dtype=np.float32) / 255.0)
        x = x.permute(2, 0, 1).unsqueeze(0).to("cuda")
        _, _, h, w = x.shape
        out = torch.zeros((1, 3, h * 4, w * 4), device="cuda")

        # Tiles overlap by `pad` and only their interiors are kept, so the
        # seams that plain tiling produces never reach the output.
        for top in range(0, h, tile):
            for left in range(0, w, tile):
                t0, l0 = max(top - pad, 0), max(left - pad, 0)
                t1, l1 = min(top + tile + pad, h), min(left + tile + pad, w)
                with torch.no_grad():
                    patch = self.model(x[:, :, t0:t1, l0:l1]).clamp(0, 1)
                ct, cl = (top - t0) * 4, (left - l0) * 4
                ph = min(tile, h - top) * 4
                pw = min(tile, w - left) * 4
                out[:, :, top * 4 : top * 4 + ph, left * 4 : left * 4 + pw] = patch[
                    :, :, ct : ct + ph, cl : cl + pw
                ]

        arr = (out[0].permute(1, 2, 0).cpu().numpy() * 255).round().astype("uint8")
        buf = io.BytesIO()
        Image.fromarray(arr, "RGB").save(buf, format="PNG", optimize=True)
        return buf.getvalue()

    @modal.method()
    def health(self) -> dict:
        import torch

        return {
            "cuda": torch.cuda.is_available(),
            "device": torch.cuda.get_device_name(0),
            "model": "RealESRGAN_x4plus",
        }
