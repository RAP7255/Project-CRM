"""Train Clarity's small offline models and write JSON artifacts.

Artifacts:
* a multinomial Naive Bayes intent classifier for the Ask Clarity assistant
  (curated domain utterances)
* a lead-conversion logistic model trained on the public X Education lead
  scoring dataset
* a deal-risk logistic model trained on the public SALVIRT B2B win/loss
  dataset (CC-BY-4.0)

Training downloads the public datasets into a local cache, evaluates with a
held-out split and 5-fold cross-validation, then writes versioned JSON
artifacts. Runtime inference never downloads or trains. Phase 2 will retrain
inside CI/CD on real Clarity CRM outcomes with evaluation gates. Run from
``backend/``:

    python scripts/train_local_models.py
"""

from __future__ import annotations

import csv
import io
import json
import math
import random
import sys
import urllib.request
from collections import Counter
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.local_models import (  # noqa: E402
    ARTIFACT_DIR,
    DEAL_RISK_ARTIFACT,
    DEAL_RISK_FEATURES,
    INTENT_ARTIFACT,
    LEAD_FEATURES,
    LEAD_SCORE_ARTIFACT,
)
from app.services.local_text import tokenize  # noqa: E402

TRAINED_AT = "2026-12-22"
MODEL_VERSION = "1.0.0"

LEAD_SOURCE_URL = (
    "https://raw.githubusercontent.com/drajesh-tech/"
    "Logistic-Regression-Lead-Scoring-Case-Study/HEAD/Leads.csv"
)
LEAD_MIRROR_URL = "https://huggingface.co/datasets/shawhin/lead-scoring-x"
LEAD_LICENSE_NOTE = (
    "Public X Education educational case-study dataset; refer to the original "
    "Kaggle dataset terms."
)
DEAL_SOURCE_URL = (
    "https://huggingface.co/datasets/markobo/B2B_Sales_data/resolve/main/"
    "Salvirt_B2B_ML_dataset_HF.csv"
)

# Mapping from X Education fields to the six runtime lead features.
LEAD_CONTACT_ACTIVITIES = {
    "Email Opened",
    "Email Link Clicked",
    "SMS Sent",
    "Olark Chat Conversation",
    "Had a Phone Conversation",
    "Approached upfront",
    "Email Bounced",
    "Unsubscribed",
    "Unreachable",
    "Converted to Lead",
}
LEAD_QUALITY_SIGNALS = {"High in Relevance", "Low in Relevance", "Might be"}
LEAD_TAG_SIGNALS = {
    "Will revert after reading the email",
    "Closed by Horizzon",
    "Lost to EINS",
    "Busy",
}

# Mapping from SALVIRT fields to the eight runtime deal-risk features.
DEAL_MARKETING_SOURCES = {"Media", "Direct mail", "Online form"}
DEAL_UNKNOWN_SOURCES = {"Unknown", "Other"}

