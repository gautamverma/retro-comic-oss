"""Stage 3: render the comic as a motion comic (approach A).

Inputs : work/<name>/layers/<panel>/panel.png + meta.json   (from the script stage)
         comics/<name>/dialogues/page_XX.json                (the reviewed script)
Output : output/<name>/<name>.mp4 (1920x1080, 24 fps) and <name>_report.json

  - title card cut from the printed title art (comic.json "title_card"), read by the narrator
  - one Polly hi-IN voice per character (series registry "voice"), pitch-shifted per role
  - camera eases toward the head of each speaker; bubbles always stay in frame
  - shake plus a synthesized sound effect on action panels
  - synthesized background music (tanpura-like drone + Bhupali-scale plucks), ducked under speech
  - crossfade between panels, fade through black between pages
"""
import hashlib
import json
import math
import time
import wave

import numpy as np
from PIL import Image, ImageFilter

from retro_comic.cast import voice_for
from retro_comic.common import polly_tts
from retro_comic.pronounce import respell

W, H, FPS = 1920, 1080, 24
SR = 16000
XFADE, PAGE_FADE, PAGE_GAP = 0.4, 0.5, 0.15


# ---------------------------------------------------------------- audio helpers
def read_wav(p):
    with wave.open(str(p)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768


def pitch(x, f):
    """Resample to change pitch (and length) by factor f. Small factors sound natural enough."""
    if abs(f - 1) < 1e-3:
        return x
    n = int(len(x) / f)
    return np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)


def write_wav(path, x):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())


