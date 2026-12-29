"""Reusable PostgreSQL connection helper using Psycopg 3.

Loads optional project-root .env variables via python-dotenv (without
overriding already-set environment variables), then reads:
    PGHOST, PGPORT, PGDATABASE, PGUSER, PGPASSWORD

No credentials are hardcoded or logged.
"""

import os
from pathlib import Path

from dotenv import load_dotenv
import psycopg

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DOTENV_PATH = PROJECT_ROOT / ".env"

# Load local .env if present; existing environment variables always take precedence.
load_dotenv(DOTENV_PATH, override=False)

REQUIRED_ENV_VARS = ("PGHOST", "PGPORT", "PGDATABASE", "PGUSER", "PGPASSWORD")


class DatabaseConfigError(ValueError):
    """Raised when required database environment variables are missing or invalid."""


def get_db_config() -> dict:
    """Read and validate PostgreSQL settings from environment variables.

    Returns a dict of keyword arguments suitable for psycopg.connect().
    Never includes secret values in error messages.
    """
    missing = [name for name in REQUIRED_ENV_VARS if not os.environ.get(name, "").strip()]
    if missing:
        missing_list = ", ".join(missing)
        raise DatabaseConfigError(
            f"Missing required environment variable(s): {missing_list}."
        )

    raw_port = os.environ["PGPORT"].strip()
    try:
        port = int(raw_port)
    except ValueError as exc:
        raise DatabaseConfigError("Environment variable PGPORT must be a valid integer.") from exc

    if not (1 <= port <= 65535):
        raise DatabaseConfigError("Environment variable PGPORT must be between 1 and 65535.")

    return {
        "host": os.environ["PGHOST"].strip(),
        "port": port,
        "dbname": os.environ["PGDATABASE"].strip(),
        "user": os.environ["PGUSER"].strip(),
        "password": os.environ["PGPASSWORD"],
    }


def get_connection(*, autocommit: bool = False, read_only: bool = False) -> psycopg.Connection:
    """Open and return a new Psycopg 3 connection to PostgreSQL.

    Callers should use the connection as a context manager:
        with get_connection() as conn:
            ...
    """
    config = get_db_config()
    conn = psycopg.connect(**config, autocommit=autocommit)
    if read_only:
        conn.read_only = True
    return conn
