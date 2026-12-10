
import os
import ssl
import pg8000.dbapi
from dotenv import load_dotenv

load_dotenv()

from urllib.parse import urlparse, unquote

url = urlparse(os.getenv("DATABASE_URL"))

host = url.hostname
port = url.port or 5432

context = ssl.create_default_context(
    cafile="certs/prod-ca-2021.crt"
)

print("Testing PostgreSQL TLS negotiation...")

try:
    conn = pg8000.dbapi.connect(
        host=host,
        port=port,
        database=url.path.lstrip("/"),
        user=unquote(url.username or ""),
        password=unquote(url.password or ""),
        ssl_context=context,
        timeout=15,
    )

    cursor = conn.cursor()
    cursor.execute("SELECT version(), current_database()")
    result = cursor.fetchone()

    print("PostgreSQL TLS connection successful!")
    print("Database:", result[1])
    print("Version:", result[0].split(",")[0])

    cursor.close()
    conn.close()

except ssl.SSLCertVerificationError as error:
    print("Certificate verification failed:", error)

except Exception as error:
    print("Connection failed:", repr(error))
