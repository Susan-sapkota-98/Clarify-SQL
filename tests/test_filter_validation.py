
import pytest

from app.agents.clarifysql_agent import validate_requested_filters


def test_delivered_filter_is_accepted():

    query = """
    SELECT o.order_id
    FROM orders AS o
    WHERE o.order_status = 'delivered'
    """

    passed, checks = validate_requested_filters(
        query,
        "Show delivered orders only."
    )

    assert passed is True
    assert checks["Delivered status filter"] is True
    assert checks["No OR condition"] is True


def test_missing_delivered_filter_is_rejected():

    query = """
    SELECT o.order_id
    FROM orders AS o
    """

    passed, checks = validate_requested_filters(
        query,
        "Show delivered orders only."
    )

    assert passed is False
    assert checks["Delivered status filter"] is False


def test_other_status_with_delivered_is_rejected():

    query = """
    SELECT o.order_id
    FROM orders AS o
    WHERE o.order_status = 'delivered'
       OR o.order_status = 'shipped'
    """

    passed, checks = validate_requested_filters(
        query,
        "Show delivered orders only."
    )

    assert passed is False
    assert checks["No OR condition"] is False


def test_all_orders_does_not_require_status_filter():

    query = """
    SELECT o.order_id
    FROM orders AS o
    """

    passed, checks = validate_requested_filters(
        query,
        "Show all orders."
    )

    assert passed is True
    assert checks == {}


def test_delivered_filter_with_date_condition():

    query = """
    SELECT o.order_id
    FROM orders AS o
    WHERE o.order_status = 'delivered'
      AND o.order_purchase_timestamp IS NOT NULL
    """

    passed, checks = validate_requested_filters(
        query,
        "Show delivered orders only."
    )

    assert passed is True