def envelope(x, fps=FPS):
    hop = SR // fps
    n = max(1, len(x) // hop)
    rms = np.array([np.sqrt(np.mean(x[i * hop:(i + 1) * hop] ** 2) + 1e-9) for i in range(n)])
    rms = rms / (np.percentile(rms, 95) + 1e-6)
    return np.clip(np.convolve(rms, [0.25, 0.5, 0.25], "same"), 0, 1)


def smooth(a):
    return a * a * (3 - 2 * a)


# ---------------------------------------------------------------- camera
def camera(p, t, pw, ph):
    """Return (cx, cy, zoom). zoom 1 = whole panel fits the frame height."""
    meta = p["meta"]
    focus = {c["name"]: c for c in meta["characters"]}
    cx, cy, z = pw / 2, ph / 2, 1.0
    # gentle push-in over the whole panel
    z = 1.0 + 0.06 * (t / p["dur"])
    for e in p["events"]:
        c = focus.get(e["speaker"])
        if not c:
            continue
        a = 0.0
        if e["start"] - 0.5 <= t <= e["end"] + 0.3:
            a = smooth(min(1, (t - e["start"] + 0.5) / 0.8)) * smooth(min(1, (e["end"] + 0.3 - t) / 0.6))
        if a > 0:
            hx0, hy0, hx1, hy1 = c["head_box"]
            tx, ty = (hx0 + hx1) / 2, (hy0 + hy1) / 2
            cx += (tx - cx) * 0.35 * a
            cy += (ty - cy) * 0.25 * a
            z += 0.18 * a
    # keep every bubble readable: limit zoom and vertical pan to the text area
    bubbles = meta.get("bubbles") or []
    if bubbles:
        top = min(b["box"][1] for b in bubbles) - 15
        bot = max(b["box"][3] for b in bubbles) + 15
        z = min(z, ph / max(1, bot - top))
        half = ph / (2 * z)
        lo, hi = bot - half, top + half
        cy = (lo + hi) / 2 if lo > hi else min(max(cy, lo), hi)
    if meta.get("panel_type") == "action" and t < 0.6:
        amp = 10 * (1 - t / 0.6)
        cx += amp * math.sin(t * 90)
        cy += amp * math.cos(t * 70)
        z += 0.04 * (1 - t / 0.6)
    return cx, cy, z


def frame_from_panel(img, cx, cy, z, bg):
    """Place the panel on a 1920x1080 frame: fit height at zoom 1, then zoom around (cx, cy)."""
    pw, ph = img.size
    s = H / ph * z
    nw, nh = int(pw * s), int(ph * s)
    big = img.resize((nw, nh), Image.BICUBIC)
    ox = int(W / 2 - cx * s)
    oy = int(H / 2 - cy * s)
    # do not show empty space above/below the panel
    oy = min(0, max(H - nh, oy))
    frame = bg.copy()
    frame.paste(big, (ox, oy))
    return frame


def backdrop(panel):
    """Blurred, darkened copy of the panel for the side bars."""
    b = panel.resize((W, H)).filter(ImageFilter.GaussianBlur(30))
    return Image.blend(b, Image.new("RGB", (W, H), (20, 16, 12)), 0.55)



# ---------------------------------------------------------------- speech
def tts(comic, speaker, text, hint=None):
    voice, engine, f = voice_for(comic, speaker, hint)
    text = respell(comic, text)
    key = hashlib.sha1(f"{voice}|{engine}|{text}".encode()).hexdigest()[:12]
    raw = polly_tts(text, voice, engine, comic.audio / f"{voice}_{engine}_{key}.wav")
    return pitch(read_wav(raw), f)


# ---------------------------------------------------------------- sound effects
def _t(d):
    return np.arange(int(d * SR)) / SR


def _noise(n, smooth=1, seed=0):
    x = np.random.default_rng(seed).standard_normal(n).astype(np.float32)
    if smooth > 1:
        x = np.convolve(x, np.ones(smooth) / smooth, "same")
    return x / (np.abs(x).max() + 1e-6)


def sfx(kind):
    if kind == "hit":
        t = _t(0.35)
        thump = np.sin(2 * np.pi * (70 - 40 * t) * t) * np.exp(-t * 14)
        crack = _noise(len(t), 2, 1) * np.exp(-t * 60)
        return (0.9 * thump + 0.5 * crack).astype(np.float32)
    if kind == "whoosh":
        t = _t(0.7)
        env = np.sin(np.pi * t / t[-1]) ** 2
        return (_noise(len(t), 6, 2) * env * 0.6).astype(np.float32)
    if kind == "crash":
        t = _t(0.9)
        hit = sfx("hit")
        rattle = 0.6 * _noise(len(t), 1, 3) * np.exp(-t * 5)
        rattle[: len(hit)] += hit
        return rattle.astype(np.float32)
    if kind == "footsteps":
        out = np.zeros(int(1.0 * SR), np.float32)
        step = sfx("hit")[: int(0.12 * SR)] * 0.45
        for k in range(5):
            i = int(k * 0.19 * SR)
            out[i:i + len(step)] += step
        return out
    if kind == "horse":
        out = np.zeros(int(1.2 * SR), np.float32)
        t = _t(0.05)
        clop = (np.sin(2 * np.pi * 900 * t) * np.exp(-t * 90) * 0.5).astype(np.float32)
        for k in range(8):
            i = int((k * 0.15 + (0.05 if k % 2 else 0)) * SR)
            out[i:i + len(clop)] += clop
        return out
    return np.zeros(0, np.float32)


# ---------------------------------------------------------------- music
BHUPALI = [0, 2, 4, 7, 9]  # S R G P D, semitones above Sa


def _pluck(freq, dur, amp):
    t = _t(dur)
    x = sum((1 / k) * np.sin(2 * np.pi * k * freq * t) * np.exp(-t * (2.5 + 1.8 * k)) for k in range(1, 6))
    attack = np.minimum(1, t / 0.004)
    return (amp * x * attack).astype(np.float32)


def music(total, speech_mask):
    n = int(total * SR)
    out = np.zeros(n + SR * 3, np.float32)
    sa = 130.81  # C3
    # tanpura-like drone: Pa, Sa', Sa', Sa plucked in a 2.4 s cycle
    cycle = [sa * 1.5, sa * 2, sa * 2, sa]
    t, k = 0.0, 0
    while t < total:
        p = _pluck(cycle[k % 4], 2.4, 0.22)
        i = int(t * SR)
        out[i:i + len(p)] += p[: len(out) - i]
        t += 0.6
        k += 1
    # melody: slow random walk on the Bhupali scale, two octaves up, with rests
    rng = np.random.default_rng(7)
    deg, t = 0, 1.2
    while t < total - 1:
        if rng.random() < 0.72:
            deg = int(np.clip(deg + rng.choice([-2, -1, -1, 1, 1, 2]), -3, 7))
            octave, step = divmod(deg, 5)
            f = sa * 2 * 2 ** ((BHUPALI[step] + 12 * octave) / 12)
            p = _pluck(f, 1.2, 0.13)
            i = int(t * SR)
            out[i:i + len(p)] += p[: len(out) - i]
        t += rng.choice([0.5, 0.5, 1.0])
    out = out[:n]
    out /= np.abs(out).max() + 1e-6
    # duck under speech (smoothed mask), fade in and out
    k = int(0.25 * SR)
    duck = np.convolve(speech_mask[:n], np.ones(k) / k, "same")
    gain = 0.10 * (1 - 0.7 * np.clip(duck * 3, 0, 1))
    fade = np.minimum(1, np.minimum(np.arange(n) / (2 * SR), (n - np.arange(n)) / (2 * SR)))
    return (out * gain * fade).astype(np.float32)


# ---------------------------------------------------------------- timeline
def panel_plan(comic, name, lines):
    d = comic.layers / name
    meta = json.loads((d / "meta.json").read_text())
    kind = meta.get("sound_effect", "none")
    fx = sfx(kind) if meta.get("panel_type") == "action" or kind not in ("none", "scream") else np.zeros(0)
    t = 0.9 if len(fx) else 0.6
    events, clips = [], []
    if len(fx):
        clips.append((0.2, fx * 0.7))
    for ln in lines:
        hint = next((c for c in meta["characters"] if c["name"] == ln["speaker"]), None)
        x = tts(comic, ln["speaker"], ln["text"], hint)
        dur = len(x) / SR
        events.append({"speaker": ln["speaker"], "start": t, "end": t + dur, "env": envelope(x)})
        clips.append((t, x))
        t += dur + 0.35
    dur = max(t + 0.6, 2.6)
    return {"kind": "panel", "name": name, "dir": d, "meta": meta, "events": events, "clips": clips, "dur": dur}


def detected_title(comic, pad=2):
    """Title card from the page-layout call: the first page with title art."""
    for page_path in comic.pages():
        f = comic.layout / f"{page_path.stem}.json"
        lay = json.loads(f.read_text()) if f.exists() else {}
        box = lay.get("title_art")
        if box:
            w, h = Image.open(page_path).size
            x0, y0, x1, y1 = [int(v) for v in box]
            box = [max(0, x0 - pad), max(0, y0 - pad), min(w, x1 + pad), min(h, y1 + pad)]
            prefix = comic.series.registry.get("title_narration_prefix", "") if comic.series else ""
            text = " ".join(t for t in (prefix, lay.get("title_text")) if t)
            return {"page": page_path.name, "box": box, "narration": text}
    return None


def title_plan(comic):
    """Title card: a crop of the printed title art, read by the narrator. Optional."""
    tc = comic.cfg.get("title_card") or detected_title(comic)
    if not tc:
        return None
    page = comic.pages_dir / tc["page"]
    img = Image.open(page).convert("RGB").crop(tuple(tc["box"]))
    img = img.resize((img.width * 2, img.height * 2), Image.LANCZOS)
    text = tc.get("narration") or comic.cfg.get("title", "")
    clips = [(0.8, tts(comic, "narrator", text))] if text else []
    speech = len(clips[0][1]) / SR if clips else 2.0
    return {"kind": "title", "img": img, "events": [], "clips": clips, "dur": 0.8 + speech + 1.2,
            "meta": {"characters": [], "bubbles": []}}


def build(comic):
    segs, t = [], 0.0
    title = title_plan(comic)
    if title:
        title.update(start=0.0, fade_in=True, fade_out=True)
        segs.append(title)
        t = title["dur"] + PAGE_GAP
    for page_path in comic.pages():
        page = page_path.stem
        dlg = json.loads((comic.dialogues / f"{page}.json").read_text())
        for j, p in enumerate(dlg["panels"]):
            s = panel_plan(comic, f"{page}_panel_{p['panel']:02d}", p["lines"])
            s.update(start=t, fade_in=(j == 0), fade_out=(j == len(dlg["panels"]) - 1), page=page)
            segs.append(s)
            t += s["dur"] - (XFADE if j < len(dlg["panels"]) - 1 else -PAGE_GAP)
    return segs, segs[-1]["start"] + segs[-1]["dur"]


# ---------------------------------------------------------------- render
def run(comic):
    from moviepy.editor import AudioClip, VideoClip
    t0 = time.time()
    segs, total = build(comic)
    t_audio = time.time() - t0
    imgs, backs = {}, {}

    def seg_frame(i, lt):
        s = segs[i]
        if i not in imgs:
            imgs[i] = s["img"] if s["kind"] == "title" else Image.open(s["dir"] / "panel.png").convert("RGB")
            backs[i] = backdrop(imgs[i]) if s["kind"] == "panel" else Image.new("RGB", (W, H), (18, 14, 10))
            for k in [k for k in imgs if k < i - 2]:  # keep memory small
                imgs.pop(k), backs.pop(k)
        img = imgs[i]
        if s["kind"] == "title":
            cx, cy, z = img.width / 2, img.height / 2, 0.92 + 0.06 * lt / s["dur"]
        else:
            cx, cy, z = camera(s, lt, *img.size)
        f = np.asarray(frame_from_panel(img, cx, cy, z, backs[i]), np.float32)
        g = 1.0
        if s["fade_in"] and lt < PAGE_FADE:
            g = lt / PAGE_FADE
        if s["fade_out"] and lt > s["dur"] - PAGE_FADE:
            g = min(g, (s["dur"] - lt) / PAGE_FADE)
        return f * max(0.0, g)

    def make_frame(gt):
        act = [i for i, s in enumerate(segs) if s["start"] <= gt < s["start"] + s["dur"]]
        if not act:
            return np.zeros((H, W, 3), np.uint8)
        f = seg_frame(act[-1], gt - segs[act[-1]]["start"])
        if len(act) > 1:
            a = (gt - segs[act[-1]]["start"]) / XFADE
            f = seg_frame(act[-2], gt - segs[act[-2]]["start"]) * (1 - a) + f * a
        return f.clip(0, 255).astype(np.uint8)

    n = int((total + 1) * SR)
    voice = np.zeros(n, np.float32)
    mask = np.zeros(n, np.float32)
    for s in segs:
        for at, x in s["clips"]:
            i = int((s["start"] + at) * SR)
            voice[i:i + len(x)] += x[: n - i]
        for e in s["events"]:
            mask[int((s["start"] + e["start"]) * SR):int((s["start"] + e["end"]) * SR)] = 1
        if s["kind"] == "title":
            mask[int((s["start"] + 0.8) * SR):int((s["start"] + s["dur"] - 1.2) * SR)] = 1
    mix = np.clip(0.9 * voice + music(total + 1, mask), -1, 1)

    def make_audio(tt):
        idx = (np.asarray(tt) * SR).astype(int).clip(0, n - 1)
        v = mix[idx]
        return np.stack([v, v], axis=-1) if np.ndim(tt) else np.array([v, v])

    comic.out.mkdir(parents=True, exist_ok=True)
    out = comic.out / f"{comic.name}.mp4"
    clip = VideoClip(make_frame, duration=total).set_audio(AudioClip(make_audio, duration=total, fps=SR))
    clip.write_videofile(str(out), fps=FPS, codec="libx264", audio_codec="aac", audio_fps=44100,
                         bitrate="6M", threads=16, logger=None, preset="medium")
    report = {"video": str(out), "duration_s": round(total, 1), "panels": sum(1 for s in segs if s["kind"] == "panel"),
              "lines": sum(len(s["events"]) for s in segs), "tts_seconds": round(t_audio),
              "render_seconds": round(time.time() - t0 - t_audio)}
    (comic.out / f"{comic.name}_report.json").write_text(json.dumps(report, indent=1))
    print(json.dumps(report, indent=1))

