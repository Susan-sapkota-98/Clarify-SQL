
import pytest

from app.agents.clarifysql_agent import (
    detect_query_intent,
    detect_product_metric,
    detect_ambiguity,
    validate_clarification,
)


# Test all supported query intents
@pytest.mark.parametrize(
    "question, expected_intent",
    [
        (
            "Which customers placed multiple orders?",
            "repeat_customers"
        ),
        (
            "Show the total payment value by payment method.",
            "payment_analysis"
        ),
        (
            "Which product categories have the highest average review scores?",
            "category_review_analysis"
        ),
        (
            "Which customer states have the longest average delivery times?",
            "delivery_performance"
        ),
        (
            "Show me monthly orders.",
            "monthly_order_analysis"
        ),
        (
            "Show me monthly sales.",
            "monthly_sales_analysis"
        ),
        (
            "Show unique customers by state.",
            "customer_geography"
        ),
        (
            "Show me the number of orders for each order status.",
            "order_status_counts"
        ),
        (
            "Which sellers generated the highest revenue?",
            "seller_sales"
        ),
        (
            "Show me category sales.",
            "category_sales"
        ),
        (
            "Which are the best products? User clarification: order items",
            "top_products"
        ),
    ],
)
def test_intent_detection(question, expected_intent):
    assert detect_query_intent(question) == expected_intent


# Test product ranking metrics
@pytest.mark.parametrize(
    "answer, expected_metric",
    [
        ("orders items", "order_items"),
        ("order item", "order_items"),
        ("order items", "order_items"),
        ("order-item frequency", "order_items"),
        ("distinct orders", "distinct_orders"),
    ],
)
def test_product_metric_detection(answer, expected_metric):

    question = (
        "Which are the best products? "
        f"User clarification: {answer}"
    )

    assert detect_product_metric(question) == expected_metric


# Test clarification answers
@pytest.mark.parametrize(
    "answer",
    [
        "orders items",
        "order item",
        "order items",
        "order-item frequency",
        "distinct orders",
    ],
)
def test_metric_clarification_validation(answer):
    assert validate_clarification("metric", answer) is True


# Review score questions should not trigger ranking clarification
def test_review_question_does_not_need_metric_clarification():

    question = (
        "Which product categories have the highest "
        "average review scores?"
    )

    result = detect_ambiguity(question)

    assert result["is_ambiguous"] is False
