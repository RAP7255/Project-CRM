"""Attach realistic proposal and planning documents to completed activities."""

from __future__ import annotations

import hashlib
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.activity import Activity, Attachment
from app.models.user import User
from .documents import make_csv, make_pdf, make_xlsx


def _proposal_pdf() -> bytes:
    return make_pdf(
        "Sahyadri Financial Services - Core Banking API Gateway",
        [
            "Discovery summary and proposed phase-one architecture",
            "Prepared for: Chief Information Officer and Head of Technology Procurement",
            "Prepared by: Clarity Technology Solutions - Enterprise Solutions",
            "",
            "Scope",
            "- API gateway for retail and corporate banking channels",
            "- Loan origination workflow automation for two product lines",
            "- Audit trail, key isolation, and maker-checker controls",
            "",
            "Delivery phases",
            "1. Integration assessment and target architecture (4 weeks)",
            "2. API gateway implementation and security validation (8 weeks)",
            "3. Loan origination workflow pilot (6 weeks)",
            "4. Production readiness and handover (3 weeks)",
            "",
            "Commercial summary",
            "- Annual licence and implementation estimate: INR 68.5 lakh",
            "- Three-year term with 6% annual support escalation",
            "- Validation milestones linked to phase acceptance",
            "",
            "Next steps",
            "- Confirm API inventory owners for retail and corporate channels",
            "- Schedule the information security architecture review",
        ],
    )


def _factory_xlsx() -> bytes:
    return make_xlsx(
        "Smart Factory Proposal",
        [
            ["Line item", "Quantity", "Unit", "Term (months)", "Amount (INR)"],
            ["Edge gateway and plant connectivity", 12, "site", 36, 720000],
            ["Factory analytics platform licence", 150, "named user", 36, 1350000],
            ["Historian integration and data model", 1, "package", 36, 420000],
            ["Operator dashboards and mobile alerts", 1, "package", 36, 310000],
            ["Implementation and validation", 1, "package", 36, 300000],
            ["Total", "", "", "", 3100000],
            ["Target gross margin", "", "", "", "19.5%"],
            ["Pilot line", "Line 3 - Chakan", "", "", ""],
            ["Proposed start", "First week of next month", "", "", ""],
        ],
    )


def _security_pdf() -> bytes:
    return make_pdf(
        "Godavari Power Utilities - OT Security Monitoring Scope",
        [
            "Technical scope for passive monitoring across generation and substations",
            "Prepared for: Chief Information Officer and Head of SCADA Modernisation",
            "",
            "In scope",
            "- Passive network discovery for three generation plants and nine substations",
            "- OT asset inventory and firmware baseline reporting",
            "- Anomaly detection use cases mapped to critical plant processes",
            "- Incident response playbooks and tabletop exercise",
            "",
            "Guardrails",
            "- No active probing of operational networks during phase one",
            "- Read-only integrations with historian and network tap feeds",
            "- Change windows agreed with plant operations before sensor activation",
            "",
            "Indicative commercial model",
            "- INR 56 lakh over 36 months including sensors and managed monitoring",
            "- Quarterly service reviews with the security operations team",
        ],
    )


def _regulatory_csv() -> bytes:
    rows = [
        ["Requirement", "Owner", "Priority", "Target phase", "Acceptance check"],
        ["Validated document repository", "Regulatory Operations", "High", "Phase 1", "GxP validation pack approved"],
        ["Electronic signature workflow", "Quality Assurance", "High", "Phase 1", "Two pilot workflows signed"],
        ["Inspection readiness dashboard", "Regulatory Operations", "Medium", "Phase 2", "Mock inspection completed"],
        ["Audit trail export", "IT Compliance", "High", "Phase 1", "Export reconciled with source records"],
        ["Supplier document alerts", "Procurement", "Medium", "Phase 2", "Alert rules signed off"],
        ["Periodic review scheduler", "Regulatory Operations", "Medium", "Phase 2", "First review cycle scheduled"],
    ]
    return make_csv(rows)


