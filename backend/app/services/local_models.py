"""Load and run Clarity's small offline model artifacts.

Artifacts are plain JSON files trained by
``backend/scripts/train_local_models.py``. Loading is deliberately defensive:
a missing, corrupt or incompatible artifact returns ``None`` and callers fall
back to rules. Runtime inference is pure Python and needs no GPU, model server
or API key.
"""

from __future__ import annotations

import json
import logging
import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.services.local_text import tokenize

logger = logging.getLogger(__name__)

ARTIFACT_DIR = Path(__file__).resolve().parent.parent / "ai_artifacts"

INTENT_ARTIFACT = "copilot_intent_v1.json"
LEAD_SCORE_ARTIFACT = "lead_score_model_v1.json"
DEAL_RISK_ARTIFACT = "deal_risk_model_v1.json"

LOCAL_NLP_PROVIDER = "clarity-local-nlp"
LOCAL_NLP_VERSION = "1.0.0"
LOCAL_DRAFT_PROVIDER = "clarity-context-draft"
LOCAL_DRAFT_VERSION = "1.0.0"
LOCAL_SEARCH_PROVIDER = "clarity-local-search"
LOCAL_SEARCH_VERSION = "1.0.0"
LOCAL_EMBEDDING_PROVIDER = "clarity-onnx-embeddings"
LOCAL_EMBEDDING_VERSION = "1.0.0"

LEAD_FEATURES = (
    "has_email",
    "is_contacted",
    "is_qualified",
    "recent_activity",
    "has_activity",
    "activity_depth",
)

DEAL_RISK_FEATURES = (
    "budget_unknown",
    "formal_tender",
    "source_relationship",
    "source_marketing",
    "source_unknown",
    "deal_type_solution",
    "deal_type_maintenance",
    "existing_client",
)


@dataclass(frozen=True)
class LocalModelInfo:
    name: str
    version: str
    kind: str
    engine: str
    available: bool
    samples: int | None = None
    metrics: dict | None = None
    dataset: str | None = None
    source: str | None = None
    license: str | None = None


@lru_cache(maxsize=16)
def _read_artifact(path_str: str, modified_ns: int) -> dict | None:
    del modified_ns
    try:
        with open(path_str, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, ValueError) as error:
        logger.warning("Could not load local AI artifact %s: %s", path_str, error)
        return None
    return payload if isinstance(payload, dict) else None


def artifact_path(filename: str) -> Path:
    return ARTIFACT_DIR / filename


def load_artifact(filename: str) -> dict | None:
    path = artifact_path(filename)
    try:
        modified = path.stat().st_mtime_ns
    except OSError:
        return None
    payload = _read_artifact(str(path), modified)
    if payload is None:
        return None
    if not isinstance(payload.get("version"), str) or not isinstance(payload.get("name"), str):
        logger.warning("Ignoring local AI artifact with invalid metadata: %s", path)
        return None
    return payload


def clear_model_cache() -> None:
    _read_artifact.cache_clear()


def artifact_info(filename: str) -> LocalModelInfo:
    payload = load_artifact(filename)
    if not payload:
        return LocalModelInfo(
            name=filename.replace(".json", ""),
            version="unavailable",
            kind="unknown",
            engine="none",
            available=False,
        )
    training = payload.get("training") if isinstance(payload.get("training"), dict) else {}
    return LocalModelInfo(
        name=str(payload.get("name")),
        version=str(payload.get("version")),
        kind=str(payload.get("model_type") or payload.get("kind") or "unknown"),
        engine=f"{payload.get('name')}@{payload.get('version')}",
        available=True,
        samples=training.get("samples") if isinstance(training.get("samples"), int) else None,
        metrics=training.get("metrics") if isinstance(training.get("metrics"), dict) else None,
        dataset=training.get("dataset") if isinstance(training.get("dataset"), str) else None,
        source=training.get("source") if isinstance(training.get("source"), str) else None,
        license=training.get("license") if isinstance(training.get("license"), str) else None,
    )


