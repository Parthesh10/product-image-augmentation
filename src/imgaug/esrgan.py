"""Real-ESRGAN x4 — architecture and tiled inference.

Shared by the Modal backend and the local CPU one so the two cannot drift.
Imports torch lazily: the operator's environment has no torch, and importing
this module must stay free there.

Why the architecture is written out rather than installed: the `realesrgan`
package depends on `basicsr`, which imports
`torchvision.transforms.functional_tensor` — removed in torchvision 0.17.
Pinning around that drags the whole image back several years. The released
weights load into this definition directly.

What restoration can and cannot do: it does not recover information. Nothing
can — the bits WhatsApp discarded are gone. What it does is remove the JPEG
blocking and mosquito noise the re-encode left along every edge, and infer
plausible micro-detail in the weave. That matters twice: the export looks
better, and the matte gets a cleaner edge to cut against, which is why this
runs *before* matting rather than after.
"""

from __future__ import annotations

WEIGHTS_URL = (
    "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth"
)
WEIGHTS_SHA256 = "4fa0d38905f75ac06eb49a7951b426670021be3018265fd191d2125df9d682f1"
SCALE = 4


def fetch_weights(path):
    """Return `path`, downloading the x4plus checkpoint first if it is absent,
    and verifying its digest either way.

    Both backends call this so the two cannot drift, which is the same reason
    the architecture lives here rather than in each of them.

    Downloads land on a `.part` file and are renamed only once complete. The
    previous `if not ckpt.exists()` guard treated a half-written file from an
    interrupted download as a finished one, and the failure that produces
    surfaces as an unpickling error a long way from its cause.
    """
    import hashlib
    import urllib.request
    from pathlib import Path

    path = Path(path)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(path.name + ".part")
        urllib.request.urlretrieve(WEIGHTS_URL, part)
        part.replace(path)

    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != WEIGHTS_SHA256:
        raise RuntimeError(
            f"checkpoint digest mismatch for {path}\n"
            f"  expected {WEIGHTS_SHA256}\n"
            f"  got      {digest}\n"
            "Delete the file to re-download it."
        )
    return path


def build_rrdbnet():
    """RRDBNet(nf=64, nb=23, gc=32, scale=4) — the x4plus configuration."""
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
            self.rdb1 = ResidualDenseBlock(nf, gc)
            self.rdb2 = ResidualDenseBlock(nf, gc)
            self.rdb3 = ResidualDenseBlock(nf, gc)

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


def load_weights(model, path):
    """Load an official Real-ESRGAN checkpoint, strictly."""
    import torch

    sd = torch.load(path, map_location="cpu", weights_only=True)
    sd = sd.get("params_ema", sd.get("params", sd))
    model.load_state_dict(sd, strict=True)
    return model


def restore_tiled(model, im, device="cuda", tile=384, pad=24):
    """4x upscale a PIL image with overlapped tiling.

    Tiles overlap by `pad` and only their interiors are written, so the seams
    plain tiling produces never reach the output. Tiling is what keeps peak
    memory flat in the source resolution — without it a 1600px source needs a
    6400px activation map and falls over.
    """
    import numpy as np
    import torch
    from PIL import Image

    x = torch.from_numpy(np.asarray(im.convert("RGB"), dtype=np.float32) / 255.0)
    x = x.permute(2, 0, 1).unsqueeze(0).to(device)
    _, _, h, w = x.shape
    out = torch.zeros((1, 3, h * SCALE, w * SCALE), device=device)

    for top in range(0, h, tile):
        for left in range(0, w, tile):
            t0, l0 = max(top - pad, 0), max(left - pad, 0)
            t1, l1 = min(top + tile + pad, h), min(left + tile + pad, w)
            with torch.no_grad():
                patch = model(x[:, :, t0:t1, l0:l1]).clamp(0, 1)
            ct, cl = (top - t0) * SCALE, (left - l0) * SCALE
            ph, pw = min(tile, h - top) * SCALE, min(tile, w - left) * SCALE
            out[:, :, top * SCALE : top * SCALE + ph, left * SCALE : left * SCALE + pw] = (
                patch[:, :, ct : ct + ph, cl : cl + pw]
            )

    arr = (out[0].permute(1, 2, 0).cpu().numpy() * 255).round().astype("uint8")
    return Image.fromarray(arr, "RGB")
