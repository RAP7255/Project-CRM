"""Create realistic inbound and outbound leads for the two sales teams."""

from __future__ import annotations

import random
from datetime import timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.models.lead import Lead, LeadStatus
from app.models.user import User
from .accounts import _domain

LEAD_SPECS: list[dict[str, Any]] = [
    # Enterprise Solutions - West India
    {
        "company": "sahyadri_financial",
        "agent": "prachi_kumbhar",
        "first_name": "Kaustubh",
        "last_name": "Gokhale",
        "source": "Referral",
        "status": LeadStatus.QUALIFIED,
        "created_days_ago": 45,
        "updated_days_ago": 3,
        "notes": "Evaluating a core banking API layer and loan-origination workflow automation. Information security review is underway.",
    },
    {
        "company": "girishwar_insurance",
        "agent": "prachi_kumbhar",
        "first_name": "Manasi",
        "last_name": "Lele",
        "source": "Industry Event",
        "status": LeadStatus.CONTACTED,
        "created_days_ago": 18,
        "updated_days_ago": 5,
        "notes": "Met at the BFSI Technology Summit. Interested in claims workflow modernisation and audit-ready document management.",
    },
    {
        "company": "sahyadri_financial",
        "agent": "prachi_kumbhar",
        "first_name": "Yashodhan",
        "last_name": "Kale",
        "source": "Website",
        "status": LeadStatus.CONVERTED,
        "created_days_ago": 120,
        "updated_days_ago": 40,
        "notes": "Converted after a successful discovery workshop for digital lending APIs. Referred the platform team for phase two.",
    },
    {
        "company": "deccan_precision",
        "agent": "aryan_nikam",
        "first_name": "Shreyas",
        "last_name": "Kulkarni",
        "source": "LinkedIn",
        "status": LeadStatus.NEW,
        "created_days_ago": 7,
        "updated_days_ago": 7,
        "notes": "Reached out about smart factory dashboards, OEE reporting, and connecting PLC data from three Pune plants.",
    },
    {
        "company": "vindhya_telecom",
        "agent": "aryan_nikam",
        "first_name": "Aparna",
        "last_name": "Deshmukh",
        "source": "Partner",
        "status": LeadStatus.QUALIFIED,
        "created_days_ago": 52,
        "updated_days_ago": 2,
        "notes": "Partner-led opportunity for OSS modernisation and automated service provisioning across Madhya Pradesh and Gujarat circles.",
    },
    {
        "company": "deccan_precision",
        "agent": "aryan_nikam",
        "first_name": "Ganesh",
        "last_name": "Shinde",
        "source": "Inbound Webinar",
        "status": LeadStatus.LOST,
        "created_days_ago": 95,
        "updated_days_ago": 20,
        "notes": "Attended the manufacturing cloud webinar. Project deferred because the ERP consolidation was moved to the next fiscal year.",
    },
    {
        "company": "western_grid",
        "agent": "purva_patil",
        "first_name": "Hetal",
        "last_name": "Mehta",
        "source": "Referral",
        "status": LeadStatus.QUALIFIED,
        "created_days_ago": 38,
        "updated_days_ago": 4,
        "notes": "Grid analytics platform and substation asset monitoring. Technical team wants a pilot on two distribution circles.",
    },
    {
        "company": "narmada_agritech",
        "agent": "purva_patil",
        "first_name": "Shubham",
        "last_name": "Jadhav",
        "source": "Website",
        "status": LeadStatus.CONTACTED,
        "created_days_ago": 12,
        "updated_days_ago": 6,
        "notes": "Asked for a connected farm advisory application, dealer portal, and field-force mobile app for the rabi season.",
    },
    {
        "company": "deccan_precision",
        "agent": "purva_patil",
        "first_name": "Mugdha",
        "last_name": "Joshi",
        "source": "Cold Outreach",
        "status": LeadStatus.CONVERTED,
        "created_days_ago": 110,
        "updated_days_ago": 35,
        "notes": "Vendor governance stream converted into a multi-year managed services agreement for plant IT infrastructure.",
    },
    {
        "company": "aster_hospitals",
        "agent": "tanvi_patil",
        "first_name": "Rohan",
        "last_name": "Joshi",
        "source": "Industry Event",
        "status": LeadStatus.QUALIFIED,
        "created_days_ago": 33,
        "updated_days_ago": 1,
        "notes": "Chief Medical Information Officer exploring HIS integration, e-prescription workflows, and a unified patient portal.",
    },
    {
        "company": "aster_hospitals",
        "agent": "tanvi_patil",
        "first_name": "Neelam",
        "last_name": "Pereira",
        "source": "Website",
        "status": LeadStatus.CONVERTED,
        "created_days_ago": 130,
        "updated_days_ago": 50,
        "notes": "Converted for patient experience automation and appointment reminder journeys across three hospital campuses.",
    },
    {
        "company": "rajputana_hospitality",
        "agent": "tanvi_patil",
        "first_name": "Abhishek",
        "last_name": "Rathore",
        "source": "LinkedIn",
        "status": LeadStatus.CONTACTED,
        "created_days_ago": 15,
        "updated_days_ago": 8,
        "notes": "Hospitality group evaluating a revenue management platform, central reservation integration, and guest loyalty app.",
    },
    {
        "company": "konkan_logistics",
        "agent": "soham_mane",
        "first_name": "Tejas",
        "last_name": "Sawant",
        "source": "Referral",
        "status": LeadStatus.NEW,
        "created_days_ago": 5,
        "updated_days_ago": 5,
        "notes": "Port operations team needs real-time container tracking, berth planning analytics, and terminal system integration.",
    },
    {
        "company": "malabar_retail",
        "agent": "soham_mane",
        "first_name": "Reshma",
        "last_name": "Nair",
        "source": "Partner",
        "status": LeadStatus.QUALIFIED,
        "created_days_ago": 41,
        "updated_days_ago": 3,
        "notes": "Omnichannel platform refresh covering store inventory, click-and-collect, and loyalty data for 74 retail locations.",
    },
    {
        "company": "konkan_logistics",
        "agent": "soham_mane",
        "first_name": "Pravin",
        "last_name": "Mhatre",
        "source": "Cold Outreach",
        "status": LeadStatus.LOST,
        "created_days_ago": 85,
        "updated_days_ago": 25,
        "notes": "Fleet systems modernisation did not proceed after the board chose to extend the incumbent vendor for two more years.",
    },
    # Digital Transformation - South India
    {
        "company": "cauvery_software",
        "agent": "omkar_bagade",
        "first_name": "Hariprasad",
        "last_name": "Iyer",
        "source": "Industry Event",
        "status": LeadStatus.QUALIFIED,
        "created_days_ago": 36,
        "updated_days_ago": 2,
        "notes": "Cloud engineering leaders want a Kubernetes landing zone, FinOps dashboards, and workload migration factory for BFSI clients.",
    },
    {
        "company": "coromandel_life",
        "agent": "omkar_bagade",
        "first_name": "Srinivas",
        "last_name": "Reddy",
        "source": "Website",
        "status": LeadStatus.NEW,
        "created_days_ago": 6,
        "updated_days_ago": 6,
        "notes": "Regulatory operations team exploring validated document management, e-signature workflows, and inspection readiness reporting.",
    },
    {
        "company": "cauvery_software",
        "agent": "omkar_bagade",
        "first_name": "Vani",
        "last_name": "Krishnan",
        "source": "Referral",
        "status": LeadStatus.CONVERTED,
        "created_days_ago": 115,
        "updated_days_ago": 42,
        "notes": "Managed services desk converted into a shared platform operations engagement spanning Bengaluru and Chennai delivery centres.",
    },
    {
        "company": "telangana_fintech",
        "agent": "audumbar_sawant",
        "first_name": "Karthik",
        "last_name": "Varma",
        "source": "Partner",
        "status": LeadStatus.QUALIFIED,
        "created_days_ago": 47,
        "updated_days_ago": 1,
        "notes": "Risk platforms lead needs identity governance, API security controls, and continuous compliance monitoring for lending products.",
    },
    {
        "company": "godavari_power",
        "agent": "audumbar_sawant",
        "first_name": "Padma",
        "last_name": "Rao",
        "source": "Industry Event",
        "status": LeadStatus.CONTACTED,
        "created_days_ago": 20,
        "updated_days_ago": 4,
        "notes": "OT security assessment for generation plants and substations, including network segmentation and incident response playbooks.",
    },
    {
        "company": "krishna_delta",
        "agent": "audumbar_sawant",
        "first_name": "Mahesh",
        "last_name": "Chowdary",
        "source": "Cold Outreach",
        "status": LeadStatus.LOST,
        "created_days_ago": 90,
        "updated_days_ago": 22,
        "notes": "Governance project paused because the infrastructure bid was cancelled after state budget reallocation.",
    },
    {
        "company": "nilgiri_consumer",
        "agent": "saish_patil",
        "first_name": "Gokul",
        "last_name": "Subramanian",
        "source": "Website",
        "status": LeadStatus.NEW,
        "created_days_ago": 4,
        "updated_days_ago": 4,
        "notes": "Supply chain team requested a demand-planning platform with distributor ordering and secondary-sales analytics.",
    },
    {
        "company": "chettinad_textiles",
        "agent": "saish_patil",
        "first_name": "Meenakshi",
        "last_name": "Sundaram",
        "source": "Referral",
        "status": LeadStatus.CONTACTED,
        "created_days_ago": 16,
        "updated_days_ago": 7,
        "notes": "ERP modernisation across spinning, weaving, and processing units. Wants production planning and traceability modules.",
    },
    {
        "company": "nilgiri_consumer",
        "agent": "saish_patil",
        "first_name": "Nandhini",
        "last_name": "Krishnan",
        "source": "Inbound Webinar",
        "status": LeadStatus.CONVERTED,
        "created_days_ago": 125,
        "updated_days_ago": 45,
        "notes": "Direct-to-consumer commerce platform converted after a six-week discovery. Subscription billing and logistics integration included.",
    },
    {
        "company": "meenakshi_auto",
        "agent": "shivraj_patil",
        "first_name": "Arun",
        "last_name": "Kumar",
        "source": "Partner",
        "status": LeadStatus.QUALIFIED,
        "created_days_ago": 40,
        "updated_days_ago": 2,
        "notes": "Connected vehicle data lake and dealer service analytics. Engineering team shared schemas for telematics events.",
    },
    {
        "company": "periyar_logistics",
        "agent": "shivraj_patil",
        "first_name": "Sathish",
        "last_name": "Kumar",
        "source": "LinkedIn",
        "status": LeadStatus.CONTACTED,
        "created_days_ago": 14,
        "updated_days_ago": 5,
        "notes": "Asked for route optimisation, warehouse slotting analytics, and a control tower view across five southern hubs.",
    },
    {
        "company": "godavari_power",
        "agent": "shivraj_patil",
        "first_name": "Sravani",
        "last_name": "Reddy",
        "source": "Industry Event",
        "status": LeadStatus.LOST,
        "created_days_ago": 80,
        "updated_days_ago": 26,
        "notes": "Data platform initiative lost to a systems integrator already on the utility's rate contract.",
    },
    {
        "company": "coastal_hospitality",
        "agent": "omkar_jadhav",
        "first_name": "Ravi",
        "last_name": "Teja",
        "source": "Referral",
        "status": LeadStatus.QUALIFIED,
        "created_days_ago": 42,
        "updated_days_ago": 3,
        "notes": "Director of IT wants managed endpoint operations, guest Wi-Fi analytics, and a 24x7 service desk for four resorts.",
    },
    {
        "company": "krishna_delta",
        "agent": "omkar_jadhav",
        "first_name": "Lakshmi",
        "last_name": "Prasad",
        "source": "Website",
        "status": LeadStatus.CONVERTED,
        "created_days_ago": 118,
        "updated_days_ago": 38,
        "notes": "Enterprise applications support converted to a managed services contract with application performance monitoring included.",
    },
    {
        "company": "coastal_hospitality",
        "agent": "omkar_jadhav",
        "first_name": "Chandini",
        "last_name": "Devi",
        "source": "Partner",
        "status": LeadStatus.NEW,
        "created_days_ago": 8,
        "updated_days_ago": 8,
        "notes": "Digital guest experience lead requested a mobile concierge, upsell engine, and event booking portal for the Vizag property.",
    },
]


