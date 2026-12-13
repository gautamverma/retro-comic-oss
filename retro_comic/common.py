"""Paths, AWS clients and the Bedrock rate limit shared by every stage.

Bedrock rule: at most 1 request per second across ALL processes on this host.
A lock file holds the time of the last call, so parallel runs still share one rate.
"""
import base64
import fcntl
import io
import json
import os
import re
import time
import wave
from pathlib import Path

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
COMICS = ROOT / "comics"
WORK = ROOT / "work"
OUTPUT = ROOT / "output"

BEDROCK_REGION = os.environ.get("BEDROCK_REGION", "us-west-2")
POLLY_REGION = os.environ.get("POLLY_REGION", "us-east-1")
VISION_MODEL = os.environ.get("VISION_MODEL", "us.anthropic.claude-sonnet-5-5")
BEDROCK_MIN_GAP_S = float(os.environ.get("BEDROCK_MIN_GAP_S", "1"))

_LOCK = WORK / ".bedrock_rate.lock"
_cfg = Config(retries={"max_attempts": 1}, read_timeout=300)
_clients = {}


class Comic:
    """One comic project: comics/<name>/ (config, pages, reviewed dialogue),
    work/<name>/ (cache) and output/<name>/ (video, review page)."""

    def __init__(self, name):
        self.name = name
        self.dir = COMICS / name
        cfg_path = self.dir / "comic.json"
        if not cfg_path.exists():
            raise SystemExit(f"No comic config at {cfg_path}. Run: python -m retro_comic new {name}")
        self.cfg = json.loads(cfg_path.read_text())
        self.pages_dir = self.dir / "pages"
        self.dialogues = self.dir / "dialogues"
        self.work = WORK / name
        self.panels = self.work / "panels"
        self.layout = self.work / "layout"
        self.layers = self.work / "layers"
        self.audio = self.work / "audio"
        self.out = OUTPUT / name
        self.issue = self.cfg.get("issue", name)  # YYYY-MM, sets the publication order
        if not self.cfg.get("series"):
            raise SystemExit(f"{cfg_path} needs a \"series\" (a folder name under assets/series/)")
        self.series = Series(self.cfg["series"])
        src = self.series.registry_path
        self.characters = json.loads(json.dumps(self.series.registry))  # private copy
        # comic.json "cast" adds characters for this comic or overrides fields of shared ones
        for cname, fields in self.cfg.get("cast", {}).items():
            self.characters["characters"].setdefault(cname, {}).update(fields)
        from retro_comic.cast import check
        check(self.characters, f"{src} + {cfg_path}")

    def known_characters(self):
        """Characters Claude is told about: confirmed ones and this comic's cast, not candidates."""
        return {k: v for k, v in self.characters["characters"].items()
                if k != "narrator" and v.get("status", "recurring") != "candidate"}

    def pages(self):
        exts = {".jpg", ".jpeg", ".png"}
        return sorted(p for p in self.pages_dir.iterdir() if p.suffix.lower() in exts)


class Series:
    """A comic series: assets/series/<name>/registry.json (characters, git-tracked),
    assets/series/<name>/refs/<id>/*.png (reference head crops, not in git) and
    work/series/<name>/ (embedding cache, candidate store)."""

    def __init__(self, name):
        self.name = name
        self.dir = ROOT / "assets" / "series" / name
        self.registry_path = self.dir / "registry.json"
        if not self.registry_path.exists():
            raise SystemExit(f"No series registry at {self.registry_path}")
        self.registry = json.loads(self.registry_path.read_text())
        self.refs = self.dir / "refs"
        self.work = WORK / "series" / name
        self.out = OUTPUT / "series" / name

    def save(self):
        self.registry_path.write_text(json.dumps(self.registry, ensure_ascii=False, indent=2) + "\n")

    def issues(self):
        """Comic folders whose comic.json names this series, in publication order."""
        found = []
        for cfg in sorted(COMICS.glob("*/comic.json")):
            c = json.loads(cfg.read_text())
            if c.get("series") == self.name:
                found.append((c.get("issue", cfg.parent.name), cfg.parent.name))
        return [name for _, name in sorted(found)]


def _client(service, region):
    key = (service, region)
    if key not in _clients:
        _clients[key] = boto3.client(service, region_name=region, config=_cfg)
    return _clients[key]


def _wait_turn():
    """Block until BEDROCK_MIN_GAP_S has passed since the last Bedrock call by any process."""
    _LOCK.parent.mkdir(parents=True, exist_ok=True)
    with open(_LOCK, "a+") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        fh.seek(0)
        raw = fh.read().strip()
        last = float(raw) if raw else 0.0
        wait = BEDROCK_MIN_GAP_S - (time.time() - last)
        if wait > 0:
            time.sleep(wait)
        fh.seek(0)
        fh.truncate()
        fh.write(str(time.time()))
        fcntl.flock(fh, fcntl.LOCK_UN)


def bedrock_call(fn, *args, **kwargs):
    """Run one Bedrock API call under the shared rate limit, retrying on throttling."""
    delay = 10
    for attempt in range(6):
        _wait_turn()
        try:
            return fn(*args, **kwargs)
        except ClientError as e:
            code = e.response.get("Error", {}).get("Code", "")
            if code in ("ThrottlingException", "TooManyRequestsException", "ServiceUnavailableException"):
                print(f"  [bedrock] {code}, waiting {delay}s (attempt {attempt + 1})")
                time.sleep(delay)
                delay *= 2
                continue
            raise
    raise RuntimeError("Bedrock call failed after retries")


def claude_vision_json(png, prompt, max_tokens=4000):
    """Send one image + prompt to Claude on Bedrock and parse the first JSON object in the reply."""
    body = {
        "anthropic_version": "bedrock-2023-05-31",
        "max_tokens": max_tokens,
        "messages": [{
            "role": "user",
            "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                             "data": base64.b64encode(png).decode()}},
                {"type": "text", "text": prompt},
            ],
        }],
    }
    resp = bedrock_call(_client("bedrock-runtime", BEDROCK_REGION).invoke_model, modelId=VISION_MODEL,
                        body=json.dumps(body), contentType="application/json")
    blocks = json.loads(resp["body"].read())["content"]
    text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError(f"No JSON in model reply: {text[:300]}")
    return json.loads(m.group(0))


def polly_tts(text, voice_id, engine, out_path):
    """Hindi TTS with Amazon Polly to a 16 kHz mono WAV. Skips if the file already exists."""
    out_path = Path(out_path)
    if out_path.exists() and out_path.stat().st_size > 100:
        return out_path
    r = _client("polly", POLLY_REGION).synthesize_speech(
        Text=text, VoiceId=voice_id, Engine=engine, LanguageCode="hi-IN",
        OutputFormat="pcm", SampleRate="16000")
    pcm = r["AudioStream"].read()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(pcm)
    return out_path


def png_bytes(pil_img):
    buf = io.BytesIO()
    pil_img.save(buf, format="PNG")
    return buf.getvalue()