def _sigmoid(value: float) -> float:
    if value >= 0:
        exponent = math.exp(-min(value, 60.0))
        return 1.0 / (1.0 + exponent)
    exponent = math.exp(max(value, -60.0))
    return exponent / (1.0 + exponent)


def _softmax(scores: dict[str, float]) -> dict[str, float]:
    if not scores:
        return {}
    maximum = max(scores.values())
    exponentials = {label: math.exp(value - maximum) for label, value in scores.items()}
    total = sum(exponentials.values())
    return {label: value / total for label, value in exponentials.items()}


def predict_logistic(filename: str, features: dict[str, float]) -> dict | None:
    artifact = load_artifact(filename)
    if not artifact:
        return None
    try:
        feature_names = list(artifact["features"])
        coefficients = [float(value) for value in artifact["coefficients"]]
        intercept = float(artifact["intercept"])
        if len(feature_names) != len(coefficients):
            raise ValueError("feature and coefficient lengths differ")
    except (KeyError, TypeError, ValueError) as error:
        logger.warning("Ignoring malformed local AI model %s: %s", filename, error)
        return None
    linear = intercept + sum(
        coefficient * float(features.get(name, 0.0))
        for name, coefficient in zip(feature_names, coefficients)
    )
    probability = _sigmoid(linear)
    name = str(artifact.get("name", filename.replace(".json", "")))
    version = str(artifact.get("version", "1.0.0"))
    return {
        "probability": probability,
        "score": round(probability * 100),
        "engine": f"{name}@{version}",
        "provider": name,
        "model_version": version,
    }


def predict_intent(question: str) -> dict | None:
    artifact = load_artifact(INTENT_ARTIFACT)
    if not artifact:
        return None
    try:
        labels = [str(label) for label in artifact["labels"]]
        priors = {str(key): float(value) for key, value in artifact["class_log_prior"].items()}
        word_log_prob = {
            str(label): {str(token): float(value) for token, value in table.items()}
            for label, table in artifact["word_log_prob"].items()
        }
    except (KeyError, TypeError, ValueError) as error:
        logger.warning("Ignoring malformed intent model: %s", error)
        return None
    tokens = tokenize(question)
    scores: dict[str, float] = {}
    for label in labels:
        score = priors.get(label, 0.0)
        table = word_log_prob.get(label, {})
        for token in tokens:
            value = table.get(token)
            if value is not None:
                score += value
        scores[label] = score
    probabilities = _softmax(scores)
    if not probabilities:
        return None
    label, confidence = max(probabilities.items(), key=lambda item: item[1])
    name = str(artifact.get("name", "clarity-copilot-intent"))
    version = str(artifact.get("version", "1.0.0"))
    return {
        "intent": label,
        "confidence": float(confidence),
        "engine": f"{name}@{version}",
        "provider": name,
        "model_version": version,
    }


def score_lead_model(features: dict[str, float]) -> dict | None:
    return predict_logistic(LEAD_SCORE_ARTIFACT, features)


def score_deal_risk_model(features: dict[str, float]) -> dict | None:
    return predict_logistic(DEAL_RISK_ARTIFACT, features)


def local_model_status() -> list[dict]:
    result: list[dict] = []
    for filename in (INTENT_ARTIFACT, LEAD_SCORE_ARTIFACT, DEAL_RISK_ARTIFACT):
        info = artifact_info(filename)
        result.append(
            {
                "name": info.name,
                "version": info.version,
                "kind": info.kind,
                "engine": info.engine,
                "available": info.available,
                "samples": info.samples,
                "metrics": info.metrics,
                "dataset": info.dataset,
                "source": info.source,
                "license": info.license,
            }
        )
    result.append(
        {
            "name": LOCAL_SEARCH_PROVIDER,
            "version": LOCAL_SEARCH_VERSION,
            "kind": "tfidf_cosine",
            "engine": f"{LOCAL_SEARCH_PROVIDER}@{LOCAL_SEARCH_VERSION}",
            "available": True,
            "samples": None,
            "metrics": None,
            "dataset": None,
            "source": None,
            "license": None,
        }
    )
    return result
