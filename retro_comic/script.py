"""Stage 2: automatic script.

For every panel, Claude reads the panel once (cached) and returns the characters,
their head positions, the bubbles in reading order with speaker and Hindi text,
the panel type and a sound effect. From that this stage writes:

  work/<name>/layers/<panel>/meta.json      camera and sound data for the renderer
  comics/<name>/dialogues/page_XX.json       the script, one file per page
  output/<name>/script_review.html           self-contained review page

A dialogue file with "reviewed": true is never overwritten. Edit the file, set the
flag, and re-run the render stage.
"""
import base64
import html
import io
import json
import re

from PIL import Image

from retro_comic.common import claude_vision_json, png_bytes

SCALE = 2  # Claude and the renderer work on the panel at 2x

PROMPT = """This is one panel of a 1990s Hindi children's comic, {w}x{h} pixels.
Known recurring characters:
{chars}
Other people (police, dacoits, villagers) may appear: name them other_<short_label>, for example other_police.

Return JSON only. Pixel coordinates are on THIS image (x right, y down).
{{
 "panel_type": "dialogue" | "action" | "establishing",
 "action": "one short sentence describing what happens",
 "sound_effect": "none" | "hit" | "whoosh" | "crash" | "footsteps" | "scream" | "horse",
 "characters": [
   {{"name": "<name>", "box": [x0,y0,x1,y1], "head_box": [x0,y0,x1,y1],
     "gender": "male" | "female", "age": "child" | "young" | "adult" | "old"}}
 ],
 "bubbles": [
   {{"kind": "speech" | "caption" | "thought" | "sfx",
     "box": [x0,y0,x1,y1],
     "speaker": "<name of the character the bubble TAIL points to; captions are narrator>",
     "text": "<the Devanagari text exactly as printed, joined into one line>"}}
 ]
}}
Rules:
- Follow each speech bubble's tail to find who speaks. Do not guess from position alone.
- List bubbles in the order a reader reads them (top to bottom, left to right).
- gender and age describe how the character looks in this panel; they choose the voice of other_ characters.
- Text printed in a rectangular box at a panel corner is a caption spoken by the narrator.
- Large hand-drawn sound words (for example आई!) are kind "sfx"."""


def _chars_text(comic):
    lines = []
    for k, v in comic.known_characters().items():
        called = f" Called: {', '.join(v['names'])}." if v.get("names") else ""
        lines.append(f"- {k} ({v['gender']}, {v['age']}): {v['description']}.{called}")
    return "\n".join(lines)


def panel_layout(comic, name):
    d = comic.layers / name
    d.mkdir(parents=True, exist_ok=True)
    big_p = d / "panel.png"
    if not big_p.exists():
        src = Image.open(comic.panels / f"{name}.png").convert("RGB")
        src.resize((src.width * SCALE, src.height * SCALE), Image.LANCZOS).save(big_p)
    cache = d / "layout_2x.json"
    if cache.exists():
        return json.loads(cache.read_text())
    big = Image.open(big_p).convert("RGB")
    lay = claude_vision_json(png_bytes(big), PROMPT.format(w=big.width, h=big.height, chars=_chars_text(comic)))
    cache.write_text(json.dumps(lay, ensure_ascii=False, indent=1))
    print(f"  {name}: {len(lay.get('characters', []))} characters, {len(lay.get('bubbles', []))} bubbles")
    return lay


def write_meta(comic, name, lay):
    d = comic.layers / name
    big = Image.open(d / "panel.png")
    ptype = lay.get("panel_type", "dialogue")
    meta = {"scale": SCALE, "size": [big.width, big.height], "panel_type": ptype,
            "action": lay.get("action", ""),
            "sound_effect": lay.get("sound_effect") or ("hit" if ptype == "action" else "none"),
            "characters": [{"name": c["name"], "head_box": [int(v) for v in c.get("head_box") or c["box"]],
                            "box": [int(v) for v in c["box"]],
                            "gender": c.get("gender"), "age": c.get("age")} for c in lay.get("characters", [])],
            "bubbles": [{"kind": b.get("kind"), "speaker": b.get("speaker"), "text": b.get("text"),
                         "box": [int(v) for v in b["box"]]} for b in lay.get("bubbles", [])]}
    (d / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))
    return meta


def dialogue_from_metas(page, metas):
    panels = []
    for i, m in enumerate(metas):
        lines = []
        for b in m["bubbles"]:
            txt = re.sub(r"\s+", " ", b.get("text") or "").strip()
            if b["kind"] == "sfx" or not txt:
                continue
            spk = "narrator" if b["kind"] == "caption" else (b.get("speaker") or "narrator")
            lines.append({"speaker": spk, "text": txt})
        panels.append({"panel": i, "lines": lines})
    return {"page": page, "reviewed": False, "source": "claude", "panels": panels}


