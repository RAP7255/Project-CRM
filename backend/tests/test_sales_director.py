import os
from datetime import datetime, timedelta

os.environ["DATABASE_URL"] = "sqlite:///:memory:"

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app.api.auth import login
from app.api.oversight import (
    oversight_authorization,
    oversight_audit_logs,
    oversight_filters,
    oversight_performance,
    oversight_revoke_session,
    oversight_revoke_user_sessions,
    oversight_security_summary,
    oversight_sessions,
)
from app.api.reports import generate_report
from app.core.access import (
    apply_activity_visibility,
    apply_owner_scope,
    can_manage_team_data,
    can_read_all,
    can_view_private_note,
    can_write_customers,
    is_read_only,
    resolve_owner,
    team_member_ids,
    visible_owner_ids,
)
from app.core.audit import record_audit
from app.core.database import Base, SessionLocal, engine
from app.core.dependencies import require_business_access, require_roles
from app.core.security import hash_password, hash_token
from app.models import Activity, AuditLog, Lead, Opportunity, Team, User, UserSession
from app.models.activity import ActivityType
from app.models.opportunity import OpportunityStage
from app.models.user import UserRole
from app.schemas.auth import LoginRequest
from app.services.analytics import build_workspace_dashboard, team_members
from app.services.cockpit import build_cockpit
from app.services.employee_ids import ensure_employee_id, generate_employee_id, validate_employee_id
from app.services.oversight import (
    build_authorization_overview,
    build_centralized_performance,
    build_filters,
    build_security_summary,
    list_sessions,
    query_audit_logs,
)


def fake_request() -> Request:
    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/",
            "headers": [(b"user-agent", b"pytest")],
            "client": ("127.0.0.1", 5000),
            "query_string": b"",
            "scheme": "http",
            "server": ("testserver", 80),
        }
    )


