"""Permission-scoped local record search.

The default engine is a deterministic TF-IDF cosine ranker implemented in pure
Python, with optional local ONNX sentence embeddings when the optional runtime
and model directory are present. Every document is loaded through the same
owner/activity visibility filters as the rest of the CRM, so search can never
surface another team's records, private notes, or encrypted chat messages.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.core.access import apply_activity_visibility, apply_owner_scope
from app.models.activity import Activity
from app.models.company import Company
from app.models.contact import Contact
from app.models.lead import Lead
from app.models.opportunity import Opportunity
from app.models.user import User
from app.schemas.ai import AISearchResponse, AISearchResult
from app.services.local_embeddings import embed_texts, embedding_status
from app.services.local_models import LOCAL_SEARCH_PROVIDER, LOCAL_SEARCH_VERSION
from app.services.local_text import tokenize

WORD_RE = re.compile(r"[a-z0-9]+")
MAX_DOCUMENTS_PER_KIND = 500


@dataclass(frozen=True)
class _Document:
    kind: str
    id: int
    title: str
    subtitle: str
    content: str
    link: str


def _value(value) -> str:
    return value.value if hasattr(value, "value") else str(value or "")


def _activity_scope(db: Session, user: User):
    query = apply_owner_scope(db.query(Activity), Activity.owner_id, db, user)
    return apply_activity_visibility(query, Activity, user)


def accessible_company_ids(db: Session, user: User, leads=None, contacts=None, opportunities=None, activities=None) -> set[int]:
    """Companies visible only through records the caller can already read."""

    if leads is None:
        leads = apply_owner_scope(
            db.query(Lead).filter(Lead.is_archived.is_(False)), Lead.owner_id, db, user
        ).limit(MAX_DOCUMENTS_PER_KIND).all()
    if contacts is None:
        contacts = apply_owner_scope(
            db.query(Contact), Contact.owner_id, db, user
        ).limit(MAX_DOCUMENTS_PER_KIND).all()
    if opportunities is None:
        opportunities = apply_owner_scope(
            db.query(Opportunity), Opportunity.owner_id, db, user
        ).limit(MAX_DOCUMENTS_PER_KIND).all()
    if activities is None:
        activities = _activity_scope(db, user).limit(MAX_DOCUMENTS_PER_KIND).all()
    ids: set[int] = set()
    for record in (*leads, *contacts, *opportunities, *activities):
        company_id = getattr(record, "company_id", None)
        if company_id:
            ids.add(company_id)
    return ids


def get_accessible_record(db: Session, user: User, kind: str, record_id: int):
    """Load one record if and only if the caller's scope allows reading it."""

    if kind == "lead":
        return apply_owner_scope(
            db.query(Lead).filter(Lead.id == record_id, Lead.is_archived.is_(False)),
            Lead.owner_id,
            db,
            user,
        ).first()
    if kind == "contact":
        return apply_owner_scope(
            db.query(Contact).filter(Contact.id == record_id), Contact.owner_id, db, user
        ).first()
    if kind == "opportunity":
        return apply_owner_scope(
            db.query(Opportunity).filter(Opportunity.id == record_id),
            Opportunity.owner_id,
            db,
            user,
        ).first()
    if kind == "company":
        if record_id not in accessible_company_ids(db, user):
            return None
        return db.get(Company, record_id)
    if kind == "activity":
        return _activity_scope(db, user).filter(Activity.id == record_id).first()
    return None