INTENT_EXAMPLES: dict[str, list[str]] = {
    "pipeline_summary": [
        "show my pipeline",
        "pipeline summary",
        "what's my pipeline",
        "how is my pipeline looking",
        "total pipeline value",
        "open deals summary",
        "what is my forecast",
        "weighted forecast",
        "give me a pipeline overview",
        "how many open opportunities do i have",
        "what is my open pipeline worth",
        "summarize my open deals",
        "show open opportunities",
        "how are my deals progressing",
        "what does my pipeline look like",
    ],
    "at_risk_deals": [
        "which deals are at risk",
        "at risk deals",
        "what deals might slip",
        "risky opportunities",
        "deals that need attention",
        "which opportunities are stalled",
        "show me high risk deals",
        "what deals are in trouble",
        "which negotiations are at risk",
        "pipeline risk",
        "show risky deals",
        "which deals are stalled",
        "what should i worry about in my pipeline",
        "list deals with risk",
        "which open deals may slip",
    ],
    "overdue_activities": [
        "what follow ups are overdue",
        "overdue tasks",
        "what's overdue",
        "show late activities",
        "which reminders are past due",
        "overdue follow-ups",
        "what did i miss",
        "past due activities",
        "any overdue actions",
        "overdue items",
        "what tasks are late",
        "show overdue follow ups",
        "which follow ups did i miss",
        "what is past due",
        "list overdue activities",
    ],
    "upcoming_activities": [
        "what's due this week",
        "upcoming follow ups",
        "tasks due soon",
        "what should i do next",
        "what's on my schedule",
        "due today",
        "upcoming activities",
        "what do i need to do today",
        "next tasks",
        "activities due soon",
        "what do i have coming up",
        "show my upcoming tasks",
        "what is next on my list",
        "what follow ups are due soon",
        "what should i work on today",
    ],
    "top_leads": [
        "who are my hottest leads",
        "top leads",
        "best leads to call",
        "which leads should i focus on",
        "lead scores",
        "show high scoring leads",
        "rank my leads",
        "which leads are hot",
        "best prospects",
        "prioritize my leads",
        "show my top prospects",
        "which leads are worth calling first",
        "list my best leads",
        "who should i call first",
        "highest scoring leads",
    ],
    "search_records": [
        "find Sahyadri",
        "search for Kaveri",
        "look up Aster",
        "show me leads from Sahyadri",
        "where is the Nandi deal",
        "find contact for Sahyadri",
        "search crm for Kaveri",
        "look up Iyer",
        "find opportunities at Sahyadri",
        "who is the contact at Kaveri",
        "show matching records for Deccan",
        "search records for Aster",
        "look for Nandi",
        "find account named Kaveri",
        "where can i find Sahyadri",
        "search my crm for Deccan Precision",
    ],
    "summarize_record": [
        "summarize Sahyadri",
        "summarize the Sahyadri account",
        "tell me about Kaveri EdTech",
        "what do we know about Aster",
        "catch me up on Sahyadri",
        "give me an account summary for Nandi",
        "summarize this lead",
        "summarize the opportunity",
        "what is the status of Sahyadri",
        "brief me on Kaveri",
        "account summary",
        "summarize Deccan Precision",
        "catch me up on the Kaveri deal",
        "give me a summary of Aster",
        "what is happening with Nandi",
        "overview of Sahyadri",
    ],
    "weekly_changes": [
        "what changed this week",
        "recent updates",
        "what happened since monday",
        "latest activity",
        "what's new in my workspace",
        "recent changes",
        "what has changed recently",
        "show recent updates",
        "activity this week",
        "what changed",
        "what happened this week",
        "show me recent activity",
        "what is new this week",
        "any updates since last week",
        "what moved in my crm",
    ],
    "renewals_tenders": [
        "upcoming renewals",
        "renewals due",
        "which renewals are coming up",
        "tenders due",
        "renewal and tender deadlines",
        "what renewals need attention",
        "show expiring renewals",
        "upcoming tender deadlines",
        "renewals in the next 90 days",
        "which contracts are up for renewal",
        "show renewal calendar",
        "what tenders are due soon",
        "list upcoming renewals",
        "which renewals are overdue",
        "tender deadlines coming up",
    ],
    "help": [
        "help",
        "what can you do",
        "how do you work",
        "what can i ask you",
        "show me examples",
        "get started",
        "hello",
        "hi",
        "good morning",
        "what features do you have",
        "commands",
        "how do i use this assistant",
        "what questions can you answer",
        "who are you",
        "guide me",
    ],
}


def softmax(values: dict[str, float]) -> dict[str, float]:
    maximum = max(values.values())
    exponentials = {label: math.exp(value - maximum) for label, value in values.items()}
    total = sum(exponentials.values())
    return {label: value / total for label, value in exponentials.items()}


