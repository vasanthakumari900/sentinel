import sys
import os
import asyncio

sys.path.insert(0, os.path.abspath("backend"))

from app.database.session import init_db, AsyncSessionLocal
from app.models.user import User, UserRole
from app.core.security import get_password_hash
from sqlalchemy import select


async def seed():
    await init_db()
    async with AsyncSessionLocal() as db:
        demos = [
            ("Chief Security Admin", "admin@sentinel.gov.in", UserRole.ADMINISTRATOR.value, "SentinelAdmin@2026"),
            ("Inspector Vikram Rao", "investigator@sentinel.gov.in", UserRole.INVESTIGATOR.value, "Investigator@2026"),
            ("Officer Priya Sharma", "officer@sentinel.gov.in", UserRole.VERIFICATION_OFFICER.value, "Officer@2026")
        ]
        for name, email, role, password in demos:
            res = await db.execute(select(User).where(User.email == email))
            if not res.scalars().first():
                user = User(
                    name=name,
                    email=email,
                    role=role,
                    password_hash=get_password_hash(password)
                )
                db.add(user)
        await db.commit()
        print("Demo accounts successfully verified / seeded!")


if __name__ == "__main__":
    asyncio.run(seed())
