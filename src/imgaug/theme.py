"""Shared look for the Gradio UIs.

Gradio 6's default renders every component label as a filled badge in the
primary hue. On a dark background that produces a page of bright purple chips
where the *labels* are the loudest thing on screen and the actual content —
the photographs — recedes behind them. For a tool whose whole job is judging
images, that is backwards.

So: labels become plain text, the page is pinned to light mode, and the
primary hue moves off purple onto something closer to the storefront's own
maroon. The images are then the brightest thing on the page, which is the
point.
"""

from __future__ import annotations

import gradio as gr

#: Pin to light. The tool is for judging photographs against a backdrop that
#: is usually cream or ivory, and a dark chrome shifts your perception of both
#: the product's colour and the backdrop's warmth. Deciding "is this matte
#: clean" against a near-black surround is not the same judgement as deciding
#: it against the page the customer will see.
FORCE_LIGHT = """
function() {
    const url = new URL(window.location);
    if (url.searchParams.get('__theme') !== 'light') {
        url.searchParams.set('__theme', 'light');
        window.location.replace(url.toString());
    }
}
"""

CSS = """
/* Labels as text, not badges. Gradio 6 fills them with the primary hue by
   default, which makes the labels louder than the photographs. */
.gradio-container span[data-testid="block-info"],
.gradio-container .block > label > span,
.gradio-container label > span:first-child,
.gradio-container .block-label,
.gradio-container .block-label span {
    background: none !important;
    background-color: transparent !important;
    color: #5b4636 !important;
    font-weight: 600 !important;
    font-size: 0.86rem !important;
    letter-spacing: 0.01em;
    padding: 0 0 0.35rem 0 !important;
    border: none !important;
    box-shadow: none !important;
    text-transform: none !important;
}

.gradio-container { max-width: 1500px !important; margin: 0 auto; }
.gradio-container .prose h1 { font-size: 1.6rem !important; margin-bottom: 0.15rem; }
.gradio-container .prose h3 { font-size: 1.05rem !important; }

/* Long absolute paths in a dropdown are unreadable; let them wrap. */
.gradio-container .wrap-inner, .gradio-container .single-select { white-space: normal !important; }

/* The gallery's own label sits absolutely over the top-left corner of the
   frame and carries its own background; the rule above only strips the
   colour, so it also needs its box removed. */
.gradio-container .block-label {
    border: none !important;
    backdrop-filter: none !important;
    top: 0.35rem !important;
    left: 0.5rem !important;
}

/* An empty gallery should not occupy half the page before there is anything
   in it. */
.thin-gallery { min-height: 0 !important; }

.note-box {
    background: #fdf6ec; border: 1px solid #e6d5bd; border-radius: 8px;
    padding: 0.6rem 0.85rem; font-size: 0.88rem; color: #5b4636;
}
"""


def theme() -> gr.themes.Base:
    return gr.themes.Soft(
        primary_hue=gr.themes.colors.rose,
        neutral_hue=gr.themes.colors.stone,
        font=("Segoe UI", "system-ui", "sans-serif"),
    )
