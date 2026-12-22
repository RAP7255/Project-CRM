"""Deterministic local text helpers used by Clarity's offline AI features.

Nothing in this module calls a network service. It provides tokenisation,
extractive summarisation, keyword extraction and lexicon-based sentiment so
the assistant remains useful when no external model is configured.
"""

from __future__ import annotations

import math
import re
from collections import Counter

WORD_RE = re.compile(r"[a-z0-9]+")
SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")

STOPWORDS = {
    "a", "about", "after", "again", "all", "also", "am", "an", "and", "any",
    "are", "as", "at", "be", "because", "been", "before", "being", "between",
    "both", "but", "by", "can", "could", "did", "do", "does", "doing", "done",
    "for", "from", "further", "had", "has", "have", "having", "he", "her",
    "here", "hers", "herself", "him", "himself", "his", "how", "i", "if", "in",
    "into", "is", "it", "its", "itself", "just", "me", "more", "most", "my",
    "myself", "no", "nor", "not", "now", "of", "off", "on", "once", "only",
    "or", "other", "our", "ours", "ourselves", "out", "over", "own", "please",
    "same", "she", "should", "so", "some", "such", "than", "that", "the",
    "their", "theirs", "them", "themselves", "then", "there", "these", "they",
    "this", "those", "through", "to", "too", "under", "until", "up", "very",
    "was", "we", "were", "what", "when", "where", "which", "while", "who",
    "whom", "why", "will", "with", "would", "you", "your", "yours",
    "yourself", "yourselves",
}

# Words that usually carry useful signal in a call transcript summary.
SIGNAL_WORDS = {
    "budget", "timeline", "deadline", "quarter", "decision", "approval",
    "stakeholder", "competitor", "need", "pain", "goal", "renewal",
    "integration", "security", "proposal", "quote", "contract", "pricing",
    "price", "cost", "objection", "risk", "concern", "next", "step",
    "send", "share", "schedule", "confirm", "review", "follow",
}

POSITIVE_WORDS = {
    "agree", "agreed", "approve", "approved", "budget", "clear", "confident",
    "excited", "good", "great", "happy", "helpful", "interested", "love",
    "positive", "ready", "recommend", "success", "useful", "win", "yes",
    "impressed", "looking", "forward", "opportunity", "priority",
}
NEGATIVE_WORDS = {
    "angry", "bad", "cancel", "cancelled", "competitor", "concern", "concerned",
    "costly", "delay", "delayed", "difficult", "disappointed", "expensive",
    "frustrated", "hesitant", "issue", "legal", "no", "objection", "postpone",
    "postponed", "problem", "reject", "rejected", "risky", "security", "slow",
    "unhappy", "worried", "worry", "blocked", "stalled",
}
POSITIVE_PHRASES = {
    "looking forward", "budget approved", "move forward", "ready to proceed",
    "good fit", "happy to", "very interested", "sounds good",
}
NEGATIVE_PHRASES = {
    "too expensive", "not ready", "no budget", "need approval", "not sure",
    "no time", "already using", "not now", "too costly", "out of budget",
    "concern about", "security concern", "legal review", "delay the",
}


def normalize_token(token: str) -> str:
    """Light, deterministic stemming for search and intent features."""

    if len(token) > 4 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def tokenize(text: str, *, remove_stopwords: bool = True) -> list[str]:
    tokens: list[str] = []
    for raw in WORD_RE.findall((text or "").lower()):
        if len(raw) < 2:
            continue
        token = normalize_token(raw)
        if remove_stopwords and token in STOPWORDS:
            continue
        tokens.append(token)
    return tokens


def split_sentences(text: str) -> list[str]:
    sentences: list[str] = []
    for chunk in SENTENCE_SPLIT.split((text or "").strip()):
        cleaned = " ".join(chunk.split()).strip()
        if len(cleaned) >= 2 and any(character.isalpha() for character in cleaned):
            sentences.append(cleaned)
    return sentences


def term_frequencies(tokens: list[str]) -> Counter[str]:
    return Counter(tokens)


def extract_key_phrases(text: str, limit: int = 6) -> list[str]:
    counts = Counter(token for token in tokenize(text) if len(token) > 3)
    return [token for token, _ in counts.most_common(limit)]


def extractive_summary(text: str, *, max_sentences: int = 3, max_chars: int = 1200) -> str:
    """Pick the most informative sentences while keeping their original order."""

    sentences = split_sentences(text)
    if not sentences:
        return "The notes are too short to summarize."
    if len(sentences) <= max_sentences:
        summary = " ".join(sentences)
        return summary[:max_chars]

    token_sets = [tokenize(sentence) for sentence in sentences]
    global_tf = Counter(token for tokens in token_sets for token in tokens)
    total_terms = max(sum(global_tf.values()), 1)
    scored: list[tuple[int, float]] = []
    for index, tokens in enumerate(token_sets):
        if not tokens:
            scored.append((index, 0.0))
            continue
        tf_score = sum(global_tf[token] / total_terms for token in tokens)
        density = tf_score / math.sqrt(len(tokens))
        signal_boost = 0.45 * sum(1 for token in tokens if token in SIGNAL_WORDS)
        position_boost = 0.6 if index == 0 else (0.15 if index == len(sentences) - 1 else 0.0)
        scored.append((index, density + signal_boost + position_boost))

    chosen: list[int] = [0]
    for index, _score in sorted(scored[1:], key=lambda item: item[1], reverse=True):
        if index not in chosen:
            chosen.append(index)
        if len(chosen) >= max_sentences:
            break
    if len(chosen) < max_sentences:
        for index in range(1, len(sentences)):
            if index not in chosen:
                chosen.append(index)
            if len(chosen) >= max_sentences:
                break
    chosen.sort()
    summary = " ".join(sentences[index] for index in chosen)
    return summary[:max_chars]


def sentiment_label(text: str) -> str:
    """Return a coarse positive, neutral or negative sentiment label."""

    lowered = " ".join((text or "").lower().split())
    tokens = tokenize(text)
    positives = sum(1 for token in tokens if token in POSITIVE_WORDS)
    negatives = sum(1 for token in tokens if token in NEGATIVE_WORDS)
    positives += 2 * sum(1 for phrase in POSITIVE_PHRASES if phrase in lowered)
    negatives += 2 * sum(1 for phrase in NEGATIVE_PHRASES if phrase in lowered)
    if positives == 0 and negatives == 0:
        return "neutral"
    score = (positives - negatives) / max(positives + negatives, 1)
    if score >= 0.25:
        return "positive"
    if score <= -0.25:
        return "negative"
    return "neutral"
