
import pytest

from app.agents.clarifysql_agent import validate_sql_structure


# Safe SELECT queries should be accepted
@pytest.mark.parametrize(
    "query",
    [
        "SELECT * FROM customers",
        "SELECT COUNT(*) FROM orders",
        """
        SELECT customer_state, COUNT(DISTINCT customer_unique_id)
        FROM customers
        GROUP BY customer_state
        """,
        """
        SELECT payment_type, SUM(payment_value)
        FROM payments
        GROUP BY payment_type
        """
    ]
)
def test_safe_select_queries_are_accepted(query):

    is_valid, message = validate_sql_structure(query)

    assert is_valid is True, message


# Dangerous SQL statements must be rejected
@pytest.mark.parametrize(
    "query",
    [
        "DELETE FROM products",
        "UPDATE products SET product_category_name = 'test'",
        "DROP TABLE customers",
        "TRUNCATE TABLE orders",
        "ALTER TABLE customers ADD COLUMN test TEXT",
        "INSERT INTO customers(customer_id) VALUES ('test')",
        "SELECT * FROM customers; DELETE FROM customers"
    ]
)
def test_dangerous_queries_are_rejected(query):

    is_valid, message = validate_sql_structure(query)

    assert is_valid is False
