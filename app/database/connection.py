"""Read-only PostgreSQL connection and live schema metadata for ClarifySQL."""

from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import URL, create_engine, text

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")

_REQUIRED_ENV = ("READONLY_DB_USER", "READONLY_DB_PASSWORD", "DB_HOST", "DB_NAME")
_missing = [name for name in _REQUIRED_ENV if not os.getenv(name)]
if _missing:
    raise RuntimeError(
        "Missing required .env settings: " + ", ".join(_missing)
        + ". Add the read-only database credentials and DB connection settings."
    )

reader_url = URL.create(
    "postgresql+psycopg",
    username=os.getenv("READONLY_DB_USER"),
    password=os.getenv("READONLY_DB_PASSWORD"),
    host=os.getenv("DB_HOST"),
    port=int(os.getenv("DB_PORT", "5432")),
    database=os.getenv("DB_NAME"),
)

reader_engine = create_engine(reader_url, pool_pre_ping=True, connect_args={"sslmode": "require"})

SCHEMA_QUERY = """
SELECT table_name, column_name, data_type, is_nullable
FROM information_schema.columns
WHERE table_schema = 'public'
ORDER BY table_name, ordinal_position;
"""

FOREIGN_KEY_QUERY = """
SELECT
    tc.table_name,
    kcu.column_name,
    ccu.table_name AS referenced_table,
    ccu.column_name AS referenced_column
FROM information_schema.table_constraints AS tc
JOIN information_schema.key_column_usage AS kcu
    ON tc.constraint_name = kcu.constraint_name
    AND tc.constraint_schema = kcu.constraint_schema
    AND tc.table_name = kcu.table_name
JOIN information_schema.constraint_column_usage AS ccu
    ON tc.constraint_name = ccu.constraint_name
    AND tc.constraint_schema = ccu.constraint_schema
WHERE tc.constraint_schema = 'public'
  AND tc.constraint_type = 'FOREIGN KEY'
ORDER BY tc.table_name;
"""

PRIMARY_KEY_QUERY = """
SELECT
    tc.table_name,
    kcu.column_name
FROM information_schema.table_constraints AS tc
JOIN information_schema.key_column_usage AS kcu
    ON tc.constraint_name = kcu.constraint_name
    AND tc.constraint_schema = kcu.constraint_schema
    AND tc.table_name = kcu.table_name
WHERE tc.constraint_schema = 'public'
  AND tc.constraint_type = 'PRIMARY KEY'
ORDER BY tc.table_name, kcu.ordinal_position;
"""

try:
    with reader_engine.connect() as connection:
        read_only = connection.execute(
            text("SHOW transaction_read_only")
        ).scalar_one()

        if read_only != "on":
            raise RuntimeError(
                "The configured database role is not read-only. "
                "Use the read-only database credentials in .env."
            )

        schema_info = pd.read_sql_query(SCHEMA_QUERY, connection)
        foreign_keys = pd.read_sql_query(FOREIGN_KEY_QUERY, connection)
        primary_keys = pd.read_sql_query(PRIMARY_KEY_QUERY, connection)

except Exception as error:
    reader_engine.dispose()
    raise RuntimeError(
        f"Could not connect to the ClarifySQL database or inspect its schema: {error}"
    ) from error

# Application-level relationships for the Olist dataset.
# These relationships were checked during dataset validation.
# PostgreSQL itself does not currently declare these as FK constraints.

if foreign_keys.empty:

    foreign_keys = pd.DataFrame(
        [
            {
                "table_name": "orders",
                "column_name": "customer_id",
                "referenced_table": "customers",
                "referenced_column": "customer_id"
            },
            {
                "table_name": "order_items",
                "column_name": "order_id",
                "referenced_table": "orders",
                "referenced_column": "order_id"
            },
            {
                "table_name": "order_items",
                "column_name": "product_id",
                "referenced_table": "products",
                "referenced_column": "product_id"
            },
            {
                "table_name": "order_items",
                "column_name": "seller_id",
                "referenced_table": "sellers",
                "referenced_column": "seller_id"
            },
            {
                "table_name": "payments",
                "column_name": "order_id",
                "referenced_table": "orders",
                "referenced_column": "order_id"
            },
            {
                "table_name": "reviews",
                "column_name": "order_id",
                "referenced_table": "orders",
                "referenced_column": "order_id"
            },
            {
                "table_name": "products",
                "column_name": "product_category_name",
                "referenced_table": "product_categories",
                "referenced_column": "product_category_name"
            }
        ],
        columns=[
            "table_name",
            "column_name",
            "referenced_table",
            "referenced_column"
        ]
    )



if schema_info.empty:
    reader_engine.dispose()
    raise RuntimeError(
        "No public tables were found. Check that the read-only role can access "
        "the ClarifySQL database schema."
    )

ALLOWED_TABLES = {
    "customers",
    "orders",
    "order_items",
    "payments",
    "reviews",
    "products",
    "sellers",
    "product_categories",
}

ALLOWED_COLUMNS = {
    table: set(group["column_name"].str.lower())
    for table, group in schema_info.groupby("table_name")
}

schema_lines = ["DATABASE: " + os.getenv("DB_NAME", "clarify_sql")]

for table_name in schema_info["table_name"].unique():
    schema_lines.append(f"\nTABLE: {table_name}")
    columns = schema_info[schema_info["table_name"] == table_name]

    for _, column in columns.iterrows():
        schema_lines.append(
            f"- {column['column_name']} "
            f"({column['data_type']}, nullable={column['is_nullable']})"
        )

    table_keys = primary_keys.loc[
        primary_keys["table_name"] == table_name, "column_name"
    ].tolist()

    if table_keys:
        schema_lines.append(
            "PRIMARY KEY: (" + ", ".join(table_keys) + ")"
        )

schema_lines.append("\nFOREIGN KEY RELATIONSHIPS:")
for _, relationship in foreign_keys.iterrows():
    schema_lines.append(
        f"- {relationship['table_name']}.{relationship['column_name']} "
        f"REFERENCES {relationship['referenced_table']}."
        f"{relationship['referenced_column']}"
    )

schema_lines.extend([
    "\nBUSINESS RULES:",
    "- order_items.price represents product item price.",
    "- order_items.freight_value represents shipping cost.",
    "- There is no separate quantity column in order_items.",
    "- COUNT(*) on order_items counts order-item records, not physical product units.",
    "- customer_unique_id identifies actual customers across multiple customer records.",
    "- product_category_name can be NULL.",
])

schema_context = "\n".join(schema_lines)


def check_database_connection() -> tuple[bool, str]:
    """Verify that PostgreSQL is reachable and the session is read-only."""
    try:
        with reader_engine.connect() as connection:
            current_database = connection.execute(
                text("SELECT current_database()")
            ).scalar_one()
            read_only = connection.execute(
                text("SHOW transaction_read_only")
            ).scalar_one()

        if read_only != "on":
            return False, "Database connection is not read-only."

        return True, f"Connected to {current_database} using a read-only role."
    except Exception as error:
        return False, str(error)
