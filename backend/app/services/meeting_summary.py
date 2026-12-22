"""Turn call notes into a short summary, objections, next actions, and tasks.

The local NLP pipeline below always produces a usable result without an
external model. It uses extractive sentence ranking, signal-word scoring and
lexicon sentiment, with pattern extraction for objections/actions. When an
external model is configured, it may improve wording, but it never creates
tasks on its own and it never decides who can read the call.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.models.activity import Activity, ActivityType
from app.models.lead import Lead
from app.models.opportunity import Opportunity
from app.models.user import User
from app.schemas.ai import MeetingSummaryResponse, TaskLink
from app.services.ai_insights import iso_utc
from app.services.ai_provider import generate_json
from app.services.local_models import LOCAL_NLP_PROVIDER, LOCAL_NLP_VERSION
from app.services.local_text import extractive_summary, sentiment_label

SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")
ACTION_PATTERN = re.compile(
    r"\b("
    r"follow up|follow-up|send|share|schedule|book|call|email|demo|proposal|"
    r"quote|contract|introduce|connect|review|confirm|prepare|update|"
    r"check in|next step|action item|will send|will share|will call|"
    r"need to|needs to|should"
    r")\b",
    re.IGNORECASE,
)
OBJECTION_PATTERN = re.compile(
    r"\b("
    r"too expensive|expensive|price|pricing|cost|budget|not now|later|"
    r"no time|concern|competitor|already using|need approval|approval|"
    r"contract|legal|security|integration|renewal|cancel|risk|hesitant|"
    r"not sure|issue|problem|delay|postpone|not ready"
    r")\b",
    re.IGNORECASE,
)
KEY_POINT_PATTERN = re.compile(
    r"\b("
    r"budget|timeline|deadline|quarter|decision|approval|stakeholder|"
    r"competitor|current|using|need|pain|goal|team|users|seats|renewal|"
    r"integration|security|demo|proposal|quote|contract|next step|"
    r"january|february|march|april|may|june|july|august|september|"
    r"october|november|december|\d"
    r")\b",
    re.IGNORECASE,
)
CUE_PATTERN = re.compile(
    r"\b("
    r"priority|important|must|require|required|requirement|expect|expected|"
    r"plan|planning|decide|decision|agree|agreed|risk|blocker|issue|"
    r"timeline|budget|approval|next step|deadline"
    r")\b",
    re.IGNORECASE,
)


def _unique(values: list[str], limit: int) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        cleaned = " ".join(value.split()).strip(" -–—?\t")
        if len(cleaned) < 8:
            continue
        key = cleaned.casefold()
        if key in seen:
            continue
        seen.add(key)
        result.append(cleaned[:400])
        if len(result) >= limit:
            break
    return result


def _sentences(transcript: str) -> list[str]:
    return _unique(SENTENCE_SPLIT.split(transcript), limit=80)


def _rules(transcript: str) -> tuple[str, list[str], list[str], list[str]]:
    sentences = _sentences(transcript)
    summary = extractive_summary(transcript, max_sentences=3, max_chars=1200)
    if not summary:
        summary = "The call notes are too short to summarize."

    key_points = [sentence for sentence in sentences if KEY_POINT_PATTERN.search(sentence)]
    # Prefer sentences with stronger business cues, otherwise keep top sentences.
    cue_scored = sorted(
        key_points,
        key=lambda sentence: len(CUE_PATTERN.findall(sentence)),
        reverse=True,
    )
    key_points = cue_scored if key_points else sentences[:3]

    objections = [sentence for sentence in sentences if OBJECTION_PATTERN.search(sentence)]
    next_actions = [sentence for sentence in sentences if ACTION_PATTERN.search(sentence)]

    if not next_actions and objections:
        next_actions = ["Send a written response to the main objection and confirm the next step."]
    if not next_actions:
        next_actions = ["Send a recap and confirm the next step."]

    return (
        summary,
        _unique(key_points, 4),
        _unique(objections, 5),
        _unique(next_actions, 5),
    )


def analyze_call_transcript(transcript: str) -> dict:
    """Run the local NLP pipeline and return every structured field."""

    summary, key_points, objections, next_actions = _rules(transcript)
    return {
        "summary": summary,
        "key_points": key_points,
        "objections": objections,
        "next_actions": next_actions,
        "sentiment": sentiment_label(transcript),
    }


def _clean_model_list(value, limit: int) -> list[str]:
    if not isinstance(value, list):
        return []
    return _unique([str(item) for item in value if str(item).strip()], limit)


def _model_summary(transcript: str) -> tuple[dict | None, str | None]:
    generated, provider = generate_json(
        "You are a sales call analyst. Reply with JSON only: "
        '{"summary": "two or three sentences", '
        '"key_points": ["short fact"], '
        '"objections": ["customer concern"], '
        '"next_actions": ["short action"]}. '
        "Use only facts from the transcript. Never invent names, dates, or promises. "
        "If something is not stated, leave that list empty.",
        f"Call transcript:\n{transcript[:12000]}",
        max_tokens=800,
    )
    return generated, provider


def summarize_call(
    db: Session,
    user: User,
    transcript: str,
    *,
    lead: Lead | None = None,
    opportunity: Opportunity | None = None,
    create_tasks: bool = False,
    task_due_at: datetime | None = None,
    now: datetime | None = None,
) -> MeetingSummaryResponse:
    now = now or datetime.utcnow()
    local = analyze_call_transcript(transcript)
    summary = local["summary"]
    key_points = local["key_points"]
    objections = local["objections"]
    next_actions = local["next_actions"]
    sentiment = local["sentiment"]
    provider: str | None = LOCAL_NLP_PROVIDER
    model_version: str | None = LOCAL_NLP_VERSION

    generated, external_provider = _model_summary(transcript)
    if not generated:
        external_provider = None
    if generated:
        model_summary = generated.get("summary")
        model_points = _clean_model_list(generated.get("key_points"), 4)
        model_objections = _clean_model_list(generated.get("objections"), 5)
        model_actions = _clean_model_list(generated.get("next_actions"), 5)
        if isinstance(model_summary, str) and model_summary.strip():
            summary = " ".join(model_summary.split())[:1200]
            if model_points:
                key_points = model_points
            if model_objections:
                objections = model_objections
            if model_actions:
                next_actions = model_actions
            provider = external_provider
            model_version = None
        else:
            external_provider = None

    recommended = next_actions[0] if next_actions else "Send a recap and confirm the next step."
    tasks: list[TaskLink] = []
    if create_tasks:
        due = _naive_utc(task_due_at) if task_due_at else now + timedelta(days=2)
        for action in next_actions[:3]:
            subject = f"Follow up: {action}"[:255]
            existing = (
                db.query(Activity)
                .filter(
                    Activity.owner_id == user.id,
                    Activity.type == ActivityType.TASK,
                    Activity.subject == subject,
                    Activity.is_completed.is_(False),
                )
                .first()
            )
            if existing:
                tasks.append(
                    TaskLink(
                        id=existing.id,
                        subject=existing.subject,
                        due_at=iso_utc(existing.due_at),
                        link=f"/activities?activity={existing.id}",
                        created=False,
                    )
                )
                continue
            task = Activity(
                type=ActivityType.TASK,
                subject=subject,
                description="Created from a call summary. Review and confirm before sending.",
                due_at=due,
                owner_id=user.id,
                lead_id=lead.id if lead else None,
                opportunity_id=opportunity.id if opportunity else None,
                next_action=action,
                interaction_at=now,
            )
            db.add(task)
            db.flush()
            tasks.append(
                TaskLink(
                    id=task.id,
                    subject=task.subject,
                    due_at=iso_utc(task.due_at),
                    link=f"/activities?activity={task.id}",
                )
            )

    return MeetingSummaryResponse(
        summary=summary,
        key_points=key_points,
        objections=objections,
        next_actions=next_actions,
        recommended_follow_up=recommended,
        tasks=tasks,
        lead_id=lead.id if lead else None,
        opportunity_id=opportunity.id if opportunity else None,
        sentiment=sentiment,
        source="rules+llm" if external_provider else "rules",
        provider=provider,
        model_version=model_version,
    )


def _naive_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)
