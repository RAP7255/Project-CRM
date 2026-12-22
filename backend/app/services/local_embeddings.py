"""Optional local ONNX sentence embeddings.

This module never downloads anything. It only activates when the optional
runtime packages (``numpy``, ``onnxruntime``, ``tokenizers``) are installed and
``AI_EMBEDDING_MODEL_DIR`` points to a local directory containing a
``tokenizer.json`` and ``model.onnx``. Any failure returns ``None`` so search
falls back to the built-in TF-IDF ranker.
"""

from __future__ import annotations

import logging
import os
from functools import lru_cache
from pathlib import Path

from app.services.local_models import LOCAL_EMBEDDING_PROVIDER, LOCAL_EMBEDDING_VERSION

logger = logging.getLogger(__name__)


def model_directory() -> Path | None:
    configured = (os.getenv("AI_EMBEDDING_MODEL_DIR") or "").strip()
    if not configured:
        return None
    directory = Path(configured)
    if not (directory / "tokenizer.json").is_file() or not (directory / "model.onnx").is_file():
        return None
    return directory


def embedding_status() -> dict:
    directory = model_directory()
    available = False
    if directory is not None:
        try:
            available = _load_session(str(directory)) is not None
        except Exception:  # noqa: BLE001 - optional dependency
            available = False
    return {
        "name": LOCAL_EMBEDDING_PROVIDER,
        "version": LOCAL_EMBEDDING_VERSION,
        "kind": "onnx_sentence_embeddings",
        "engine": f"onnx-embeddings@{LOCAL_EMBEDDING_VERSION}",
        "available": available,
        "samples": None,
        "metrics": None,
        "model_dir": str(directory) if directory else None,
    }


@lru_cache(maxsize=2)
def _load_session(model_dir: str):
    try:
        import numpy  # noqa: F401
        import onnxruntime
        from tokenizers import Tokenizer
    except Exception:  # noqa: BLE001 - optional packages are not installed
        return None
    try:
        tokenizer = Tokenizer.from_file(str(Path(model_dir) / "tokenizer.json"))
        tokenizer.enable_truncation(max_length=256)
        tokenizer.enable_padding()
        session = onnxruntime.InferenceSession(
            str(Path(model_dir) / "model.onnx"), providers=["CPUExecutionProvider"]
        )
        input_names = {item.name for item in session.get_inputs()}
        return tokenizer, session, input_names
    except Exception as error:  # noqa: BLE001 - corrupt/unsupported optional model
        logger.warning("Could not load optional embedding model from %s: %s", model_dir, error)
        return None


def embed_texts(texts: list[str]) -> list[list[float]] | None:
    """Return one unit-normalised embedding per text, or ``None`` when unavailable."""

    if not texts:
        return []
    directory = model_directory()
    if directory is None:
        return None
    loaded = _load_session(str(directory))
    if loaded is None:
        return None
    tokenizer, session, input_names = loaded
    try:
        import numpy as np

        encodings = tokenizer.encode_batch(texts)
        ids = np.array([encoding.ids for encoding in encodings], dtype=np.int64)
        mask = np.array([encoding.attention_mask for encoding in encodings], dtype=np.int64)
        feeds: dict[str, object] = {}
        for name in input_names:
            if name == "input_ids":
                feeds[name] = ids
            elif name == "attention_mask":
                feeds[name] = mask
            elif name == "token_type_ids":
                feeds[name] = np.zeros_like(ids)
        if "input_ids" not in feeds:
            return None
        output_name = session.get_outputs()[0].name
        raw = session.run([output_name], feeds)[0]
        vectors = np.asarray(raw, dtype=np.float32)
        if vectors.ndim == 3:
            weights = mask[:, :, None].astype(np.float32)
            vectors = (vectors * weights).sum(axis=1) / np.clip(weights.sum(axis=1), 1e-6, None)
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        vectors = vectors / np.clip(norms, 1e-6, None)
        return vectors.astype(float).tolist()
    except Exception as error:  # noqa: BLE001 - never break search
        logger.warning("Optional local embedding inference failed: %s", error)
        return None
