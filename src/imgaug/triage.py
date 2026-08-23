"""Triage assist — board item 5.

180 photographs need a human pass before anything new is published: roughly 20
carry another vendor's "Item No. / Price" watermark burned into the frame, and
6 show customers with recognisable faces. Neither is publishable.

**This module makes that pass fast. It does not make it automatic.** What it
produces is one self-contained HTML page of every photograph, grouped by
family, big enough to judge, with the things a machine *can* measure marked on
each. Every call is yours.

## Why there is no watermark detector here

There was one, briefly, and it is worth recording why it was removed rather
than left in looking useful.

First attempt: find text-shaped structure — runs of small, high-contrast,
similar-height blobs on a common baseline. It flagged **131 of 180**. Kundan
stones, beadwork and pom-poms are exactly that, so "looks like type" describes
most of the library.

Second attempt: find the *badge* the text sits on, on the theory that a solid
near-uniform rounded rectangle laid over a photograph is not something a
camera produces. Better — 26 of 180 — but checking them by eye showed the hits
were plain red cloth and bare walls, which are also flat.

Third attempt: require the flat region to be inset, with a step in brightness
at its border, since cloth runs off the edge of the frame and a badge does
not. That lost the clearest true positive (a price badge that happened to sit
against the frame edge) while keeping three false ones.

Three passes, each plausible, none usable. The reason is that the actual
signal is *semantic* — it is a price, in a language, meaning this is someone
else's listing — and every proxy for it is a property these photographs
already have in abundance. Doing it properly needs OCR, and there is none in
either environment.

A screen that is wrong in both directions is worse than no screen, because it
gets trusted for the first week and ignored afterwards — including on the ones
that matter. So: no score, no flag, no false confidence. The contact sheet
below shows every photograph at a size where a burned-in price is unmissable,
and a person clears 180 of them in a few minutes.

Faces are the same answer for a stronger reason: there is no face model here
(no cv2, no mediapipe, no facenet), and the obvious substitute is worse than
nothing on this set — skin-tone area cannot separate a customer's face from
the wrist that is wearing the bangles, which is what most of these photographs
are *of*.

What *is* measured is resolution, because that is a number rather than a
judgement, and 37 of the 180 fall below the floor that makes them renderable
at all.
"""

from __future__ import annotations

import base64
import html
import io
import json
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps

from . import library
from .config import THRESHOLDS


@dataclass
class Screened:
    sha: str
    filename: str
    family: str | None
    width: int
    height: int
    status: str
    reason: str | None = None

    @property
    def short_edge(self) -> int:
        return min(self.width, self.height) if self.width and self.height else 0

    @property
    def unrenderable(self) -> bool:
        return 0 < self.short_edge < THRESHOLDS.min_short_edge_reject

    @property
    def low(self) -> bool:
        return (
            THRESHOLDS.min_short_edge_reject
            <= self.short_edge
            < THRESHOLDS.min_short_edge_warn
        )


def screen(photos=None) -> list[Screened]:
    """Measure every photograph. Grouped by family, then filename."""
    photos = photos if photos is not None else list(library.load().values())
    out: list[Screened] = []
    for p in photos:
        try:
            im = ImageOps.exif_transpose(Image.open(p.path))
            w, h = im.size
        except Exception:
            w = h = 0
        out.append(Screened(p.sha, p.filename, p.family, w, h, p.status, p.reason))
    out.sort(key=lambda s: (s.family or "~unfiled", s.filename))
    return out


def _thumb_data_uri(path: Path, width: int = 400) -> str:
    im = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    im.thumbnail((width, width), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, format="WEBP", quality=76)
    return "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode()