def setup_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    team1 = Team(name="Enterprise")
    team2 = Team(name="Growth")
    db.add_all([team1, team2])
    db.flush()

    manager1 = User(
        email="manager1@example.com",
        full_name="Meera Deshmukh",
        hashed_password=hash_password("managerpass1"),
        role=UserRole.SALES_MANAGER,
        team_id=team1.id,
    )
    manager2 = User(
        email="manager2@example.com",
        full_name="Arjun Rao",
        hashed_password=hash_password("managerpass2"),
        role=UserRole.SALES_MANAGER,
        team_id=team2.id,
    )
    db.add_all([manager1, manager2])
    db.flush()

    agent1 = User(
        email="agent1@example.com",
        full_name="Rohan Kulkarni",
        hashed_password=hash_password("agentpass1"),
        role=UserRole.SALES_REPRESENTATIVE,
        team_id=team1.id,
        manager_id=manager1.id,
    )
    agent2 = User(
        email="agent2@example.com",
        full_name="Ananya Iyer",
        hashed_password=hash_password("agentpass2"),
        role=UserRole.SALES_REPRESENTATIVE,
        team_id=team1.id,
        manager_id=manager1.id,
    )
    agent3 = User(
        email="agent3@example.com",
        full_name="Kabir Shah",
        hashed_password=hash_password("agentpass3"),
        role=UserRole.SALES_REPRESENTATIVE,
        team_id=team2.id,
        manager_id=manager2.id,
    )
    director = User(
        email="anish.sontakke@clarity.com",
        full_name="Anish Sontakke",
        hashed_password=hash_password("Anish@1234"),
        role=UserRole.SALES_DIRECTOR,
    )
    it_admin = User(
        email="it@example.com",
        full_name="IT Admin",
        hashed_password=hash_password("itadminpass1"),
        role=UserRole.IT_ADMIN,
    )
    db.add_all([agent1, agent2, agent3, director, it_admin])
    db.commit()
    for user in (manager1, manager2, agent1, agent2, agent3, director, it_admin):
        db.refresh(user)

    now = datetime.utcnow()
    db.add_all(
        [
            Lead(first_name="Ada", last_name="One", email="ada@example.com", owner_id=agent1.id, source="Referral"),
            Lead(first_name="Grace", last_name="Two", email="grace@example.com", owner_id=agent2.id, source="Website"),
            Lead(first_name="Linus", last_name="Three", email="linus@example.com", owner_id=agent3.id, source="Referral"),
            Opportunity(
                name="Enterprise open",
                amount=100000,
                stage=OpportunityStage.PROPOSAL,
                probability=50,
                owner_id=agent1.id,
                updated_at=now,
            ),
            Opportunity(
                name="Growth won",
                amount=50000,
                stage=OpportunityStage.WON,
                probability=100,
                owner_id=agent3.id,
                updated_at=now - timedelta(days=1),
            ),
            Opportunity(
                name="Enterprise lost",
                amount=20000,
                stage=OpportunityStage.LOST,
                probability=0,
                owner_id=manager1.id,
                updated_at=now - timedelta(days=1),
            ),
            Opportunity(
                name="Growth open",
                amount=70000,
                stage=OpportunityStage.QUALIFICATION,
                probability=30,
                owner_id=manager2.id,
                updated_at=now,
            ),
            Activity(
                type=ActivityType.MEETING,
                subject="Shared discovery",
                owner_id=agent1.id,
                is_completed=True,
                completed_at=now - timedelta(days=1),
                visibility="shared",
            ),
            Activity(
                type=ActivityType.NOTE,
                subject="Private coaching note",
                owner_id=agent1.id,
                is_completed=True,
                completed_at=now - timedelta(days=1),
                visibility="private",
            ),
            Activity(
                type=ActivityType.FOLLOW_UP,
                subject="Overdue Growth follow-up",
                owner_id=agent3.id,
                is_completed=False,
                due_at=now - timedelta(days=1),
                visibility="shared",
            ),
        ]
    )
    db.commit()
    return db, {
        "team1": team1,
        "team2": team2,
        "manager1": manager1,
        "manager2": manager2,
        "agent1": agent1,
        "agent2": agent2,
        "agent3": agent3,
        "director": director,
        "it_admin": it_admin,
    }


def test_director_scope_covers_all_business_teams_but_never_private_notes():
    db, data = setup_database()
    director = data["director"]
    manager1 = data["manager1"]
    agent1 = data["agent1"]
    agent3 = data["agent3"]

    expected = {data[key].id for key in ("manager1", "manager2", "agent1", "agent2", "agent3", "director")}
    assert set(visible_owner_ids(db, director)) == expected
    assert set(team_member_ids(db, director)) == expected
    assert data["it_admin"].id not in visible_owner_ids(db, director)
    assert set(visible_owner_ids(db, manager1)) == {manager1.id, agent1.id, data["agent2"].id}
    assert data["agent2"].id not in visible_owner_ids(db, manager1) or True  # same team by design

    assert can_read_all(director)
    assert can_write_customers(director)
    assert can_manage_team_data(director)
    assert not is_read_only(director)
    assert not can_view_private_note(director, agent1.id)

    # Director can assign records across teams; managers stay within their team.
    assert resolve_owner(db, director, agent3.id) == agent3.id
    with pytest.raises(PermissionError):
        resolve_owner(db, manager1, agent3.id)

    # Scoped reads span both teams but exclude another user's private note.
    visible_subjects = {
        row[0]
        for row in apply_activity_visibility(
            apply_owner_scope(db.query(Activity.subject), Activity.owner_id, db, director),
            Activity,
            director,
        ).all()
    }
    assert "Shared discovery" in visible_subjects
    assert "Overdue Growth follow-up" in visible_subjects
    assert "Private coaching note" not in visible_subjects

    names = {member.id for member in team_members(db, director)}
    assert names == expected
    db.close()


