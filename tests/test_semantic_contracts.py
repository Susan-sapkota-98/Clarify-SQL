
import pytest

from app.agents.clarifysql_agent import (
    validate_sql_structure,
    validate_by_intent,
    validate_product_query,
    validate_requested_filters,
    validate_joins_ast,
    validate_order_status_ranking,
)


# SQL examples based on successfully executed project queries.
CASES = [

    {
        "name": "Order Status",
        "intent": "order_status_counts",
        "metric": None,
        "question": "Show orders by status.",
        "sql": """
        SELECT o.order_status,
               COUNT(DISTINCT o.order_id) AS total_orders
        FROM orders AS o
        GROUP BY o.order_status
        ORDER BY total_orders DESC
        """
    },

    {
        "name": "Payment Analysis",
        "intent": "payment_analysis",
        "metric": None,
        "question": "Show payment value by method.",
        "sql": """
        SELECT p.payment_type,
               COUNT(*) AS payment_records,
               SUM(p.payment_value) AS total_payment_value
        FROM payments AS p
        GROUP BY p.payment_type
        ORDER BY total_payment_value DESC
        """
    },

    {
        "name": "Repeat Customers",
        "intent": "repeat_customers",
        "metric": None,
        "question": "Find customers with multiple orders.",
        "sql": """
        SELECT c.customer_unique_id,
               COUNT(DISTINCT o.order_id) AS total_orders
        FROM customers AS c
        JOIN orders AS o
            ON c.customer_id = o.customer_id
        GROUP BY c.customer_unique_id
        HAVING COUNT(DISTINCT o.order_id) > 1
        ORDER BY total_orders DESC
        """
    },

    {
        "name": "Category Review",
        "intent": "category_review_analysis",
        "metric": None,
        "question": "Show average review scores by category.",
        "sql": """
        WITH review_category AS (
            SELECT DISTINCT
                r.review_id,
                r.order_id,
                p.product_category_name,
                r.review_score
            FROM reviews AS r
            JOIN order_items AS oi
                ON r.order_id = oi.order_id
            JOIN products AS p
                ON oi.product_id = p.product_id
            WHERE r.review_score IS NOT NULL
              AND p.product_category_name IS NOT NULL
        )
        SELECT pc.product_category_name,
               ROUND(AVG(rc.review_score)::numeric, 2)
                   AS avg_review_score,
               COUNT(*) AS review_count
        FROM product_categories AS pc
        JOIN review_category AS rc
            ON pc.product_category_name =
               rc.product_category_name
        GROUP BY pc.product_category_name
        ORDER BY avg_review_score DESC
        LIMIT 10
        """
    },

    {
        "name": "Delivery Performance",
        "intent": "delivery_performance",
        "metric": None,
        "question": "Show average delivery times by state.",
        "sql": """
        WITH delivery_records AS (
            SELECT c.customer_state,
                   o.order_id,
                   EXTRACT(
                       EPOCH FROM (
                           o.order_delivered_customer_date
                           - o.order_purchase_timestamp
                       )
                   ) / 86400.0 AS delivery_days
            FROM orders AS o
            JOIN customers AS c
                ON o.customer_id = c.customer_id
            WHERE o.order_status = 'delivered'
              AND o.order_purchase_timestamp IS NOT NULL
              AND o.order_delivered_customer_date IS NOT NULL
        )
        SELECT customer_state,
               ROUND(AVG(delivery_days)::numeric, 2)
                   AS avg_delivery_days,
               COUNT(DISTINCT order_id) AS delivered_orders
        FROM delivery_records
        GROUP BY customer_state
        ORDER BY AVG(delivery_days) DESC
        LIMIT 10
        """
    },

    {
        "name": "Monthly Orders",
        "intent": "monthly_order_analysis",
        "metric": None,
        "question": "Show all available months of orders.",
        "sql": """
        SELECT
            DATE_TRUNC(
                'month',
                o.order_purchase_timestamp
            )::date AS purchase_month,
            COUNT(*)::int AS total_orders
        FROM orders AS o
        WHERE o.order_purchase_timestamp IS NOT NULL
        GROUP BY DATE_TRUNC(
            'month',
            o.order_purchase_timestamp
        )
        ORDER BY total_orders DESC
        """
    },

    {
        "name": "Monthly Sales",
        "intent": "monthly_sales_analysis",
        "metric": None,
        "question": "Show monthly sales for delivered orders only.",
        "sql": """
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
          AND o.order_purchase_timestamp IS NOT NULL
        GROUP BY DATE_TRUNC(
            'month',
            o.order_purchase_timestamp
        )::date
        ORDER BY purchase_month ASC
        """
    },

    {
        "name": "Customer Geography",
        "intent": "customer_geography",
        "metric": None,
        "question": "Show unique customers by state.",
        "sql": """
        SELECT c.customer_state,
               COUNT(DISTINCT c.customer_unique_id)
                   AS unique_customers
        FROM customers AS c
        GROUP BY c.customer_state
        ORDER BY unique_customers DESC
        LIMIT 10
        """
    },

    {
        "name": "Seller Sales",
        "intent": "seller_sales",
        "metric": None,
        "question": "Show seller sales for delivered orders only.",
        "sql": """
        SELECT s.seller_id,
               SUM(oi.price) AS total_sales
        FROM order_items AS oi
        JOIN sellers AS s
            ON oi.seller_id = s.seller_id
        JOIN orders AS o
            ON oi.order_id = o.order_id
        WHERE o.order_status = 'delivered'
        GROUP BY s.seller_id
        ORDER BY total_sales DESC
        LIMIT 10
        """
    },

    {
        "name": "Category Sales",
        "intent": "category_sales",
        "metric": None,
        "question": "Show category sales for delivered orders only.",
        "sql": """
        SELECT pc.product_category_name_english,
               SUM(oi.price) AS total_sales
        FROM order_items AS oi
        JOIN products AS p
            ON oi.product_id = p.product_id
        JOIN product_categories AS pc
            ON p.product_category_name = pc.product_category_name
        JOIN orders AS o
            ON oi.order_id = o.order_id
        WHERE o.order_status = 'delivered'
          AND pc.product_category_name_english IS NOT NULL
        GROUP BY pc.product_category_name_english
        ORDER BY total_sales DESC
        LIMIT 10
        """
    },

    {
        "name": "Top Products - Order Items",
        "intent": "top_products",
        "metric": "order_items",
        "question": "Rank products by order-item frequency.",
        "sql": """
        SELECT oi.product_id,
               COUNT(*) AS total_order_items
        FROM order_items AS oi
        GROUP BY oi.product_id
        ORDER BY total_order_items DESC
        LIMIT 10
        """
    },

    {
        "name": "Top Products - Distinct Orders",
        "intent": "top_products",
        "metric": "distinct_orders",
        "question": "Rank products by distinct orders.",
        "sql": """
        SELECT oi.product_id,
               COUNT(DISTINCT oi.order_id) AS total_orders
        FROM order_items AS oi
        GROUP BY oi.product_id
        ORDER BY total_orders DESC
        LIMIT 10
        """
    },

    {
        "name": "Top Products - Average Price",
        "intent": "top_products",
        "metric": "order_items",
        "question": "Show the best products by order-item frequency with average prices.",
        "sql": """
        SELECT oi.product_id,
               COUNT(*) AS total_order_items,
               AVG(oi.price) AS average_price
        FROM order_items AS oi
        GROUP BY oi.product_id
        ORDER BY total_order_items DESC
        LIMIT 10
        """
    },

    {
        "name": "Top Products - Categories",
        "intent": "top_products",
        "metric": "order_items",
        "question": "Show the best products by order-item frequency with categories.",
        "sql": """
        SELECT oi.product_id,
               COUNT(*) AS total_order_items,
               pc.product_category_name_english
        FROM order_items AS oi
        JOIN products AS p
            ON oi.product_id = p.product_id
        JOIN product_categories AS pc
            ON p.product_category_name = pc.product_category_name
        WHERE pc.product_category_name_english IS NOT NULL
        GROUP BY oi.product_id, pc.product_category_name_english
        ORDER BY total_order_items DESC
        LIMIT 10
        """
    },

    {
        "name": "Top Products - Sales",
        "intent": "top_products",
        "metric": "order_items",
        "question": "Show the best products by order-item frequency with sales information.",
        "sql": """
        SELECT oi.product_id,
               COUNT(*) AS total_order_items,
               SUM(oi.price) AS total_sales
        FROM order_items AS oi
        GROUP BY oi.product_id
        ORDER BY total_order_items DESC
        LIMIT 10
        """
    },

]


@pytest.mark.parametrize(
    "case",
    CASES,
    ids=[case["name"] for case in CASES]
)
def test_semantic_sql_contract(case):

    query = case["sql"]
    intent = case["intent"]

    # 1. PostgreSQL SQL structure
    syntax_valid, syntax_message = validate_sql_structure(query)

    assert syntax_valid, syntax_message

    # 2. Intent-specific business rules
    if intent == "top_products":
        business_valid, checks = validate_product_query(
            query,
            case["metric"],
            case["question"]
        )
    else:
        business_valid, checks = validate_by_intent(
            query,
            intent
        )

    assert business_valid, checks

    # 3. JOIN relationship validation
    joins_valid, join_message = validate_joins_ast(query)

    assert joins_valid, join_message

    # 4. User-requested filter validation
    filters_valid, filter_checks = validate_requested_filters(
        query,
        case["question"]
    )

    assert filters_valid, filter_checks

    # 5. Special order-status sorting validation
    if intent == "order_status_counts":

        ranking_valid, ranking_message = (
            validate_order_status_ranking(query)
        )

        assert ranking_valid, ranking_message
