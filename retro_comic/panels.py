"""Stage 1: cut each page into panels.

Claude reads the page layout (one call per page, cached), then OpenCV snaps each edge
to the black panel border and steps inside it, so no art from the next panel bleeds in.
"""
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from retro_comic.common import claude_vision_json, png_bytes

LAYOUT_PROMPT = """This is a scanned comic page, {w}x{h} pixels.
List every comic panel (a framed picture with a black border). Do not include the page title art
or page numbers unless they are inside a framed panel.
Return JSON only:
{{"panels": [{{"reading_order": 0, "box": [x0, y0, x1, y1]}}, ...],
  "title_art": [x0, y0, x1, y1] or null,
  "title_text": "<story title in Devanagari as printed>" or null}}
"title_art" is the printed series logo and story title outside the panels (for example a mascot
head, the series name and the story name). Cover all of it. Use null when the page has none.
Coordinates are pixels on this image, x to the right, y down. Reading order is left-to-right,
top-to-bottom as a reader of this comic would follow it."""


def snap_box(gray, box, search=35):
    """Snap each edge of an approximate box to the strongest dark border line nearby,
    then step inside the border."""
    h, w = gray.shape
    dark = (gray < 100).astype(np.float32)
    x0, y0, x1, y1 = [int(v) for v in box]

    def best_line(axis, pos, a, b):
        lo, hi = max(0, pos - search), min((h if axis == 0 else w) - 1, pos + search)
        best, best_score = pos, -1.0
        for p in range(lo, hi + 1):
            seg = dark[p, a:b] if axis == 0 else dark[a:b, p]
            score = float(seg.mean()) if len(seg) else 0.0
            if score > best_score:
                best, best_score = p, score
        return best

    span_x = (x0 + (x1 - x0) // 6, x1 - (x1 - x0) // 6)
    span_y = (y0 + (y1 - y0) // 6, y1 - (y1 - y0) // 6)
    ty, by = best_line(0, y0, *span_x), best_line(0, y1, *span_x)
    lx, rx = best_line(1, x0, *span_y), best_line(1, x1, *span_y)

    def step_in(axis, p, direction, a, b):
        for k in range(0, 20):
            q = p + direction * k
            if not (0 <= q < (h if axis == 0 else w)):
                break
            seg = dark[q, a:b] if axis == 0 else dark[a:b, q]
            if seg.mean() < 0.35:
                return q + direction * 2
        return p + direction * 6

    return (step_in(1, lx, +1, *span_y), step_in(0, ty, +1, *span_x),
            step_in(1, rx, -1, *span_y), step_in(0, by, -1, *span_x))


def page_layout(page_bgr, cache):
    if cache.exists():
        return json.loads(cache.read_text())
    h, w = page_bgr.shape[:2]
    img = Image.fromarray(cv2.cvtColor(page_bgr, cv2.COLOR_BGR2RGB))
    layout = claude_vision_json(png_bytes(img), LAYOUT_PROMPT.format(w=w, h=h))
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(layout, indent=1))
    return layout


def extract_page(comic, page_path):
    """Write work/<name>/panels/<page>_panel_NN.png and a debug overlay. Returns the boxes."""
    stem = Path(page_path).stem
    out = comic.panels
    if (out / f"{stem}_panels_debug.jpg").exists():
        return sorted(out.glob(f"{stem}_panel_*.png"))
    page = cv2.imread(str(page_path))
    layout = page_layout(page, comic.layout / f"{stem}.json")
    gray = cv2.cvtColor(page, cv2.COLOR_BGR2GRAY)
    boxes = [snap_box(gray, p["box"]) for p in sorted(layout["panels"], key=lambda p: p["reading_order"])]
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for i, (x0, y0, x1, y1) in enumerate(boxes):
        p = out / f"{stem}_panel_{i:02d}.png"
        cv2.imwrite(str(p), page[y0:y1, x0:x1])
        paths.append(p)
    dbg = page.copy()
    for i, (x0, y0, x1, y1) in enumerate(boxes):
        cv2.rectangle(dbg, (x0, y0), (x1, y1), (0, 0, 255), 3)
        cv2.putText(dbg, str(i), (x0 + 10, y0 + 40), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (0, 0, 255), 3)
    cv2.imwrite(str(out / f"{stem}_panels_debug.jpg"), dbg)
    print(f"  {stem}: {len(boxes)} panels")
    return paths


def run(comic):
    for page in comic.pages():
        extract_page(comic, page)