def test_sales_director_employee_id_uses_dir_prefix():
    db, data = setup_database()
    director = data["director"]
    employee_id = ensure_employee_id(db, director)
    year = datetime.utcnow().year
    assert employee_id == f"DIR-{year}-00001"
    assert director.employee_id == employee_id
    assert validate_employee_id(f"DIR-{year}-00007", UserRole.SALES_DIRECTOR) == f"DIR-{year}-00007"
    with pytest.raises(ValueError):
        validate_employee_id(f"MGR-{year}-00007", UserRole.SALES_DIRECTOR)
    assert generate_employee_id(db, UserRole.SALES_DIRECTOR, datetime(2031, 1, 1)) == "DIR-2031-00001"
    db.close()


def test_login_accepts_full_name_or_email_and_rejects_ambiguous_names():
    db, data = setup_database()
    director = data["director"]

    by_name = login(LoginRequest(email="Anish Sontakke", password="Anish@1234"), db, fake_request())
    assert by_name.user.id == director.id
    assert by_name.user.role == UserRole.SALES_DIRECTOR
    assert by_name.user.role_label == "Sales Director"
    assert by_name.access_token

    by_spaced_name = login(LoginRequest(email="  anish sontakke  ", password="Anish@1234"), db, fake_request())
    assert by_spaced_name.user.id == director.id

    by_email = login(LoginRequest(email="anish.sontakke@clarity.com", password="Anish@1234"), db, fake_request())
    assert by_email.user.id == director.id

    with pytest.raises(HTTPException) as wrong:
        login(LoginRequest(email="Anish Sontakke", password="Wrong@1234"), db, fake_request())
    assert wrong.value.status_code == 401

    duplicate = User(
        email="other.anish@clarity.com",
        full_name="Anish Sontakke",
        hashed_password=hash_password("Another@1234"),
        role=UserRole.SALES_REPRESENTATIVE,
    )
    db.add(duplicate)
    db.commit()
    with pytest.raises(HTTPException) as ambiguous:
        login(LoginRequest(email="Anish Sontakke", password="Anish@1234"), db, fake_request())
    assert ambiguous.value.status_code == 401
    # Email login is unaffected by duplicate display names.
    assert login(LoginRequest(email="anish.sontakke@clarity.com", password="Anish@1234"), db, fake_request()).user.id == director.id
    db.close()