def build_documents(db: Session, user: User) -> list[_Document]:
    leads = apply_owner_scope(
        db.query(Lead).filter(Lead.is_archived.is_(False)), Lead.owner_id, db, user
    ).order_by(Lead.updated_at.desc()).limit(MAX_DOCUMENTS_PER_KIND).all()
    contacts = apply_owner_scope(
        db.query(Contact), Contact.owner_id, db, user
    ).order_by(Contact.updated_at.desc()).limit(MAX_DOCUMENTS_PER_KIND).all()
    opportunities = apply_owner_scope(
        db.query(Opportunity), Opportunity.owner_id, db, user
    ).order_by(Opportunity.updated_at.desc()).limit(MAX_DOCUMENTS_PER_KIND).all()
    activities = _activity_scope(db, user).order_by(Activity.created_at.desc()).limit(MAX_DOCUMENTS_PER_KIND).all()

    company_ids = accessible_company_ids(
        db, user, leads=leads, contacts=contacts, opportunities=opportunities, activities=activities
    )
    companies = (
        db.query(Company).filter(Company.id.in_(company_ids)).order_by(Company.name).limit(MAX_DOCUMENTS_PER_KIND).all()
        if company_ids
        else []
    )
    company_names = {company.id: company.name for company in companies}

    documents: list[_Document] = []
    for lead in leads:
        name = f"{lead.first_name} {lead.last_name}".strip()
        company = company_names.get(lead.company_id)
        documents.append(
            _Document(
                kind="lead",
                id=lead.id,
                title=name,
                subtitle=" · ".join(part for part in (_value(lead.status), company or lead.source) if part),
                content=" ".join(
                    str(part)
                    for part in (
                        name,
                        lead.email,
                        lead.phone,
                        lead.source,
                        _value(lead.status),
                        company,
                        lead.notes,
                    )
                    if part
                ),
                link=f"/leads/{lead.id}",
            )
        )
    for contact in contacts:
        name = f"{contact.first_name} {contact.last_name}".strip()
        company = company_names.get(contact.company_id)
        documents.append(
            _Document(
                kind="contact",
                id=contact.id,
                title=name,
                subtitle=" · ".join(part for part in (contact.title, company or contact.email) if part),
                content=" ".join(
                    str(part)
                    for part in (name, contact.email, contact.phone, contact.title, company)
                    if part
                ),
                link=f"/contacts/{contact.id}",
            )
        )
    for company in companies:
        documents.append(
            _Document(
                kind="company",
                id=company.id,
                title=company.name,
                subtitle=company.industry or "Company",
                content=" ".join(
                    str(part)
                    for part in (company.name, company.industry, company.website, company.address, company.phone)
                    if part
                ),
                link=f"/companies/{company.id}",
            )
        )
    for deal in opportunities:
        company = company_names.get(deal.company_id)
        amount = f"{float(deal.amount or 0):.0f}" if deal.amount is not None else ""
        documents.append(
            _Document(
                kind="opportunity",
                id=deal.id,
                title=deal.name,
                subtitle=" · ".join(
                    part for part in (_value(deal.stage), amount, company) if part
                ),
                content=" ".join(
                    str(part)
                    for part in (
                        deal.name,
                        _value(deal.stage),
                        amount,
                        company,
                        deal.source,
                        deal.solution_type,
                        deal.oem_vendor,
                        deal.sku_reference,
                        deal.quote_reference,
                    )
                    if part
                ),
                link=f"/pipeline?deal={deal.id}",
            )
        )
    for activity in activities:
        documents.append(
            _Document(
                kind="activity",
                id=activity.id,
                title=activity.subject,
                subtitle=" · ".join(
                    part for part in (_value(activity.type), _value(activity.visibility)) if part
                ),
                content=" ".join(
                    str(part)
                    for part in (
                        activity.subject,
                        activity.description,
                        activity.outcome,
                        activity.pain_points,
                        activity.objections,
                        activity.budget_signal,
                        activity.decision_maker,
                        activity.next_action,
                    )
                    if part
                ),
                link=f"/activities?activity={activity.id}",
            )
        )
    return documents


def _weighted_tokens(document: _Document) -> Counter[str]:
    counts: Counter[str] = Counter()
    for token in tokenize(document.title):
        counts[token] += 3.0
    for token in tokenize(document.subtitle):
        counts[token] += 2.0
    for token in tokenize(document.content):
        counts[token] += 1.0
    return counts


def _snippet(document: _Document, query_tokens: list[str]) -> str:
    text = " ".join((document.content or document.subtitle or document.title).split())
    if not text:
        return document.title[:200]
    lowered = text.lower()
    positions = [lowered.find(token) for token in query_tokens if lowered.find(token) >= 0]
    position = min(positions) if positions else -1
    start = max(0, position - 40) if position > 60 else 0
    end = start + 200
    snippet = text[start:end]
    if start > 0:
        snippet = "…" + snippet
    if end < len(text):
        snippet = snippet + "…"
    return snippet


