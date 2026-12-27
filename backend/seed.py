import asyncio
import os
import secrets
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__))))

from sqlalchemy import func, select
from app.core.config import settings
from app.core.security import get_password_hash
from app.database.session import AsyncSessionLocal, init_db
from app.models.user import User, UserRole


def _generate_initial_password() -> str:
    return f"Sn!{secrets.token_urlsafe(12)}9A"


async def seed() -> None:
    if settings.ENVIRONMENT == "production" and not os.getenv("ALLOW_PROD_BOOTSTRAP"):
        raise RuntimeError("Refusing to run CLI demo seed in production without ALLOW_PROD_BOOTSTRAP=1.")

    await init_db()
    async with AsyncSessionLocal() as db:
        accounts = [
            (
                "Chief Security Admin",
                os.getenv("SEED_ADMIN_EMAIL", "admin@sentinel.gov.in"),
                UserRole.ADMINISTRATOR.value,
                os.getenv("SEED_ADMIN_PASSWORD"),
            ),
            (
                "Inspector Vikram Rao",
                os.getenv("SEED_INVESTIGATOR_EMAIL", "investigator@sentinel.gov.in"),
                UserRole.INVESTIGATOR.value,
                os.getenv("SEED_INVESTIGATOR_PASSWORD"),
            ),
            (
                "Officer Priya Sharma",
                os.getenv("SEED_OFFICER_EMAIL", "officer@sentinel.gov.in"),
                UserRole.VERIFICATION_OFFICER.value,
                os.getenv("SEED_OFFICER_PASSWORD"),
            ),
        ]

        created_notices = []
        for name, email, role, env_pw in accounts:
            normalized_email = email.strip().lower()
            res = await db.execute(select(User).where(func.lower(User.email) == normalized_email))
            if not res.scalars().first():
                generated = env_pw or _generate_initial_password()
                user = User(
                    name=name,
                    email=normalized_email,
                    role=role,
                    password_hash=get_password_hash(generated),
                    must_change_password=not bool(env_pw),
                )
                db.add(user)
                if env_pw:
                    created_notices.append(f"  - {role} ({email}): password set from environment")
                else:
                    created_notices.append(f"  - {role} ({email}): one-time password = {generated}")
        await db.commit()

        if created_notices:
            print("Bootstrap accounts created (change one-time credentials immediately):")
            for line in created_notices:
                print(line)
        else:
            print("All bootstrap accounts already exist.")


if __name__ == "__main__":
    asyncio.run(seed())
