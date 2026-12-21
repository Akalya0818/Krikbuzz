from __future__ import annotations

import logging

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import hash_password, normalize_email
from app.db.models import User

logger = logging.getLogger(__name__)


def ensure_admin_user(db: Session, raw_email: str, raw_password: str) -> str:
    """Idempotently bootstrap an admin user from environment variables.

    - Normalizes email.
    - Never promotes an existing fan silently.
    - Never overwrites an existing admin's password.
    - Never logs the password or hash.
    """
    email = normalize_email(raw_email)
    existing = db.execute(select(User).where(func.lower(User.email) == email)).scalar_one_or_none()

    if existing is not None:
        if existing.role != "admin":
            raise RuntimeError(
                f"Configured ADMIN_EMAIL ({email}) already exists with role='{existing.role}'. "
                "Refusing silent promotion to admin."
            )
        logger.info("Admin bootstrap skipped: administrator already exists (%s)", email)
        return "exists"

    admin = User(
        email=email,
        password_hash=hash_password(raw_password),
        name="Administrator",
        role="admin",
    )
    db.add(admin)
    db.commit()
    logger.info("Admin bootstrap created administrator account (%s)", email)
    return "created"