def _cosine(left: list[float], right: list[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    return max(0.0, sum(a * b for a, b in zip(left, right)))


def _normalized_phrase(value: str) -> str:
    return " ".join(WORD_RE.findall((value or "").lower()))


def search_records(db: Session, user: User, query: str, *, limit: int = 10) -> AISearchResponse:
    phrase = (query or "").strip()
    query_tokens = tokenize(phrase)
    if not query_tokens:
        raw_tokens = WORD_RE.findall(phrase.lower())
        query_tokens = [token for token in raw_tokens if len(token) >= 2]
    if not query_tokens:
        return AISearchResponse(
            query=phrase,
            results=[],
            source="rules",
            provider=LOCAL_SEARCH_PROVIDER,
            model_version=LOCAL_SEARCH_VERSION,
        )

    documents = build_documents(db, user)
    if not documents:
        return AISearchResponse(
            query=phrase,
            results=[],
            source="rules",
            provider=LOCAL_SEARCH_PROVIDER,
            model_version=LOCAL_SEARCH_VERSION,
        )

    tokenized_docs = [_weighted_tokens(document) for document in documents]
    doc_freq: Counter[str] = Counter()
    for tokens in tokenized_docs:
        doc_freq.update(tokens.keys())
    total_docs = len(documents)
    idf = {token: math.log(1.0 + total_docs / (1.0 + frequency)) for token, frequency in doc_freq.items()}
    default_idf = math.log(1.0 + total_docs)

    query_counts = Counter(query_tokens)
    query_weights = {
        token: count * idf.get(token, default_idf) for token, count in query_counts.items()
    }
    query_norm = math.sqrt(sum(weight * weight for weight in query_weights.values())) or 1.0
    normalized_query = _normalized_phrase(phrase)

    embeddings: list[list[float]] | None = None
    embedding_meta = embedding_status()
    if embedding_meta["available"]:
        payload = [phrase] + [
            f"{document.title}. {document.subtitle}. {document.content}" for document in documents
        ]
        embeddings = embed_texts(payload)
        if embeddings and len(embeddings) != len(documents) + 1:
            embeddings = None

    scored: list[tuple[float, _Document]] = []
    for index, document in enumerate(documents):
        tokens = tokenized_docs[index]
        if not tokens:
            continue
        doc_norm = math.sqrt(
            sum((weight * idf.get(token, default_idf)) ** 2 for token, weight in tokens.items())
        ) or 1.0
        dot = sum(
            query_weight * tokens.get(token, 0.0) * idf.get(token, default_idf)
            for token, query_weight in query_weights.items()
            if token in tokens
        )
        lexical = dot / (query_norm * doc_norm)
        if lexical <= 0:
            # Substring matches are useful for partial names like "Sahy".
            for token in query_tokens:
                if len(token) >= 3 and any(
                    doc_token.startswith(token) or token.startswith(doc_token)
                    for doc_token in tokens
                    if len(doc_token) >= 3
                ):
                    lexical += 0.12
        if normalized_query:
            normalized_title = _normalized_phrase(document.title)
            normalized_content = _normalized_phrase(f"{document.subtitle} {document.content}")
            if normalized_title == normalized_query:
                lexical += 0.45
            elif normalized_query in normalized_title:
                lexical += 0.3
            elif normalized_query in normalized_content:
                lexical += 0.12

        semantic = 0.0
        if embeddings:
            semantic = _cosine(embeddings[0], embeddings[index + 1])
        score = lexical if not embeddings else (0.65 * lexical + 0.35 * semantic)
        if lexical <= 0 and semantic < 0.35:
            continue
        if score <= 0:
            continue
        scored.append((score, document))

    scored.sort(key=lambda item: (-item[0], item[1].kind, item[1].id))
    results = [
        AISearchResult(
            kind=document.kind,
            id=document.id,
            title=document.title,
            subtitle=document.subtitle or None,
            snippet=_snippet(document, query_tokens),
            link=document.link,
            score=round(score, 4),
        )
        for score, document in scored[:limit]
    ]
    if embeddings:
        source = "rules+model"
        provider = "clarity-onnx-embeddings"
        model_version = "1.0.0"
    else:
        source = "rules"
        provider = LOCAL_SEARCH_PROVIDER
        model_version = LOCAL_SEARCH_VERSION
    return AISearchResponse(
        query=phrase,
        results=results,
        source=source,
        provider=provider,
        model_version=model_version,
    )
