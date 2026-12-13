"""Character identification checks for a series.

Design notes, measured on a 4-page test comic (39 head crops, labels checked by eye):
  - Claude, given the registry descriptions, named 39/39 correctly.
  - Titan image embeddings (leave-one-out against the other panels) matched 36/39.
  - Embeddings could not group unknown characters (a character in disguise, a minor
    character); Claude grouped them 9/9 from one sheet of crops.
  - Unknown faces scored 0.82-0.87 against a known character of the same type, so an
    unknown is only suggested as a known one at 0.90 or more ("unknown_match_min").
So Claude's name is kept, the embedding is a cross-check that raises a flag, and
unknown characters are grouped by Claude (retro_comic/candidates.py).

Per panel this module adds to meta.json:
  characters[i].match = {"id", "score", "margin"} (embedding, known characters only)
  flags = [ ... ] human-readable reasons to review the panel
and returns the unknown-character crops for the candidate store.
"""
import numpy as np
from PIL import Image

from retro_comic.embed import embed

DEFAULTS = {"match_min": 0.80, "margin_min": 0.02, "unknown_match_min": 0.90}


def settings(comic):
    return {**DEFAULTS, **comic.series.registry.get("identify", {})}


def ref_vectors(series):
    """{character id: [unit vectors]} for every character with reference crops."""
    out = {}
    if not series.refs.exists():
        return out
    for d in sorted(p for p in series.refs.iterdir() if p.is_dir() and not p.name.startswith("_")):
        files = sorted(d.glob("*.png"))
        if files:
            out[d.name] = [embed(Image.open(f)) for f in files]
    return out


def score(v, refs):
    """Mean of the two best similarities per character, best id first."""
    sc = {cid: float(np.mean(sorted(float(v @ r) for r in rs)[-2:])) for cid, rs in refs.items()}
    return sorted(sc.items(), key=lambda kv: -kv[1])


def check_panel(comic, name, meta, refs):
    """Add match data and flags to one panel's meta. Return unknown-character crops."""
    cfg = settings(comic)
    known = comic.known_characters()
    panel = Image.open(comic.layers / name / "panel.png")
    flags, unknown = [], []
    for c in meta["characters"]:
        crop = panel.crop(tuple(c["head_box"]))
        if c["name"] in known or c["name"] == "narrator":
            if not refs:
                continue
            ranked = score(embed(crop), refs)
            (best, s1), s2 = ranked[0], (ranked[1][1] if len(ranked) > 1 else 0.0)
            c["match"] = {"id": best, "score": round(s1, 3), "margin": round(s1 - s2, 3)}
            if c["name"] in refs and best != c["name"] and s1 >= cfg["match_min"]:
                flags.append(f"{c['name']}: the face looks more like {best} (score {s1:.2f})")
            elif s1 < cfg["match_min"]:
                flags.append(f"{c['name']}: face match is weak (best {best}, score {s1:.2f})")
            elif s1 - s2 < cfg["margin_min"]:
                flags.append(f"{c['name']}: face match is uncertain (margin {s1 - s2:.3f})")
        else:
            if refs:
                ranked = score(embed(crop), refs)
                best, s1 = ranked[0]
                margin = s1 - (ranked[1][1] if len(ranked) > 1 else 0.0)
                if s1 >= cfg["unknown_match_min"] and margin >= cfg["margin_min"]:
                    c["match"] = {"id": best, "score": round(s1, 3), "margin": round(margin, 3)}
                    flags.append(f"{c['name']}: may be {best} (score {s1:.2f})")
            unknown.append({"label": c["name"], "gender": c.get("gender"), "age": c.get("age"),
                            "panel": name, "crop": crop})
    meta["flags"] = flags
    return unknown


def check_dialogue(comic, dlg, metas):
    """Flags per (panel, line index) from the text: wrong speaker signs."""
    chars = comic.characters["characters"]
    out = {}
    for p in dlg["panels"]:
        meta = metas[p["panel"]] if p["panel"] < len(metas) else {"characters": []}
        present = {c["name"] for c in meta["characters"]}
        for i, ln in enumerate(p["lines"]):
            spk, text, f = ln["speaker"], ln["text"], []
            own = [n for n in chars.get(spk, {}).get("names", []) if n in text]
            if own:
                f.append(f"{spk} says their own name ({own[0]}): the speaker may be wrong")
            if spk != "narrator" and present and spk not in present:
                f.append(f"{spk} speaks but is not found in this panel")
            if f:
                out[(p["panel"], i)] = f
    return out
