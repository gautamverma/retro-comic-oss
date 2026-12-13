"""Image embeddings for head crops (Amazon Titan Multimodal Embeddings on Bedrock).

Every call goes through common.bedrock_call, so it shares the Bedrock rate limit.
Vectors are cached on disk by the SHA-256 of the crop bytes, so a crop is embedded once.
"""
import base64
import hashlib
import json
import os

import numpy as np
from PIL import Image

from retro_comic.common import BEDROCK_REGION, WORK, _client, bedrock_call, png_bytes

EMBED_MODEL = os.environ.get("EMBED_MODEL", "amazon.titan-embed-image-v1")
EMBED_DIM = 1024
MIN_SIDE = 256  # small crops are upscaled before embedding
_CACHE = WORK / "embeddings" / EMBED_MODEL.replace(":", "_")


def prepare(crop):
    crop = crop.convert("RGB")
    s = MIN_SIDE / min(crop.size)
    if s > 1:
        crop = crop.resize((round(crop.width * s), round(crop.height * s)), Image.LANCZOS)
    return crop


def embed(crop):
    """Return a unit-length vector for one PIL image."""
    data = png_bytes(prepare(crop))
    key = hashlib.sha256(data).hexdigest()
    f = _CACHE / f"{key[:2]}" / f"{key}.npy"
    if f.exists():
        return np.load(f)
    body = {"inputImage": base64.b64encode(data).decode(),
            "embeddingConfig": {"outputEmbeddingLength": EMBED_DIM}}
    resp = bedrock_call(_client("bedrock-runtime", BEDROCK_REGION).invoke_model, modelId=EMBED_MODEL,
                        body=json.dumps(body), contentType="application/json")
    v = np.array(json.loads(resp["body"].read())["embedding"], np.float32)
    v /= np.linalg.norm(v) + 1e-9
    f.parent.mkdir(parents=True, exist_ok=True)
    np.save(f, v)
    return v
