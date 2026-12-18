"""Run from backend with python -m scripts.provision_admin."""

import argparse
import asyncio
from typing import Literal

from email_validator import EmailNotValidError, validate_email
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, settings
from app.core.security import hash_password
from app.database import AsyncSessionLocal, engine


class ProvisioningError(ValueError):
    pass


def _validated_credentials(config: Settings) -> tuple[str, str, str]:
    name = config.admin_name.strip()
    if not 1 <= len(name) <= 100 or "\x00" in name:
        raise ProvisioningError("ADMIN_NAME must contain 1 to 100 characters.")
    try:
        email = validate_email(config.admin_email.strip(), check_deliverability=False).normalized
    except EmailNotValidError:
        raise ProvisioningError("ADMIN_EMAIL must contain a valid email address.") from None
    if len(email) > 255:
        raise ProvisioningError("ADMIN_EMAIL must contain at most 255 characters.")
    password = config.admin_password.get_secret_value()
    if not password.strip() or not 15 <= len(password) <= 128 or "\x00" in password:
        raise ProvisioningError("ADMIN_PASSWORD must contain 15 to 128 characters.")
    return name, email, password


async def provision_admin(db: AsyncSession, config: Settings) -> Literal["created", "already_exists"]:
    name, email, password = _validated_credentials(config)
    async with db.begin():
        await db.execute(text("SET TRANSACTION ISOLATION LEVEL READ COMMITTED"))
        # Serialize the check and insert even when callers provide different emails.
        await db.execute(text("LOCK TABLE public.admins IN SHARE ROW EXCLUSIVE MODE"))
        existing = await db.execute(
            text("SELECT LOWER(email) = LOWER(:email) FROM public.admins LIMIT 2"),
            {"email": email},
        )
        matches = existing.scalars().all()
        if len(matches) > 1:
            raise ProvisioningError("Multiple administrators already exist. Provisioning stopped.")
        if matches:
            if matches[0]:
                return "already_exists"
            raise ProvisioningError("A different administrator already exists. Provisioning stopped.")

        await db.execute(
            text("""
                INSERT INTO public.admins (name, email, password_hash)
                VALUES (:name, :email, :password_hash)
            """),
            {"name": name, "email": email, "password_hash": hash_password(password)},
        )
    return "created"


async def main() -> int:
    try:
        async with AsyncSessionLocal() as db:
            result = await provision_admin(db, settings)
    except ProvisioningError as error:
        print(error)
        return 1
    except (SQLAlchemyError, OSError):
        print("Unable to provision the administrator. Check the database connection and admins table permissions.")
        return 1
    finally:
        await engine.dispose()

    if result == "already_exists":
        print("The configured administrator already exists. The existing password is unchanged.")
    else:
        print("Administrator account created.")
    return 0


if __name__ == "__main__":
    argparse.ArgumentParser(description="Provision the initial administrator in the configured database.").parse_args()
    raise SystemExit(asyncio.run(main()))
