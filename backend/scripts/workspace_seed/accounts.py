"""Create the software and technology solutions customer base.

Twenty realistic Indian enterprise and growth companies are seeded across the
two sales teams, each with two decision-maker contacts and a named account
owner. Names, addresses, domains, titles, and phone numbers are intentionally
business-specific so dashboards, search, duplicates, timelines, and AI
prioritisation work against meaningful records.
"""

from __future__ import annotations

import random
from datetime import timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.models.company import Company
from app.models.contact import Contact
from app.models.user import User
from .organization import TEAM_SPECS

COMPANY_SPECS: list[dict[str, Any]] = [
    {
        "slug": "sahyadri_financial",
        "team": "enterprise",
        "name": "Sahyadri Financial Services",
        "website": "https://www.sahyadrifinancial.in",
        "industry": "Financial Services",
        "phone": "+91 22 6124 8800",
        "address": "Sahyadri House, Bandra Kurla Complex, Mumbai 400051",
    },
    {
        "slug": "deccan_precision",
        "team": "enterprise",
        "name": "Deccan Precision Manufacturing",
        "website": "https://www.deccanprecision.in",
        "industry": "Manufacturing",
        "phone": "+91 20 6721 4430",
        "address": "Plot 14, Chakan MIDC, Pune 410501",
    },
    {
        "slug": "aster_hospitals",
        "team": "enterprise",
        "name": "Aster Multispeciality Hospitals",
        "website": "https://www.asterhospitals.in",
        "industry": "Healthcare",
        "phone": "+91 22 4890 2211",
        "address": "Aster Health Park, Andheri East, Mumbai 400069",
    },
    {
        "slug": "konkan_logistics",
        "team": "enterprise",
        "name": "Konkan Port Logistics",
        "website": "https://www.konkanportlogistics.in",
        "industry": "Transportation & Logistics",
        "phone": "+91 22 2757 9040",
        "address": "JNPT Road, Nhava Sheva, Navi Mumbai 400707",
    },
    {
        "slug": "western_grid",
        "team": "enterprise",
        "name": "Western Grid Energy",
        "website": "https://www.westerngridenergy.in",
        "industry": "Energy & Utilities",
        "phone": "+91 79 4890 1120",
        "address": "Corporate Park, SG Highway, Ahmedabad 380054",
    },
    {
        "slug": "malabar_retail",
        "team": "enterprise",
        "name": "Malabar Retail Holdings",
        "website": "https://www.malabarretail.in",
        "industry": "Retail & Consumer",
        "phone": "+91 484 401 2260",
        "address": "Marine Drive, Ernakulam, Kochi 682031",
    },
    {
        "slug": "vindhya_telecom",
        "team": "enterprise",
        "name": "Vindhya Telecom Networks",
        "website": "https://www.vindhyatelecom.in",
        "industry": "Telecommunications",
        "phone": "+91 731 662 4100",
        "address": "Scheme 54, Vijay Nagar, Indore 452010",
    },
    {
        "slug": "girishwar_insurance",
        "team": "enterprise",
        "name": "Girishwar Insurance Group",
        "website": "https://www.girishwarinsurance.in",
        "industry": "Insurance",
        "phone": "+91 20 6728 5100",
        "address": "Shivajinagar, Pune 411005",
    },
    {
        "slug": "narmada_agritech",
        "team": "enterprise",
        "name": "Narmada Agritech Solutions",
        "website": "https://www.narmadaagritech.in",
        "industry": "Agriculture & Agritech",
        "phone": "+91 253 662 3400",
        "address": "College Road, Nashik 422005",
    },
    {
        "slug": "rajputana_hospitality",
        "team": "enterprise",
        "name": "Rajputana Hospitality Ventures",
        "website": "https://www.rajputanahospitality.in",
        "industry": "Hospitality",
        "phone": "+91 141 402 7700",
        "address": "Civil Lines, Jaipur 302006",
    },
    {
        "slug": "cauvery_software",
        "team": "digital",
        "name": "Cauvery Software Exports",
        "website": "https://www.cauverysoftware.in",
        "industry": "IT Services",
        "phone": "+91 80 6725 4100",
        "address": "Outer Ring Road, Bellandur, Bengaluru 560103",
    },
    {
        "slug": "coromandel_life",
        "team": "digital",
        "name": "Coromandel Life Sciences",
        "website": "https://www.coromandellife.in",
        "industry": "Pharmaceuticals",
        "phone": "+91 40 4890 6600",
        "address": "Banjara Hills, Hyderabad 500034",
    },
    {
        "slug": "nilgiri_consumer",
        "team": "digital",
        "name": "Nilgiri Consumer Brands",
        "website": "https://www.nilgiribrands.in",
        "industry": "Consumer Goods",
        "phone": "+91 422 662 4800",
        "address": "Avinashi Road, Coimbatore 641018",
    },
    {
        "slug": "krishna_delta",
        "team": "digital",
        "name": "Krishna Delta Infra",
        "website": "https://www.krishnadelta.in",
        "industry": "Construction & Infrastructure",
        "phone": "+91 866 662 5100",
        "address": "MG Road, Vijayawada 520010",
    },
    {
        "slug": "meenakshi_auto",
        "team": "digital",
        "name": "Meenakshi Automotive Systems",
        "website": "https://www.meenakshiauto.in",
        "industry": "Automotive",
        "phone": "+91 44 6628 7400",
        "address": "Guindy Industrial Estate, Chennai 600032",
    },
    {
        "slug": "godavari_power",
        "team": "digital",
        "name": "Godavari Power Utilities",
        "website": "https://www.godavaripower.in",
        "industry": "Power & Utilities",
        "phone": "+91 40 6625 3300",
        "address": "Somajiguda, Hyderabad 500082",
    },
    {
        "slug": "chettinad_textiles",
        "team": "digital",
        "name": "Chettinad Textiles",
        "website": "https://www.chettinadtextiles.in",
        "industry": "Textiles & Apparel",
        "phone": "+91 452 662 2900",
        "address": "Anna Nagar, Madurai 625020",
    },
    {
        "slug": "periyar_logistics",
        "team": "digital",
        "name": "Periyar Logistics Network",
        "website": "https://www.periyarlogistics.in",
        "industry": "Transportation & Logistics",
        "phone": "+91 44 4890 5520",
        "address": "Ambattur Industrial Estate, Chennai 600058",
    },
    {
        "slug": "telangana_fintech",
        "team": "digital",
        "name": "Telangana Fintech Labs",
        "website": "https://www.telanganafintech.in",
        "industry": "Financial Services",
        "phone": "+91 40 4890 7780",
        "address": "HITEC City, Hyderabad 500081",
    },
    {
        "slug": "coastal_hospitality",
        "team": "digital",
        "name": "Coastal Hospitality Group",
        "website": "https://www.coastalhospitality.in",
        "industry": "Hospitality",
        "phone": "+91 891 662 8400",
        "address": "Beach Road, Visakhapatnam 530002",
    },
]

