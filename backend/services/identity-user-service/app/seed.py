"""Idempotent synthetic seed data (SDD §2.6). Refuses to run unless DATA_MODE=SYNTHETIC.

Usage: ``DEMO_USER_PASSWORD=... python -m app.seed``  (docker: ``make seed``)
The demo password comes from the environment; it is never stored in the repository.
"""

from __future__ import annotations

import asyncio
import os
import sys
from datetime import date
from uuid import UUID

from sqlalchemy import select

from app.config import Settings
from app.models import Profile, User
from app.security import hash_password, validate_password
from insurance_shared.common import Database

DEMO_USERS = [
    # id, email, role, full_name, phone, date_of_birth, city, state
    (
        UUID("0b6f6c8e-1f1a-4c1e-9f55-1c2a3b4c5d01"),
        "admin.demo@example.test",
        "ADMIN",
        "Demo Admin",
        None,
        None,
        None,
        None,
    ),
    (
        UUID("0b6f6c8e-1f1a-4c1e-9f55-1c2a3b4c5d02"),
        "agent.priya@example.test",
        "AGENT",
        "Priya Demo",
        "+919800000002",
        None,
        "Pune",
        "Maharashtra",
    ),
    (
        UUID("0b6f6c8e-1f1a-4c1e-9f55-1c2a3b4c5d03"),
        "client.arjun@example.test",
        "CLIENT",
        "Arjun Sample",
        "+919800000003",
        date(1990, 4, 12),
        "Bengaluru",
        "Karnataka",
    ),
]


async def seed(settings: Settings, password: str) -> list[str]:
    if settings.data_mode != "SYNTHETIC":
        raise SystemExit("Refusing to seed demo users: DATA_MODE is not SYNTHETIC")
    validate_password(password, None, field="DEMO_USER_PASSWORD")
    db = Database(settings.database_url)
    created = []
    try:
        async with db.sessionmaker() as session:
            for uid, email, role, name, phone, dob, city, state in DEMO_USERS:
                if await session.scalar(select(User.id).where(User.id == uid)):
                    continue
                user = User(
                    id=uid,
                    email=email,
                    password_hash=hash_password(password),
                    role=role,
                    status="ACTIVE",
                    is_synthetic=True,
                )
                user.profile = Profile(
                    full_name=name, phone=phone, date_of_birth=dob, city=city, state=state, country_code="IN"
                )
                session.add(user)
                created.append(email)
            await session.commit()
    finally:
        await db.dispose()
    return created


def main() -> None:
    password = os.environ.get("DEMO_USER_PASSWORD", "")
    if not password:
        sys.exit("Set DEMO_USER_PASSWORD (12+ characters) to seed demo users")
    created = asyncio.run(seed(Settings(), password))
    print(f"Seeded {len(created)} demo user(s): {', '.join(created) or 'already present'}")


if __name__ == "__main__":
    main()
