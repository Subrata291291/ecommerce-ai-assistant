
from app.services.database import test_database_connection

if __name__ == "__main__":
    result = test_database_connection()

    print("Database connection successful!")
    print("Database:", result["database"])
    print("PostgreSQL:", result["postgresql_version"])