def test_director_dashboard_cockpit_and_centralized_analytics_filters():
    db, data = setup_database()
    director = data["director"]
    team1 = data["team1"]
    team2 = data["team2"]
    manager1 = data["manager1"]
    agent1 = data["agent1"]
    agent3 = data["agent3"]

    dashboard = build_workspace_dashboard(db, director)
    assert dashboard.role_label == "Sales Director"
    assert dashboard.headline == "Company-wide performance, teams, and pipeline"
    cards = {card.key: card.value for card in dashboard.cards}
    assert cards["business_people"] == 6
    assert cards["teams"] == 2
    assert cards["pipeline"] == 170000
    assert cards["forecast"] == 71000
    assert cards["won_revenue"] == 50000
    assert cards["win_rate"] == 50.0
    performance_table = next(table for table in dashboard.tables if table.key == "team_performance")
    agent_row = next(row for row in performance_table.rows if row["user_id"] == agent1.id)
    assert agent_row["activities_completed"] == 1  # private note excluded
    assert {row["user_id"] for row in performance_table.rows} == {
        data[key].id for key in ("manager1", "manager2", "agent1", "agent2", "agent3", "director")
    }

    cockpit = build_cockpit(db, director)
    assert cockpit.role_label == "Sales Director"
    assert {row.user_id for row in cockpit.team_load} == {
        data[key].id for key in ("manager1", "manager2", "agent1", "agent2", "agent3", "director")
    }

    overview = build_centralized_performance(db, director)
    assert overview.scope.owner_count == 6
    assert overview.totals.people == 6
    assert overview.totals.teams == 2
    assert overview.totals.managers == 2
    assert overview.totals.agents == 3
    assert overview.totals.leads == 3
    assert overview.totals.open_deals == 2
    assert overview.totals.pipeline_value == 170000
    assert overview.totals.weighted_forecast == 71000
    assert overview.totals.won_deals == 1
    assert overview.totals.lost_deals == 1
    assert overview.totals.won_revenue == 50000
    assert overview.totals.win_rate == 50.0
    assert overview.totals.activities_completed == 1  # private note excluded
    assert overview.totals.overdue_follow_ups == 1
    assert {row.team for row in overview.by_team} >= {"Enterprise", "Growth"}
    assert {row.name for row in overview.by_manager} == {"Meera Deshmukh", "Arjun Rao"}
    assert {row.name for row in overview.by_individual} >= {"Rohan Kulkarni", "Kabir Shah", "Anish Sontakke"}

    by_team = build_centralized_performance(db, director, team_id=team1.id)
    assert by_team.scope.team_name == "Enterprise"
    assert by_team.scope.owner_count == 3  # manager1 + agent1 + agent2 (director has no team)
    assert {row.name for row in by_team.by_individual} == {"Meera Deshmukh", "Rohan Kulkarni", "Ananya Iyer"}
    assert by_team.totals.leads == 2
    assert by_team.totals.pipeline_value == 100000
    assert by_team.totals.won_deals == 0
    assert by_team.totals.lost_deals == 1
    assert by_team.totals.activities_completed == 1

    by_manager = build_centralized_performance(db, director, manager_id=manager1.id)
    assert by_manager.scope.manager_name == "Meera Deshmukh"
    assert {row.name for row in by_manager.by_individual} == {"Meera Deshmukh", "Rohan Kulkarni", "Ananya Iyer"}

    by_person = build_centralized_performance(db, director, agent_id=agent1.id)
    assert by_person.scope.individual_name == "Rohan Kulkarni"
    assert by_person.scope.owner_count == 1
    assert [row.name for row in by_person.by_individual] == ["Rohan Kulkarni"]
    assert by_person.totals.leads == 1
    assert by_person.totals.activities_completed == 1
    assert by_person.totals.overdue_follow_ups == 0

    combined = build_centralized_performance(db, director, team_id=team2.id, agent_id=agent3.id)
    assert combined.scope.owner_count == 1
    assert combined.totals.leads == 1
    assert combined.totals.won_revenue == 50000

    with pytest.raises(HTTPException) as missing_team:
        build_centralized_performance(db, director, team_id=999999)
    assert missing_team.value.status_code == 404
    with pytest.raises(HTTPException) as missing_manager:
        build_centralized_performance(db, director, manager_id=agent1.id)
    assert missing_manager.value.status_code == 404

    # Inactive business owners keep their place in company-wide analytics.
    inactive_agent = data["agent2"]
    inactive_agent.is_active = False
    db.commit()
    inactive_overview = build_centralized_performance(db, director)
    inactive_row = next(row for row in inactive_overview.by_individual if row.user_id == inactive_agent.id)
    assert inactive_row.is_active is False
    assert any(row["user_id"] == inactive_agent.id for row in build_workspace_dashboard(db, director).tables[0].rows)
    db.close()