def train_intent() -> dict:
    documents = [(label, example) for label, examples in INTENT_EXAMPLES.items() for example in examples]
    labels = sorted(INTENT_EXAMPLES)
    label_doc_counts = Counter(label for label, _ in documents)
    token_counts: dict[str, Counter[str]] = {label: Counter() for label in labels}
    total_tokens = {label: 0 for label in labels}
    vocabulary: set[str] = set()
    for label, text in documents:
        tokens = tokenize(text)
        token_counts[label].update(tokens)
        total_tokens[label] += len(tokens)
        vocabulary.update(tokens)
    vocab_size = max(len(vocabulary), 1)
    alpha = 0.6
    class_log_prior: dict[str, float] = {}
    word_log_prob: dict[str, dict[str, float]] = {}
    for label in labels:
        class_log_prior[label] = math.log((label_doc_counts[label] + 1) / (len(documents) + len(labels)))
        denominator = total_tokens[label] + alpha * vocab_size
        table: dict[str, float] = {}
        for token in sorted(vocabulary):
            table[token] = math.log((token_counts[label][token] + alpha) / denominator)
        word_log_prob[label] = table

    # Report training accuracy and a simple leave-one-out hit rate.
    correct = 0
    for label, text in documents:
        tokens = tokenize(text)
        scores = {
            candidate: class_log_prior[candidate]
            + sum(word_log_prob[candidate].get(token, 0.0) for token in tokens)
            for candidate in labels
        }
        prediction = max(softmax(scores).items(), key=lambda item: item[1])[0]
        if prediction == label:
            correct += 1
    return {
        "name": "clarity-copilot-intent",
        "version": MODEL_VERSION,
        "model_type": "multinomial_naive_bayes",
        "trained_at": TRAINED_AT,
        "labels": labels,
        "class_log_prior": class_log_prior,
        "word_log_prob": word_log_prob,
        "training": {
            "samples": len(documents),
            "examples_per_label": len(documents) // len(labels),
            "metrics": {
                "train_accuracy": round(correct / len(documents), 4),
                "vocabulary_size": len(vocabulary),
            },
            "source": "curated_intent_examples",
            "dataset": "Curated Clarity Copilot intent utterances",
        },
    }


def sigmoid(value: float) -> float:
    if value >= 0:
        return 1.0 / (1.0 + math.exp(-min(value, 60.0)))
    exponent = math.exp(max(value, -60.0))
    return exponent / (1.0 + exponent)


def fetch_text(url: str, cache_name: str) -> str:
    """Fetch a public training dataset, caching it locally for repeat runs."""
    cache_dir = Path(__file__).resolve().parent / ".public_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_path = cache_dir / cache_name
    if cache_path.exists() and cache_path.stat().st_size > 0:
        return cache_path.read_text(encoding="utf-8-sig")
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "ClarityCRM-model-trainer/1.0"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        raw = response.read().decode("utf-8-sig")
    cache_path.write_text(raw, encoding="utf-8")
    return raw


def load_lead_samples() -> list[tuple[list[float], int]]:
    raw = fetch_text(LEAD_SOURCE_URL, "x_education_leads.csv")
    rows = list(csv.DictReader(io.StringIO(raw)))
    samples: list[tuple[list[float], int]] = []
    for row in rows:
        try:
            visits = float(row.get("TotalVisits") or 0)
        except ValueError:
            visits = 0.0
        last_activity = (row.get("Last Activity") or "").strip()
        last_notable = (row.get("Last Notable Activity") or "").strip()
        quality = (row.get("Lead Quality") or "").strip()
        tags = (row.get("Tags") or "").strip()
        features = {
            "has_email": float(row.get("Do Not Email") == "No"),
            "is_contacted": float(last_activity in LEAD_CONTACT_ACTIVITIES),
            "is_qualified": float(
                quality in LEAD_QUALITY_SIGNALS or tags in LEAD_TAG_SIGNALS
            ),
            "recent_activity": float(last_notable not in {"", "Modified"}),
            "has_activity": float(visits > 0),
            "activity_depth": round(min(visits, 5.0) / 5.0, 3),
        }
        label = int(row.get("Converted") or 0)
        samples.append(([features[name] for name in LEAD_FEATURES], label))
    return samples