def _thumb_b64(path):
    im = Image.open(path).convert("RGB")
    im.thumbnail((520, 520))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=72)
    return base64.b64encode(buf.getvalue()).decode()


def review_html(comic, pages, flags=None):
    flags = flags or {}
    rows = []
    for page, dlg in pages.items():
        state = "reviewed" if dlg.get("reviewed") else "needs review"
        rows.append(f"<h2>{page} <span class='src'>({state}, source: {html.escape(dlg.get('source', ''))})</span></h2>")
        for p in dlg["panels"]:
            name = f"{page}_panel_{p['panel']:02d}"
            meta = json.loads((comic.layers / name / "meta.json").read_text())
            pf = flags.get(page, {})
            lines = "".join(
                f"<tr><td class='spk'>{html.escape(l['speaker'])}</td><td>{html.escape(l['text'])}"
                + "".join(f"<div class='flag'>CHECK: {html.escape(x)}</div>" for x in pf.get((p['panel'], i), []))
                + "</td></tr>" for i, l in enumerate(p["lines"])) or "<tr><td colspan=2><i>no lines</i></td></tr>"
            lines = "".join(f"<div class='flag'>CHECK: {html.escape(x)}</div>" for x in meta.get("flags", [])) + \
                f"<table>{lines}</table>"
            rows.append(f"""<div class='panel'><img src='data:image/jpeg;base64,{_thumb_b64(comic.panels / (name + ".png"))}'>
<div class='info'><b>Panel {p['panel']}</b> &middot; {html.escape(meta['panel_type'])} &middot; sound: {html.escape(meta['sound_effect'])}
<div class='act'>{html.escape(meta['action'])}</div>{lines}</div></div>""")
    title = html.escape(comic.cfg.get("title", comic.name))
    doc = f"""<!DOCTYPE html><html><head><meta charset='utf-8'><title>Script review: {title}</title><style>
body{{font-family:-apple-system,Segoe UI,Arial,sans-serif;max-width:1150px;margin:24px auto;padding:0 20px;color:#1d1d1f;background:#fff}}
.panel{{display:flex;gap:18px;border-bottom:1px solid #ddd;padding:14px 0}} img{{width:360px;height:auto;border:1px solid #ccc}}
.info{{flex:1}} table{{border-collapse:collapse;margin-top:8px;width:100%}} td{{border:1px solid #ddd;padding:5px 8px;font-size:16px;vertical-align:top}}
.spk{{width:140px;font-family:monospace;font-size:13px;background:#f4f6f9}} .act{{color:#555;font-size:14px;margin-top:4px}} .src{{font-size:14px;color:#777;font-weight:normal}}
.flag{{background:#fff4d6;color:#5a4300;border-left:4px solid #e0a800;padding:3px 6px;margin:4px 0;font-size:14px}}
</style></head><body><h1>Script review: {title}</h1>
<p>Check each speaker and line against the panel. Edit <code>comics/{html.escape(comic.name)}/dialogues/page_XX.json</code>,
set <code>"reviewed": true</code>, then run the render stage again.</p>
{''.join(rows)}</body></html>"""
    comic.out.mkdir(parents=True, exist_ok=True)
    (comic.out / "script_review.html").write_text(doc)


def run(comic):
    comic.dialogues.mkdir(parents=True, exist_ok=True)
    done, flags, unknown = {}, {}, []
    refs = None
    if comic.series:
        from retro_comic.identify import ref_vectors
        refs = ref_vectors(comic.series)
    for page_path in comic.pages():
        page = page_path.stem
        names = sorted(p.stem for p in comic.panels.glob(f"{page}_panel_*.png"))
        metas = [write_meta(comic, n, panel_layout(comic, n)) for n in names]
        if comic.series:
            from retro_comic.identify import check_panel
            for n, m in zip(names, metas):
                unknown += check_panel(comic, n, m, refs)
                (comic.layers / n / "meta.json").write_text(json.dumps(m, ensure_ascii=False, indent=1))
        f = comic.dialogues / f"{page}.json"
        if f.exists() and json.loads(f.read_text()).get("reviewed"):
            dlg = json.loads(f.read_text())
        else:
            dlg = dialogue_from_metas(page, metas)
            f.write_text(json.dumps(dlg, ensure_ascii=False, indent=1))
        if comic.series:
            from retro_comic.identify import check_dialogue
            flags[page] = check_dialogue(comic, dlg, metas)
        n_flags = sum(len(m.get("flags", [])) for m in metas) + sum(len(v) for v in flags.get(page, {}).values())
        print(f"  {page}: {len(names)} panels, {sum(len(p['lines']) for p in dlg['panels'])} lines, {n_flags} checks")
        done[page] = dlg
    review_html(comic, done, flags)
    if comic.series:
        from retro_comic import candidates
        candidates.add_issue(comic.series, comic.issue, unknown)
        print(f"  unknown characters sent to the candidate store: {len(unknown)}")
    print(f"  review page: {comic.out / 'script_review.html'}")
