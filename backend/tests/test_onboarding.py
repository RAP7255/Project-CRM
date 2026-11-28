import os

os.environ["DATABASE_URL"] = "sqlite:///:memory:"

from app.api.auth import complete_onboarding, get_onboarding
from app.core.database import Base, SessionLocal, engine
from app.core.security import hash_password
from app.models.user import User, UserRole
from app.schemas.auth import UserResponse


def test_onboarding_marker_starts_false_and_can_be_completed():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    user = User(
        email="agent@example.com",
        full_name="Sales Agent",
        hashed_password=hash_password("agentpass1"),
        role=UserRole.SALES_REPRESENTATIVE,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    assert get_onboarding(user) == {"completed": False}
    assert UserResponse.model_validate(user).onboarding_completed_at is None
    assert complete_onboarding(db, user) == {"completed": True}
    assert get_onboarding(user) == {"completed": True}
    assert UserResponse.model_validate(user).onboarding_completed_at is not None
    db.close()