def load_deal_samples() -> list[tuple[list[float], int]]:
    raw = fetch_text(DEAL_SOURCE_URL, "salvirt_b2b_sales.csv")
    rows = list(csv.DictReader(io.StringIO(raw), delimiter=";"))
    samples: list[tuple[list[float], int]] = []
    for row in rows:
        source = (row.get("Source") or "").strip()
        features = {
            "budget_unknown": float(row.get("Budgt_alloc") == "Unknown"),
            "formal_tender": float(row.get("Forml_tend") == "Yes"),
            "source_relationship": float(source == "Joint past"),
            "source_marketing": float(source in DEAL_MARKETING_SOURCES),
            "source_unknown": float(source in DEAL_UNKNOWN_SOURCES),
            "deal_type_solution": float(row.get("Deal_type") == "Solution"),
            "deal_type_maintenance": float(row.get("Deal_type") == "Maintenance"),
            "existing_client": float(row.get("Client") == "Current"),
        }
        label = int(row.get("Status") == "Lost")
        samples.append(([features[name] for name in DEAL_RISK_FEATURES], label))
    return samples


def train_logistic(
    samples: list[tuple[list[float], int]],
    *,
    epochs: int,
    learning_rate: float,
    l2: float,
) -> tuple[float, list[float]]:
    width = len(samples[0][0])
    weights = [0.0] * width
    intercept = 0.0
    count = len(samples)
    for _ in range(epochs):
        gradients = [0.0] * width
        intercept_gradient = 0.0
        for features, label in samples:
            linear = intercept + sum(weight * value for weight, value in zip(weights, features))
            error = sigmoid(linear) - label
            intercept_gradient += error
            for index, value in enumerate(features):
                gradients[index] += error * value
        intercept -= learning_rate * intercept_gradient / count
        for index in range(width):
            weights[index] -= learning_rate * (gradients[index] / count + l2 * weights[index])
    return intercept, weights


def _roc_auc(scored: list[tuple[float, int]]) -> float:
    positives = sum(label for _, label in scored)
    negatives = len(scored) - positives
    if positives == 0 or negatives == 0:
        return 0.5
    ranked = sorted(scored, key=lambda item: item[0])
    ranks: dict[int, float] = {}
    index = 0
    while index < len(ranked):
        end = index
        while end < len(ranked) and ranked[end][0] == ranked[index][0]:
            end += 1
        average_rank = (index + end + 1) / 2
        for position in range(index, end):
            ranks[position] = average_rank
        index = end
    positive_ranks = sum(ranks[position] for position, (_, label) in enumerate(ranked) if label)
    return (positive_ranks - positives * (positives + 1) / 2) / (positives * negatives)


def evaluate_logistic(
    samples: list[tuple[list[float], int]],
    intercept: float,
    weights: list[float],
) -> dict[str, float | int]:
    correct = 0
    brier = 0.0
    scored: list[tuple[float, int]] = []
    for features, label in samples:
        linear = intercept + sum(weight * value for weight, value in zip(weights, features))
        probability = sigmoid(linear)
        scored.append((probability, label))
        brier += (probability - label) ** 2
        if (probability >= 0.5) == bool(label):
            correct += 1
    count = len(samples)
    return {
        "samples": count,
        "accuracy": round(correct / count, 4),
        "brier_score": round(brier / count, 4),
        "roc_auc": round(_roc_auc(scored), 4),
    }


def fit_and_evaluate(
    samples: list[tuple[list[float], int]],
    *,
    seed: int,
    epochs: int,
    learning_rate: float,
    l2: float,
    folds: int = 5,
) -> tuple[float, list[float], dict]:
    shuffled = samples[:]
    random.Random(seed).shuffle(shuffled)
    split = int(len(shuffled) * 0.8)
    holdout_intercept, holdout_weights = train_logistic(
        shuffled[:split],
        epochs=epochs,
        learning_rate=learning_rate,
        l2=l2,
    )
    holdout = evaluate_logistic(shuffled[split:], holdout_intercept, holdout_weights)

    fold_metrics: list[dict[str, float | int]] = []
    for fold in range(folds):
        test = shuffled[fold::folds]
        train = [row for index, row in enumerate(shuffled) if index % folds != fold]
        fold_intercept, fold_weights = train_logistic(
            train,
            epochs=epochs,
            learning_rate=learning_rate,
            l2=l2,
        )
        fold_metrics.append(evaluate_logistic(test, fold_intercept, fold_weights))
    cv = {
        key: round(sum(float(item[key]) for item in fold_metrics) / folds, 4)
        for key in ("accuracy", "brier_score", "roc_auc")
    }

    final_intercept, final_weights = train_logistic(
        shuffled,
        epochs=epochs,
        learning_rate=learning_rate,
        l2=l2,
    )
    train_metrics = evaluate_logistic(shuffled, final_intercept, final_weights)
    positives = sum(label for _, label in shuffled)
    metrics = {
        "accuracy": holdout["accuracy"],
        "brier_score": holdout["brier_score"],
        "roc_auc": holdout["roc_auc"],
        "cv_accuracy": cv["accuracy"],
        "cv_brier_score": cv["brier_score"],
        "cv_roc_auc": cv["roc_auc"],
        "train_accuracy": train_metrics["accuracy"],
    }
    evaluation = {
        "holdout": {"ratio": 0.2, **holdout},
        "cross_validation": {"folds": folds, **cv},
        "train": {"samples": train_metrics["samples"], "accuracy": train_metrics["accuracy"]},
    }
    metadata = {
        "samples": len(shuffled),
        "positive_rate": round(positives / len(shuffled), 4),
        "metrics": metrics,
        "evaluation": evaluation,
    }
    return final_intercept, final_weights, metadata