def _textile_pdf() -> bytes:
    return make_pdf(
        "Chettinad Textiles - ERP Modernisation Plan",
        [
            "Proposal for spinning, weaving, and processing unit integration",
            "Prepared for: Head of Operations Technology and ERP Programme Lead",
            "",
            "Approach",
            "- Shared item and bill-of-material master across three business units",
            "- Production planning and shop-floor data capture for each mill",
            "- Traceability from lot receipt through dispatch",
            "- Finance integration for costing and variance analysis",
            "",
            "Timeline",
            "Week 1-4: process study and master data readiness",
            "Week 5-12: core ERP configuration and integration build",
            "Week 13-18: pilot at the weaving unit and user readiness",
            "Week 19-22: processing unit rollout and cutover",
            "",
            "Assumptions",
            "- Existing barcode scanners are reusable after firmware review",
            "- Customer-side programme lead provides weekly decisions",
        ],
    )


def _managed_xlsx() -> bytes:
    return make_xlsx(
        "Managed Services Pricing",
        [
            ["Service tower", "Monthly (INR)", "Annual (INR)", "Term (months)", "Notes"],
            ["Service desk and field support", 145000, 1740000, 36, "Four locations, 8x5 coverage"],
            ["Application monitoring and APM", 98000, 1176000, 36, "Critical business applications"],
            ["Infrastructure operations", 62000, 744000, 36, "Servers, storage, and backup"],
            ["Continuous improvement", 19000, 228000, 36, "Monthly service reviews"],
            ["Monthly total", 324000, "", "", ""],
            ["Annual total", "", 3888000, "", ""],
            ["Target gross margin", "", "9.2%", "", "Review discount before final approval"],
        ],
    )


ATTACHMENT_SPECS: list[dict[str, Any]] = [
    {
        "agent": "prachi_kumbhar",
        "subject": "Kickoff planning: Core Banking API Gateway & Loan Origination",
        "filename": "Sahyadri_Core_Banking_Kickoff_Pack.pdf",
        "content_type": "application/pdf",
        "builder": _proposal_pdf,
    },
    {
        "agent": "aryan_nikam",
        "subject": "Proposal review: Smart Factory Analytics Platform",
        "filename": "Deccan_Precision_Smart_Factory_Proposal.xlsx",
        "content_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "builder": _factory_xlsx,
    },
    {
        "agent": "audumbar_sawant",
        "subject": "Discovery workshop: OT Security Monitoring & Response",
        "filename": "Godavari_Power_OT_Security_Scope.pdf",
        "content_type": "application/pdf",
        "builder": _security_pdf,
    },
    {
        "agent": "omkar_bagade",
        "subject": "Discovery workshop: Regulatory Document Automation",
        "filename": "Coromandel_Regulatory_Automation_Requirements.csv",
        "content_type": "text/csv",
        "builder": _regulatory_csv,
    },
    {
        "agent": "saish_patil",
        "subject": "Discovery workshop: Textile ERP Modernisation",
        "filename": "Chettinad_Textiles_ERP_Rollout_Plan.pdf",
        "content_type": "application/pdf",
        "builder": _textile_pdf,
    },
    {
        "agent": "omkar_jadhav",
        "subject": "Proposal review: Application Managed Services & APM",
        "filename": "Krishna_Delta_Managed_Services_Pricing.xlsx",
        "content_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "builder": _managed_xlsx,
    },
]


def provision_attachments(db: Session, context: dict[str, Any]) -> list[Attachment]:
    users: dict[str, User] = context["users"]
    activities: list[Activity] = context["activities"]
    upload_dir = Path(get_settings().attachment_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)

    by_subject = {(activity.owner_id, activity.subject): activity for activity in activities}
    attachments: list[Attachment] = []

    for spec in ATTACHMENT_SPECS:
        agent = users[spec["agent"]]
        activity = by_subject.get((agent.id, spec["subject"]))
        if activity is None or not activity.is_completed:
            raise RuntimeError(
                f"Cannot attach {spec['filename']}: matching completed activity not found"
            )
        content = spec["builder"]()
        extension = Path(spec["filename"]).suffix.lower()
        stored_name = f"{uuid.uuid4().hex}{extension}"
        (upload_dir / stored_name).write_bytes(content)
        attachment = Attachment(
            activity_id=activity.id,
            uploaded_by_id=agent.id,
            original_name=spec["filename"],
            stored_name=stored_name,
            content_type=spec["content_type"],
            size_bytes=len(content),
            checksum=hashlib.sha256(content).hexdigest(),
            created_at=activity.completed_at + timedelta(minutes=12),
        )
        db.add(attachment)
        db.flush()
        attachments.append(attachment)

    context["attachments"] = attachments
    context["attachment_dir"] = str(upload_dir.resolve())
    return attachments