CONTACT_SPECS: dict[str, list[dict[str, str]]] = {
    "sahyadri_financial": [
        {"first_name": "Aditi", "last_name": "Deshpande", "title": "Chief Information Officer"},
        {"first_name": "Rohit", "last_name": "Kamat", "title": "Head of Technology Procurement"},
    ],
    "deccan_precision": [
        {"first_name": "Nikhil", "last_name": "Bhandari", "title": "Head of IT Infrastructure"},
        {"first_name": "Meghna", "last_name": "Joshi", "title": "Plant Systems Manager"},
    ],
    "aster_hospitals": [
        {"first_name": "Farah", "last_name": "Qureshi", "title": "Director - Digital Health"},
        {"first_name": "Rakesh", "last_name": "Menon", "title": "Head of Clinical Systems"},
    ],
    "konkan_logistics": [
        {"first_name": "Sandeep", "last_name": "Naik", "title": "General Manager - Port Operations"},
        {"first_name": "Shruti", "last_name": "Gokhale", "title": "Head of Enterprise Applications"},
    ],
    "western_grid": [
        {"first_name": "Anand", "last_name": "Trivedi", "title": "Chief Digital Officer"},
        {"first_name": "Priya", "last_name": "Bhatt", "title": "Head of Grid Analytics"},
    ],
    "malabar_retail": [
        {"first_name": "Sneha", "last_name": "Nair", "title": "Chief Information Officer"},
        {"first_name": "Arjun", "last_name": "Menon", "title": "Head of Omnichannel Technology"},
    ],
    "vindhya_telecom": [
        {"first_name": "Sameer", "last_name": "Kulkarni", "title": "VP Network Systems"},
        {"first_name": "Ritu", "last_name": "Malhotra", "title": "Head of BSS Transformation"},
    ],
    "girishwar_insurance": [
        {"first_name": "Vikram", "last_name": "Marathe", "title": "Chief Technology Officer"},
        {"first_name": "Neha", "last_name": "Kulkarni", "title": "Head of Claims Systems"},
    ],
    "narmada_agritech": [
        {"first_name": "Omkar", "last_name": "Pawar", "title": "Head of Digital Platforms"},
        {"first_name": "Kavita", "last_name": "Sonawane", "title": "Finance Systems Lead"},
    ],
    "rajputana_hospitality": [
        {"first_name": "Devendra", "last_name": "Rathore", "title": "Director of Technology"},
        {"first_name": "Pooja", "last_name": "Sharma", "title": "Head of Guest Systems"},
    ],
    "cauvery_software": [
        {"first_name": "Harish", "last_name": "Narayanan", "title": "Chief Operating Officer"},
        {"first_name": "Divya", "last_name": "Krishnan", "title": "Head of Cloud Platforms"},
    ],
    "coromandel_life": [
        {"first_name": "Sridhar", "last_name": "Reddy", "title": "Head of IT"},
        {"first_name": "Anitha", "last_name": "Rao", "title": "Director - Regulatory Systems"},
    ],
    "nilgiri_consumer": [
        {"first_name": "Karthik", "last_name": "Subramanian", "title": "Chief Digital Officer"},
        {"first_name": "Lakshmi", "last_name": "Priya", "title": "Head of Supply Chain Systems"},
    ],
    "krishna_delta": [
        {"first_name": "Venkatesh", "last_name": "Babu", "title": "Head of Project Controls"},
        {"first_name": "Sravani", "last_name": "Chowdary", "title": "IT Manager"},
    ],
    "meenakshi_auto": [
        {"first_name": "Ashwin", "last_name": "Kumar", "title": "Head of Manufacturing IT"},
        {"first_name": "Deepa", "last_name": "Ramachandran", "title": "Head of PLM Systems"},
    ],
    "godavari_power": [
        {"first_name": "Srinivas", "last_name": "Rao", "title": "Chief Information Officer"},
        {"first_name": "Bhavani", "last_name": "Prasad", "title": "Head of SCADA Modernization"},
    ],
    "chettinad_textiles": [
        {"first_name": "Muthu", "last_name": "Vel", "title": "Head of Operations Technology"},
        {"first_name": "Revathi", "last_name": "Sundaram", "title": "ERP Program Lead"},
    ],
    "periyar_logistics": [
        {"first_name": "Dinesh", "last_name": "Rajan", "title": "Head of Fleet Technology"},
        {"first_name": "Kalaivani", "last_name": "Murugan", "title": "Head of Warehouse Systems"},
    ],
    "telangana_fintech": [
        {"first_name": "Praneeth", "last_name": "Varma", "title": "Chief Technology Officer"},
        {"first_name": "Saumya", "last_name": "Reddy", "title": "Head of Risk Platforms"},
    ],
    "coastal_hospitality": [
        {"first_name": "Ravi", "last_name": "Teja", "title": "Director of IT"},
        {"first_name": "Harika", "last_name": "Devi", "title": "Head of Revenue Systems"},
    ],
}