def contact_sheet(out_path: Path | None = None, limit: int | None = None) -> Path:
    """One self-contained HTML page of every photograph.

    Self-contained because it must open straight off disk with no server, and
    because these thumbnails include the photographs that must never be
    published — a page referencing them by path would leak them the moment the
    file was shared or moved. Everything is inlined; the page makes no network
    request of any kind.

    Thumbnails are 400px rather than the usual contact-sheet postage stamp,
    because the whole job is spotting a burned-in price and a face, and
    neither survives being shrunk to 120px.
    """
    rows = screen()
    if limit:
        rows = rows[:limit]

    by_family: dict[str, list[Screened]] = {}
    for s in rows:
        by_family.setdefault(s.family or "unfiled", []).append(s)

    sections = []
    for fam, items in by_family.items():
        cards = []
        for s in items:
            p = library.get(s.sha)
            try:
                uri = _thumb_data_uri(p.path)
            except Exception:
                uri = ""
            flags = []
            if s.unrenderable:
                flags.append(f'<span class="flag bad">{s.short_edge}px — cannot render</span>')
            elif s.low:
                flags.append(f'<span class="flag warn">{s.short_edge}px</span>')
            if s.status != library.NEW:
                flags.append(f'<span class="flag done">{html.escape(s.status)}</span>')
            cards.append(
                f'<figure><img src="{uri}" alt="" loading="lazy">'
                f'<figcaption><code class="sha" title="click to copy">{html.escape(s.sha[:8])}</code>'
                f'<div>{"".join(flags)}</div></figcaption></figure>'
            )
        sections.append(
            f'<h2>{html.escape(fam)} <small>{len(items)}</small></h2>'
            f'<div class="grid">{"".join(cards)}</div>'
        )

    unrenderable = sum(1 for s in rows if s.unrenderable)
    doc = f"""<!doctype html><meta charset="utf-8">
<title>Triage contact sheet</title>
<style>
 body{{font:15px/1.55 system-ui,sans-serif;margin:26px;background:#faf7f2;color:#3a2c22}}
 h1{{font-size:1.5rem;margin:0 0 .3rem}}
 h2{{margin:34px 0 10px;font-size:1.1rem;text-transform:capitalize}}
 h2 small{{color:#8a7663;font-weight:400}}
 .lede{{max-width:62rem;color:#5b4636}}
 .lede b{{color:#8c2018}}
 .grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:16px}}
 figure{{margin:0;background:#fff;border:1px solid #e6d5bd;border-radius:9px;overflow:hidden}}
 img{{width:100%;height:250px;object-fit:contain;display:block;background:#f2ece3}}
 figcaption{{padding:8px 10px;font-size:12px;display:flex;justify-content:space-between;
             align-items:center;gap:6px;flex-wrap:wrap}}
 .flag{{display:inline-block;padding:1px 7px;border-radius:99px;font-size:11px}}
 .warn{{background:#fde8c8;color:#7a4a10}} .bad{{background:#fadbd8;color:#8c2018}}
 .done{{background:#dcecd9;color:#2c5c22}}
 code.sha{{font-size:11px;color:#6b5949;cursor:pointer;background:#f4efe7;
           padding:2px 5px;border-radius:4px}}
</style>
<h1>Triage contact sheet</h1>
<p class="lede">
 {len(rows)} photographs, grouped by family. Two things to look for, and
 <b>neither is flagged for you</b>:
</p>
<ol class="lede">
 <li><b>Another vendor's watermark</b> — a burned-in &ldquo;Item No.&rdquo; or
     price. Three different detectors were tried and all three were wrong in
     both directions; the signal is semantic and needs OCR, which is not
     available here. A wrong screen gets trusted for a week and ignored after,
     including on the ones that matter.</li>
 <li><b>A customer's face.</b> There is no face model in either environment,
     and skin-tone area cannot tell a face from the wrist wearing the bangles
     &mdash; which is what most of these are of.</li>
</ol>
<p class="lede">
 What <em>is</em> marked is resolution, because that is a measurement rather
 than a judgement: <b>{unrenderable}</b> are below the
 {THRESHOLDS.min_short_edge_reject}px floor and cannot be rendered at all
 until the originals come off the phone.
 <br><br>
 Click a hash to copy it, then:
 <code>python -m imgaug.library --reject &lt;sha8&gt; "reason"</code>
</p>
{''.join(sections)}
<script>
document.querySelectorAll('code.sha').forEach(function(el){{
  el.addEventListener('click', function(){{
    navigator.clipboard.writeText(el.textContent.trim());
    var old = el.textContent; el.textContent = 'copied';
    setTimeout(function(){{ el.textContent = old; }}, 700);
  }});
}});
</script>
"""
    out_path = out_path or (library.LIBRARY / "contact-sheet.html")
    out_path.write_text(doc, encoding="utf-8")
    return out_path


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(
        prog="imgaug.triage",
        description="Contact sheet for the human pass over the library. Measures; decides nothing.",
    )
    ap.add_argument("--sheet", action="store_true", help="write the HTML contact sheet")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    rows = screen()
    if a.json:
        print(json.dumps([vars(s) for s in rows], indent=2))
        return 0

    print(f"  {len(rows)} photographs")
    print(f"  {sum(1 for s in rows if s.unrenderable)} below the "
          f"{THRESHOLDS.min_short_edge_reject}px floor — cannot render")
    print(f"  {sum(1 for s in rows if s.low)} between the floor and "
          f"{THRESHOLDS.min_short_edge_warn}px — render with a warning")
    print()
    print("  Watermarks and faces are NOT screened. Three watermark detectors")
    print("  were tried and all three were wrong in both directions; the signal")
    print("  is semantic and needs OCR. There is no face model here either.")
    print(f"  The contact sheet is the tool — {len(rows)} photographs take a few minutes.")
    if a.sheet:
        p = contact_sheet(limit=a.limit)
        print(f"\n  contact sheet -> {p}")
    else:
        print("\n  (pass --sheet to write it)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
