"""Create the two software-solutions sales teams and their reporting lines."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.models.team import Team, UserTeam
from app.models.territory import Territory
from app.models.user import User
from app.models.user import UserRole

TEAM_SPECS: list[dict[str, Any]] = [
    {
        "key": "enterprise",
        "name": "Enterprise Solutions",
        "department": "Enterprise Technology Sales",
        "description": (
            "Enterprise software, cloud migration, cybersecurity, and managed services "
            "for BFSI, manufacturing, healthcare, and logistics accounts across West India."
        ),
        "territory": {
            "name": "West India Enterprise",
            "region": "West India",
            "description": (
                "Mumbai, Pune, Nashik, Ahmedabad, and Jaipur enterprise accounts."
            ),
        },
        "manager": "ritesh_deshpande",
        "agents": [
            "prachi_kumbhar",
            "aryan_nikam",
            "purva_patil",
            "tanvi_patil",
            "soham_mane",
        ],
    },
    {
        "key": "digital",
        "name": "Digital Transformation",
        "department": "Digital & Cloud Sales",
        "description": (
            "Digital transformation, data platforms, workflow automation, SaaS licensing, "
            "and application modernization for growth accounts across South and Central India."
        ),
        "territory": {
            "name": "South India Digital",
            "region": "South India",
            "description": (
                "Bengaluru, Hyderabad, Chennai, Coimbatore, Madurai, and Visakhapatnam accounts."
            ),
        },
        "manager": "karan_khabale",
        "agents": [
            "omkar_bagade",
            "audumbar_sawant",
            "saish_patil",
            "shivraj_patil",
            "omkar_jadhav",
        ],
    },
]


def provision_organization(
    db: Session, context: dict[str, Any]
) -> tuple[dict[str, Team], dict[str, Territory], dict[str, list[User]]]:
    """Create territories, teams, manager assignments, and explicit memberships."""

    now = context["now"]
    users: dict[str, User] = context["users"]
    teams: dict[str, Team] = {}
    territories: dict[str, Territory] = {}
    team_agents: dict[str, list[User]] = {}

    for index, spec in enumerate(TEAM_SPECS):
        territory = Territory(
            name=spec["territory"]["name"],
            region=spec["territory"]["region"],
            description=spec["territory"]["description"],
            is_active=True,
            created_at=now - timedelta(days=700 - index * 30),
            updated_at=now - timedelta(days=80),
        )
        db.add(territory)
        db.flush()

        manager = users[spec["manager"]]
        team = Team(
            name=spec["name"],
            department=spec["department"],
            description=spec["description"],
            manager_id=manager.id,
            is_active=True,
            created_at=now - timedelta(days=680 - index * 25),
            updated_at=now - timedelta(days=45),
        )
        db.add(team)
        db.flush()

        manager.team_id = team.id
        manager.territory_id = territory.id
        manager.manager_id = None
        manager.role = UserRole.SALES_MANAGER
        manager.updated_at = now - timedelta(days=40)
        db.add(UserTeam(user_id=manager.id, team_id=team.id, is_primary=True))

        agents: list[User] = []
        for agent_index, slug in enumerate(spec["agents"]):
            agent = users[slug]
            agent.team_id = team.id
            agent.manager_id = manager.id
            agent.territory_id = territory.id
            agent.role = UserRole.SALES_REPRESENTATIVE
            agent.updated_at = now - timedelta(days=max(1, 30 - agent_index))
            db.add(UserTeam(user_id=agent.id, team_id=team.id, is_primary=True))
            agents.append(agent)

        teams[spec["key"]] = team
        territories[spec["key"]] = territory
        team_agents[spec["key"]] = agents

    db.flush()
    context["teams"] = teams
    context["territories"] = territories
    context["team_agents"] = team_agents
    return teams, territories, team_agents
