"""Create (or promote) a platform_admin account.

    python -m scripts.create_admin --email admin@example.org --name "Admin" --wilaya Algiers
The password is prompted for (or read from --password).
"""

import argparse
import asyncio
import getpass

from sqlalchemy import select

from app.core.database import SessionLocal, engine
from app.core.security import hash_password
from app.core.wilayas import normalize_wilaya
from app.models import User, UserRole


async def main(email: str, name: str, wilaya: str, password: str | None) -> None:
    email = email.lower()
    async with SessionLocal() as session:
        user = await session.scalar(select(User).where(User.email == email))
        if user:
            user.role = UserRole.PLATFORM_ADMIN
            print(f"Promoted existing user {email} to platform_admin")
        else:
            password = password or getpass.getpass("Password: ")
            if len(password) < 8:
                raise SystemExit("Password must be at least 8 characters")
            session.add(
                User(
                    full_name=name,
                    email=email,
                    password_hash=hash_password(password),
                    role=UserRole.PLATFORM_ADMIN,
                    wilaya=normalize_wilaya(wilaya),
                )
            )
            print(f"Created platform_admin {email}")
        await session.commit()
    await engine.dispose()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--email", required=True)
    p.add_argument("--name", default="Platform Admin")
    p.add_argument("--wilaya", default="Algiers")
    p.add_argument("--password")
    a = p.parse_args()
    asyncio.run(main(a.email, a.name, a.wilaya, a.password))
