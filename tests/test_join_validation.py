
import pytest

from app.agents.clarifysql_agent import validate_joins_ast


# Valid foreign-key relationships
@pytest.mark.parametrize(
    "query",
    [
        """
        SELECT oi.product_id
        FROM order_items AS oi
        JOIN products AS p
            ON oi.product_id = p.product_id
        """,

        """
        SELECT oi.order_id
        FROM order_items AS oi
        JOIN orders AS o
            ON oi.order_id = o.order_id
        """,

        """
        SELECT oi.seller_id
        FROM order_items AS oi
        JOIN sellers AS s
            ON oi.seller_id = s.seller_id
        """,

        """
        SELECT o.customer_id
        FROM orders AS o
        JOIN customers AS c
            ON o.customer_id = c.customer_id
        """
    ]
)
def test_valid_join_relationships(query):

    is_valid, message = validate_joins_ast(query)

    assert is_valid is True, message


# Invalid foreign-key relationships
@pytest.mark.parametrize(
    "query",
    [
        """
        SELECT *
        FROM order_items AS oi
        JOIN orders AS o
            ON oi.product_id = o.order_id
        """,

        """
        SELECT *
        FROM order_items AS oi
        JOIN sellers AS s
            ON oi.order_id = s.seller_id
        """,

        """
        SELECT *
        FROM orders AS o
        JOIN products AS p
            ON o.customer_id = p.product_id
        """
    ]
)
def test_invalid_join_relationships(query):

    is_valid, message = validate_joins_ast(query)

    assert is_valid is False