def _contact_phones(count: int) -> list[str]:
    rng = random.Random(20261224)
    phones: list[str] = []
    seen: set[str] = set()
    while len(phones) < count:
        number = rng.choice("6789") + "".join(str(rng.randrange(10)) for _ in range(9))
        if number not in seen:
            seen.add(number)
            phones.append(number)
    return phones


def _domain(website: str) -> str:
    return website.replace("https://www.", "").replace("https://", "").rstrip("/")


def provision_accounts(
    db: Session, context: dict[str, Any]
) -> tuple[dict[str, Company], dict[str, list[Contact]]]:
    now = context["now"]
    users: dict[str, User] = context["users"]
    teams = context["teams"]
    team_agents = context["team_agents"]
    phones = iter(_contact_phones(sum(len(items) for items in CONTACT_SPECS.values())))

    agents_by_team = {
        spec["key"]: team_agents[spec["key"]]
        for spec in TEAM_SPECS
    }
    company_counter: dict[str, int] = {"enterprise": 0, "digital": 0}
    companies: dict[str, Company] = {}
    contacts: dict[str, list[Contact]] = {}

    for company_index, spec in enumerate(COMPANY_SPECS):
        team_key = spec["team"]
        team_position = company_counter[team_key]
        company_counter[team_key] += 1
        team = teams[team_key]
        created_at = now - timedelta(days=420 - team_position * 32)
        company = Company(
            name=spec["name"],
            website=spec["website"],
            industry=spec["industry"],
            phone=spec["phone"],
            address=spec["address"],
            created_at=created_at,
            updated_at=now - timedelta(days=14 + (company_index % 9)),
        )
        db.add(company)
        db.flush()
        companies[spec["slug"]] = company

        domain = _domain(spec["website"])
        team_agents_list = agents_by_team[team_key]
        team_contacts: list[Contact] = []
        for contact_index, contact_spec in enumerate(CONTACT_SPECS[spec["slug"]]):
            owner = team_agents_list[(team_position + contact_index) % len(team_agents_list)]
            email = (
                f"{contact_spec['first_name'].lower()}."
                f"{contact_spec['last_name'].lower()}@{domain}"
            )
            contact = Contact(
                first_name=contact_spec["first_name"],
                last_name=contact_spec["last_name"],
                email=email,
                phone=next(phones),
                title=contact_spec["title"],
                company_id=company.id,
                owner_id=owner.id,
                created_at=created_at + timedelta(days=4 + contact_index * 2),
                updated_at=now - timedelta(days=6 + contact_index),
            )
            db.add(contact)
            db.flush()
            team_contacts.append(contact)
        contacts[spec["slug"]] = team_contacts

    db.flush()
    context["companies"] = companies
    context["contacts"] = contacts
    return companies, contacts
