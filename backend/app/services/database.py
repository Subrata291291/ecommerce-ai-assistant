
import os
import ssl

from pathlib import Path
from urllib.parse import urlparse, unquote

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL is missing")


# Parse the database URL
parsed = urlparse(DATABASE_URL)

# SSL certificate path
BASE_DIR = Path(__file__).resolve().parents[2]

CERT_PATH = Path(
    os.getenv(
        "DB_SSL_CA_PATH",
        str(BASE_DIR / "certs" / "prod-ca-2021.crt")
    )
)

if not CERT_PATH.exists():
    raise FileNotFoundError(f"SSL certificate not found: {CERT_PATH}")

# Secure SSL context
ssl_context = ssl.create_default_context(
    cafile=str(CERT_PATH)
)

# Build SQLAlchemy connection URL
database_url = URL.create(
    drivername="postgresql+pg8000",
    username=unquote(parsed.username or ""),
    password=unquote(parsed.password or ""),
    host=parsed.hostname,
    port=parsed.port or 5432,
    database=parsed.path.lstrip("/"),
)

# Create database engine
engine = create_engine(
    database_url,
    pool_pre_ping=True,
    pool_size=5,
    max_overflow=5,
    connect_args={
        "ssl_context": ssl_context,
        "timeout": 15,
    },
)


def test_database_connection():
    with engine.connect() as connection:
        result = connection.execute(
            text("SELECT current_database(), version()")
        )

        database, version = result.fetchone()

        return {
            "success": True,
            "database": database,
            "postgresql_version": version.split(",")[0],
        }