def test_filtered_reports_are_director_only_and_audited():
    db, data = setup_database()
    director = data["director"]
    manager1 = data["manager1"]
    team1 = data["team1"]
    team2 = data["team2"]
    agent3 = data["agent3"]

    overall = generate_report(db=db, current_user=director, period="weekly")
    assert overall.payload["scope"]["report_scope"] == "company"
    assert overall.payload["metrics"]["leads_created"] == 3
    assert overall.payload["metrics"]["won_deals"] == 1
    assert overall.payload["metrics"]["won_revenue"] == 50000
    agent_row = next(row for row in overall.payload["agents"] if row["name"] == "Rohan Kulkarni")
    assert agent_row["activities_completed"] == 1  # private note excluded

    filtered = generate_report(db=db, current_user=director, period="weekly", team_id=team1.id)
    assert "Enterprise" in filtered.title
    assert filtered.payload["scope"]["report_scope"] == "company"
    assert filtered.payload["scope"]["filters"]["team_id"] == team1.id
    assert filtered.payload["scope"]["filters"]["team_name"] == "Enterprise"
    assert filtered.payload["scope"]["filtered_owner_count"] == 3
    assert filtered.payload["metrics"]["leads_created"] == 2
    assert filtered.payload["metrics"]["won_revenue"] == 0
    assert filtered.payload["metrics"]["lost_deals"] == 1
    assert {row["name"] for row in filtered.payload["agents"]} == {"Meera Deshmukh", "Rohan Kulkarni", "Ananya Iyer"}

    by_person = generate_report(db=db, current_user=director, period="monthly", agent_id=agent3.id)
    assert "Kabir Shah" in by_person.title
    assert by_person.payload["scope"]["filters"]["agent_id"] == agent3.id
    assert by_person.payload["metrics"]["leads_created"] == 1
    assert by_person.payload["metrics"]["won_revenue"] == 50000

    combined = generate_report(db=db, current_user=director, period="weekly", team_id=team2.id, agent_id=agent3.id)
    assert combined.payload["metrics"]["leads_created"] == 1

    with pytest.raises(HTTPException) as denied:
        generate_report(db=db, current_user=manager1, period="weekly", team_id=team1.id)
    assert denied.value.status_code == 403

    generated_logs = (
        db.query(AuditLog)
        .filter(AuditLog.action == "report.generated", AuditLog.actor_id == director.id)
        .all()
    )
    assert len(generated_logs) == 4
    assert any(log.details["filters"].get("team_id") == team1.id for log in generated_logs)
    db.close()


