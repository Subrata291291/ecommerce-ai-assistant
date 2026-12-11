
import os
import ssl
from urllib.parse import urlparse, unquote
from pathlib import Path

import pg8000.dbapi
from dotenv import load_dotenv

load_dotenv()

CERT_PATH = os.path.join(
    os.path.dirname(__file__),
    "certs",
    "prod-ca-2021.crt"
)

ca_cert_path = Path(__file__).parent / "certs" / "prod-ca-2021.crt"

ssl_context = ssl.create_default_context(
    cafile=str(ca_cert_path)
)

DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL is missing from .env")


def test_database_connection():
    parsed = urlparse(DATABASE_URL)

    connection = pg8000.dbapi.connect(
        host=parsed.hostname,
        port=parsed.port or 5432,
        database=parsed.path.lstrip("/"),
        user=unquote(parsed.username or ""),
        password=unquote(parsed.password or ""),
        ssl_context=ssl_context,
        timeout=15,
    )
    try:
        cursor = connection.cursor()

        cursor.execute("""
            SELECT current_database(), current_user, version()
        """)

        result = cursor.fetchone()

        print("Database connection successful!")
        print("Database:", result[0])
        print("User:", result[1])
        print("PostgreSQL:", result[2].split(",")[0])

        cursor.close()

    finally:
        connection.close()


if __name__ == "__main__":
    test_database_connection()
