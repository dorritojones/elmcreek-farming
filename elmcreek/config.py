import os

from sqlalchemy.engine import URL


def database_url():
    """Return the database URL, or None when no database is configured."""
    if os.getenv("DATABASE_URL"):
        return os.environ["DATABASE_URL"]
    if not os.getenv("DB_HOST"):
        return None
    # URL.create escapes the password, so any characters are safe.
    return URL.create(
        "postgresql+asyncpg",
        username=os.getenv("DB_USER", "elmcreek"),
        password=os.environ["DB_PASSWORD"],
        host=os.environ["DB_HOST"],
        port=int(os.getenv("DB_PORT", "5432")),
        database=os.getenv("DB_NAME", "elmcreek"),
    )


def flag(name):
    return os.getenv(name, "").lower() in ("1", "true", "yes")


def promotion_rules():
    """(days at the farm, paid contracts) needed to be proposed for Senior Operator."""
    return (int(os.getenv("PROMOTION_MIN_DAYS", "14")),
            int(os.getenv("PROMOTION_MIN_JOBS", "10")))