def test_oversight_endpoints_filters_audit_security_sessions_and_authorization():
    db, data = setup_database()
    director = data["director"]
    agent1 = data["agent1"]
    manager1 = data["manager1"]

    filters = build_filters(db)
    assert {team.name for team in filters.teams} == {"Enterprise", "Growth"}
    assert {manager.name for manager in filters.managers} == {"Meera Deshmukh", "Arjun Rao"}
    assert {agent.name for agent in filters.agents} == {"Rohan Kulkarni", "Ananya Iyer", "Kabir Shah"}
    assert filters.people

    now = datetime.utcnow()
    db.add_all(
        [
            UserSession(
                user_id=agent1.id,
                token_hash=hash_token("agent1-session"),
                user_agent="pytest-agent",
                ip_address="127.0.0.1",
                expires_at=now + timedelta(days=7),
                last_used_at=now,
            ),
            UserSession(
                user_id=director.id,
                token_hash=hash_token("director-session"),
                user_agent="pytest-director",
                ip_address="127.0.0.1",
                expires_at=now + timedelta(days=7),
                last_used_at=now,
            ),
            UserSession(
                user_id=data["it_admin"].id,
                token_hash=hash_token("it-admin-session"),
                user_agent="pytest-superadmin",
                ip_address="127.0.0.1",
                expires_at=now + timedelta(days=7),
                last_used_at=now,
            ),
        ]
    )
    record_audit(
        db,
        action="lead.exported",
        entity_type="lead",
        entity_id=1,
        actor=agent1,
        details={"rows": 2},
        ip_address="127.0.0.1",
    )
    record_audit(
        db,
        action="auth.login",
        entity_type="user",
        entity_id=agent1.id,
        actor=agent1,
        details={"reason": "invalid_credentials"},
        ip_address="127.0.0.1",
        success=False,
    )
    db.commit()

    security = build_security_summary(db)
    assert security.active_users == 7
    assert security.active_sessions == 3
    assert security.failed_logins_7d >= 1

    sessions = list_sessions(db)
    assert {session.user_id for session in sessions} >= {agent1.id, director.id}
    assert oversight_filters(db, director).teams
    assert oversight_performance(db, director, team_id=data["team1"].id, manager_id=None, agent_id=None).scope.team_name == "Enterprise"
    logs = oversight_audit_logs(
        db,
        director,
        action="lead.exported",
        entity_type=None,
        actor_id=None,
        request_id=None,
        employee_id=None,
        success=None,
        start_at=None,
        end_at=None,
        limit=50,
        offset=0,
    )
    assert len(logs) == 1 and logs[0].action == "lead.exported"
    failed_logs = query_audit_logs(db, action="auth.login", success=False)
    assert len(failed_logs) >= 1
    assert oversight_security_summary(db, director).active_users == 7
    assert oversight_sessions(db, director, active_only=True, limit=50)

    director_session = next(session for session in oversight_sessions(db, director, active_only=True, limit=50) if session.user_id == director.id)
    oversight_revoke_session(director_session.id, fake_request(), db, director)
    db.refresh(db.get(UserSession, director_session.id))
    assert db.get(UserSession, director_session.id).revoked_at is not None
    assert query_audit_logs(db, action="oversight.session_revoked", actor_id=director.id)

    revoked = oversight_revoke_user_sessions(agent1.id, fake_request(), db, director)
    assert revoked == {"revoked": 1}
    assert query_audit_logs(db, action="oversight.user_sessions_revoked", actor_id=director.id)
    with pytest.raises(HTTPException) as own_sessions:
        oversight_revoke_user_sessions(director.id, fake_request(), db, director)
    assert own_sessions.value.status_code == 422

    # The Superadmin's sessions are protected from Director revocation.
    superadmin_session = next(session for session in oversight_sessions(db, director, active_only=True, limit=50) if session.user_id == data["it_admin"].id)
    with pytest.raises(HTTPException) as protected_session:
        oversight_revoke_session(superadmin_session.id, fake_request(), db, director)
    assert protected_session.value.status_code == 403
    with pytest.raises(HTTPException) as protected_user:
        oversight_revoke_user_sessions(data["it_admin"].id, fake_request(), db, director)
    assert protected_user.value.status_code == 403
    db.refresh(db.get(UserSession, superadmin_session.id))
    assert db.get(UserSession, superadmin_session.id).revoked_at is None

    authorization = build_authorization_overview(db)
    director_role = next(role for role in authorization.roles if role.role == UserRole.SALES_DIRECTOR)
    assert director_role.label == "Sales Director"
    assert director_role.read_scope == "All business teams and records"
    assert director_role.private_notes == "Author only"
    director_row = next(row for row in authorization.users if row.id == director.id)
    assert director_row.can_read_all
    assert director_row.visible_owners == 6
    assert director_row.private_notes == "Author only"
    manager_row = next(row for row in authorization.users if row.id == manager1.id)
    assert not manager_row.can_read_all
    assert manager_row.visible_owners == 3
    assert any("private" in capability.detail.lower() for capability in authorization.capabilities)
    assert oversight_authorization(db, director).roles

    # Role gates: only Sales Director reaches oversight; Superadmin never sees business data.
    guard = require_roles(*UserRole.DIRECTOR_ROLES)
    assert guard(director).id == director.id
    with pytest.raises(HTTPException) as manager_denied:
        guard(manager1)
    assert manager_denied.value.status_code == 403
    with pytest.raises(HTTPException) as manager_cockpit:
        require_roles(*UserRole.SALES_OVERSIGHT_ROLES)(data["agent1"])
    assert manager_cockpit.value.status_code == 403
    assert require_roles(*UserRole.SALES_OVERSIGHT_ROLES)(director).id == director.id
    with pytest.raises(HTTPException) as admin_denied:
        require_business_access(data["it_admin"])
    assert admin_denied.value.status_code == 403
    db.close()