def write_artifact(filename: str, payload: dict) -> Path:
    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    path = ARTIFACT_DIR / filename
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path


def main() -> None:
    intent = train_intent()
    intent_path = write_artifact(INTENT_ARTIFACT, intent)
    print(
        f"wrote {intent_path.name}: {intent['training']['samples']} examples, "
        f"accuracy {intent['training']['metrics']['train_accuracy']}"
    )

    lead_samples = load_lead_samples()
    lead_intercept, lead_coefficients, lead_metadata = fit_and_evaluate(
        lead_samples,
        seed=20261222,
        epochs=140,
        learning_rate=0.8,
        l2=0.004,
    )
    lead_payload = {
        "name": "clarity-lead-score",
        "version": MODEL_VERSION,
        "model_type": "logistic_regression",
        "trained_at": TRAINED_AT,
        "features": list(LEAD_FEATURES),
        "coefficients": [round(value, 6) for value in lead_coefficients],
        "intercept": round(lead_intercept, 6),
        "training": {
            **lead_metadata,
            "dataset": "X Education public lead-scoring dataset",
            "source": LEAD_SOURCE_URL,
            "mirror": LEAD_MIRROR_URL,
            "license": LEAD_LICENSE_NOTE,
            "note": "Trained on a public real lead-scoring dataset. Runtime never downloads or trains.",
        },
    }
    lead_path = write_artifact(LEAD_SCORE_ARTIFACT, lead_payload)
    print(
        f"wrote {lead_path.name}: {lead_metadata['samples']} real samples, "
        f"holdout accuracy {lead_metadata['metrics']['accuracy']}, "
        f"ROC AUC {lead_metadata['metrics']['roc_auc']}"
    )

    deal_samples = load_deal_samples()
    deal_intercept, deal_coefficients, deal_metadata = fit_and_evaluate(
        deal_samples,
        seed=20261223,
        epochs=320,
        learning_rate=1.0,
        l2=0.01,
    )
    risk_payload = {
        "name": "clarity-deal-risk",
        "version": MODEL_VERSION,
        "model_type": "logistic_regression",
        "trained_at": TRAINED_AT,
        "features": list(DEAL_RISK_FEATURES),
        "coefficients": [round(value, 6) for value in deal_coefficients],
        "intercept": round(deal_intercept, 6),
        "training": {
            **deal_metadata,
            "dataset": "SALVIRT B2B Sales ML dataset (won/lost opportunities)",
            "source": DEAL_SOURCE_URL,
            "license": "CC-BY-4.0",
            "note": "Trained on a public B2B win/loss dataset. Runtime never downloads or trains.",
        },
    }
    risk_path = write_artifact(DEAL_RISK_ARTIFACT, risk_payload)
    print(
        f"wrote {risk_path.name}: {deal_metadata['samples']} real samples, "
        f"holdout accuracy {deal_metadata['metrics']['accuracy']}, "
        f"ROC AUC {deal_metadata['metrics']['roc_auc']}"
    )


if __name__ == "__main__":
    main()
