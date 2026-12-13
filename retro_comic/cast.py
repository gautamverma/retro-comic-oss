"""Cast: who each character is, and which voice speaks for them.

Every character in the series registry (and any comic.json "cast" entry) must set
  "gender": "male" | "female"
  "age":    "child" | "young" | "adult" | "old"
The voice is picked from those two fields. An explicit "voice": [Polly voice, engine,
pitch factor] overrides the pick. Minor characters that Claude names other_<label>
get the gender and age Claude reports for them in the panel, else "other_default".

The cast stage writes one sample line per character to output/<name>/voices/ so the
voices can be checked before the full render.
"""
import hashlib
import json

from retro_comic.common import polly_tts
from retro_comic.pronounce import respell

GENDERS = ("male", "female")
AGES = ("child", "young", "adult", "old")

# Polly voices that speak hi-IN: Arjun is the only male voice; Kajal, Kiara are female.
# Pitch factor > 1 is higher (and slightly faster), < 1 is deeper.
VOICE_TABLE = {
    ("male", "child"): ["Arjun", "generative", 1.22],
    ("male", "young"): ["Arjun", "generative", 1.10],
    ("male", "adult"): ["Arjun", "generative", 1.00],
    ("male", "old"): ["Arjun", "generative", 0.86],
    ("female", "child"): ["Kiara", "generative", 1.14],
    ("female", "young"): ["Kiara", "generative", 1.04],
    ("female", "adult"): ["Kajal", "generative", 1.00],
    ("female", "old"): ["Kajal", "generative", 0.92],
}
SAMPLE_TEXT = "नमस्ते! मैं {name} हूं। यह मेरी आवाज़ है।"


def check(characters, source):
    """Fail early with one message listing every character with a missing or bad field."""
    errors = []
    entries = dict(characters["characters"])
    entries["other_default"] = characters.get("other_default", {})
    for name, c in entries.items():
        if c.get("gender") not in GENDERS:
            errors.append(f"{name}: gender must be one of {GENDERS}, got {c.get('gender')!r}")
        if c.get("age") not in AGES:
            errors.append(f"{name}: age must be one of {AGES}, got {c.get('age')!r}")
        v = c.get("voice")
        if v is not None and not (isinstance(v, list) and len(v) == 3):
            errors.append(f"{name}: voice must be [Polly voice, engine, pitch factor], got {v!r}")
    if errors:
        raise SystemExit(f"Cast errors in {source}:\n  " + "\n  ".join(errors))


PITCH_STEPS = [1.0, 1.08, 0.93, 1.15, 0.87, 1.22]  # multiplied with the bucket's base pitch


def lock_voices(series):
    """Give every core or recurring character without a voice a fixed one, and save it.
    Characters in the same gender and age bucket get different pitch steps, so they do
    not sound the same. A voice that is already set is never changed (one voice per
    character for the whole series)."""
    chars = series.registry["characters"]
    taken = {}
    for c in chars.values():
        if c.get("voice"):
            taken.setdefault(tuple(c["voice"][:2]), set()).add(round(c["voice"][2], 2))
    changed = []
    for name, c in chars.items():
        if c.get("voice") or c.get("status", "recurring") == "candidate":
            continue
        voice, engine, base = VOICE_TABLE[(c["gender"], c["age"])]
        used = taken.setdefault((voice, engine), set())
        for step in PITCH_STEPS:
            p = round(base * step, 2)
            if p not in used:
                break
        else:
            raise SystemExit(f"No free pitch step left for {name} ({voice}); set its voice by hand")
        used.add(p)
        c["voice"] = [voice, engine, p]
        changed.append(f"  {name}: {c['voice']}")
    if changed:
        series.save()
    return changed


def voice_for(comic, speaker, hint=None):
    """Return [voice, engine, pitch] for a speaker. hint is the panel's own record of an
    other_<label> character (gender and age read by Claude), when there is one."""
    chars = comic.characters["characters"]
    c = chars.get(speaker)
    if c is None:
        c = hint if hint and hint.get("gender") in GENDERS and hint.get("age") in AGES \
            else comic.characters["other_default"]
    if c.get("voice"):
        return c["voice"]
    # not locked: take the bucket's first pitch step that no locked character uses
    voice, engine, base = VOICE_TABLE[(c["gender"], c["age"])]
    used = {round(o["voice"][2], 2) for o in chars.values()
            if o.get("voice") and tuple(o["voice"][:2]) == (voice, engine)}
    for step in PITCH_STEPS:
        p = round(base * step, 2)
        if p not in used:
            return [voice, engine, p]
    return [voice, engine, base]


def run(comic):
    out = comic.out / "voices"
    out.mkdir(parents=True, exist_ok=True)
    from retro_comic.render import pitch, read_wav, write_wav  # render imports cast
    rows = []
    entries = dict(comic.characters["characters"])
    entries["other_default"] = comic.characters["other_default"]
    for name, c in entries.items():
        voice, engine, f = voice_for(comic, name)
        text = c.get("sample_line") or SAMPLE_TEXT.format(name=c.get("display_name", name))
        text = respell(comic, text)
        key = hashlib.sha1(text.encode()).hexdigest()[:8]
        raw = polly_tts(text, voice, engine, comic.audio / f"sample_{voice}_{engine}_{name}_{key}.wav")
        write_wav(out / f"{name}.wav", pitch(read_wav(raw), f))
        source = ("locked" if comic.series else "voice override") if c.get("voice") else f"{c['gender']}, {c['age']}"
        rows.append(f"  {name:<14} {voice} {engine} x{f:<5} ({source})")
    print("\n".join(rows))
    print(f"  samples: {out}")
    (out / "cast.json").write_text(json.dumps({n: voice_for(comic, n) for n in entries}, indent=1))
