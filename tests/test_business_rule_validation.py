
import pytest

from app.agents.clarifysql_agent import validate_by_intent


# Valid SQL queries for supported business intents
VALID_CASES = [

    (
        "payment_analysis",
        """
        SELECT
            p.payment_type,
            COUNT(*) AS payment_records,
            SUM(p.payment_value) AS total_payment_value
        FROM payments AS p
        GROUP BY p.payment_type
        ORDER BY total_payment_value DESC
        """
    ),

    (
        "monthly_sales_analysis",
        """
        SELECT
            DATE_TRUNC(
                'month',
                o.order_purchase_timestamp
            )::date AS purchase_month,
            SUM(oi.price) AS total_sales
        FROM orders AS o
        JOIN order_items AS oi
            ON o.order_id = oi.order_id
        WHERE o.order_status = 'delivered'
        GROUP BY DATE_TRUNC(
            'month',
            o.order_purchase_timestamp
        )
        ORDER BY purchase_month ASC
        """
    ),

    (
        "customer_geography",
        """
        SELECT
            c.customer_state,
            COUNT(DISTINCT c.customer_unique_id)
                AS unique_customers
        FROM customers AS c
        GROUP BY c.customer_state
        ORDER BY unique_customers DESC
        """
    ),
]


@pytest.mark.parametrize(
    "intent, query",
    VALID_CASES
)
def test_valid_business_queries(intent, query):

    passed, checks = validate_by_intent(query, intent)

    assert passed is True, checks


# Incorrect business calculations must be rejected
INVALID_CASES = [

    (
        "payment_analysis",
        """
        SELECT
            p.payment_type,
            COUNT(*) AS payment_records,
            COUNT(p.payment_value) AS total_payment_value
        FROM payments AS p
        GROUP BY p.payment_type
        ORDER BY total_payment_value DESC
        """
    ),

    (
        "monthly_sales_analysis",
        """
        SELECT
            DATE_TRUNC(
                'month',
                o.order_purchase_timestamp
            )::date AS purchase_month,
            COUNT(*) AS total_sales
        FROM orders AS o
        JOIN order_items AS oi
            ON o.order_id = oi.order_id
        GROUP BY DATE_TRUNC(
            'month',
            o.order_purchase_timestamp
        )
        ORDER BY purchase_month ASC
        """
    ),

    (
        "customer_geography",
        """
        SELECT
            c.customer_state,
            COUNT(c.customer_id) AS unique_customers
        FROM customers AS c
        GROUP BY c.customer_state
        ORDER BY unique_customers DESC
        """
    ),
]


@pytest.mark.parametrize(
    "intent, query",
    INVALID_CASES
)
def test_invalid_business_queries(intent, query):

    passed, checks = validate_by_intent(query, intent)

    assert passed is False