def _lead_phones(count: int) -> list[str]:
    rng = random.Random(20261225)
    phones: list[str] = []
    seen: set[str] = set()
    while len(phones) < count:
        number = rng.choice("6789") + "".join(str(rng.randrange(10)) for _ in range(9))
        if number not in seen:
            seen.add(number)
            phones.append(number)
    return phones


def provision_leads(db: Session, context: dict[str, Any]) -> dict[str, Lead]:
    now = context["now"]
    users: dict[str, User] = context["users"]
    companies = context["companies"]
    phones = iter(_lead_phones(len(LEAD_SPECS)))
    leads: dict[str, Lead] = {}

    for spec in LEAD_SPECS:
        company = companies[spec["company"]]
        agent = users[spec["agent"]]
        domain = _domain(company.website or "clarity.com")
        email = f"{spec['first_name'].lower()}.{spec['last_name'].lower()}@{domain}"
        created_at = now - timedelta(days=spec["created_days_ago"], hours=spec["created_days_ago"] % 7)
        updated_at = now - timedelta(days=spec["updated_days_ago"], hours=2)
        lead = Lead(
            first_name=spec["first_name"],
            last_name=spec["last_name"],
            email=email,
            phone=next(phones),
            source=spec["source"],
            status=spec["status"],
            notes=spec["notes"],
            is_archived=False,
            company_id=company.id,
            owner_id=agent.id,
            created_at=created_at,
            updated_at=updated_at,
        )
        db.add(lead)
        db.flush()
        leads[f"{spec['first_name'].lower()}_{spec['last_name'].lower()}"] = lead

    db.flush()
    context["leads"] = leads
    return leads
