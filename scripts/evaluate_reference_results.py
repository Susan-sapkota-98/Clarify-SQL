
from __future__ import annotations

import time
from pathlib import Path

import pandas as pd
from pandas.testing import assert_frame_equal
from sqlalchemy import text

from app.agents.clarifysql_agent import ask_clarifysql
from app.database.connection import reader_engine


CASES = [
    {
        "name": "Payment Analysis",
        "question": "Show the total payment value by payment method.",
        "expected_intent": "payment_analysis",
        "reference_sql": """
            SELECT
                p.payment_type,
                COUNT(*) AS payment_records,
                SUM(p.payment_value) AS total_payment_value
            FROM payments AS p
            GROUP BY p.payment_type
            ORDER BY total_payment_value DESC
        """,
    },
    {
        "name": "Repeat Customers",
        "question": "Which customers placed multiple orders?",
        "expected_intent": "repeat_customers",
        "reference_sql": """
            SELECT
                c.customer_unique_id,
                COUNT(DISTINCT o.order_id) AS total_orders
            FROM customers AS c
            JOIN orders AS o
                ON c.customer_id = o.customer_id
            GROUP BY c.customer_unique_id
            HAVING COUNT(DISTINCT o.order_id) > 1
            ORDER BY total_orders DESC
        """,
    },
    {
        "name": "Delivery Performance",
        "question": "Which customer states have the longest average delivery times?",
        "expected_intent": "delivery_performance",
        "reference_sql": """
            WITH delivery_records AS (
                SELECT
                    c.customer_state,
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
            SELECT
                customer_state,
                ROUND(AVG(delivery_days)::numeric, 2)
                    AS avg_delivery_days,
                COUNT(DISTINCT order_id) AS delivered_orders
            FROM delivery_records
            GROUP BY customer_state
            ORDER BY AVG(delivery_days) DESC
            LIMIT 10
        """,
    },
    {
        "name": "Monthly Sales - Delivered",
        "question": (
            "Show me monthly sales. User clarification: all available months. "
            "User clarification: delivered orders only."
        ),
        "expected_intent": "monthly_sales_analysis",
        "reference_sql": """
            SELECT
                DATE_TRUNC(
                    'month', o.order_purchase_timestamp
                )::date AS purchase_month,
                SUM(oi.price) AS total_sales
            FROM orders AS o
            JOIN order_items AS oi
                ON o.order_id = oi.order_id
            WHERE o.order_status = 'delivered'
              AND o.order_purchase_timestamp IS NOT NULL
            GROUP BY DATE_TRUNC(
                'month', o.order_purchase_timestamp
            )::date
            ORDER BY purchase_month ASC
        """,
    },
    {
        "name": "Category Sales - Delivered",
        "question": "Show category sales for delivered orders only.",
        "expected_intent": "category_sales",
        "reference_sql": """
            SELECT
                pc.product_category_name_english,
                SUM(oi.price) AS total_sales
            FROM order_items AS oi
            JOIN products AS p
                ON oi.product_id = p.product_id
            JOIN product_categories AS pc
                ON p.product_category_name =
                   pc.product_category_name
            JOIN orders AS o
                ON oi.order_id = o.order_id
            WHERE o.order_status = 'delivered'
              AND pc.product_category_name_english IS NOT NULL
            GROUP BY pc.product_category_name_english
            ORDER BY total_sales DESC
            LIMIT 10
        """,
    },
    {
        "name": "Seller Sales - Delivered",
        "question": (
            "Which sellers generated the highest revenue? "
            "User clarification: delivered orders only."
        ),
        "expected_intent": "seller_sales",
        "reference_sql": """
            SELECT
                s.seller_id,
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
        """,
    },
    {
        "name": "Top Products - Order Items",
        "question": (
            "Which are the best products? "
            "User clarification: order items."
        ),
        "expected_intent": "top_products",
        "reference_sql": """
            SELECT
                oi.product_id,
                COUNT(*) AS total_order_items
            FROM order_items AS oi
            GROUP BY oi.product_id
            ORDER BY total_order_items DESC
            LIMIT 10
        """,
    },
    {
        "name": "Top Products - Distinct Orders",
        "question": (
            "Which are the best products? "
            "User clarification: distinct orders."
        ),
        "expected_intent": "top_products",
        "reference_sql": """
            SELECT
                oi.product_id,
                COUNT(DISTINCT oi.order_id) AS total_orders
            FROM order_items AS oi
            GROUP BY oi.product_id
            ORDER BY total_orders DESC
            LIMIT 10
        """,
    },
]


def _normalize_for_comparison(frame: pd.DataFrame) -> pd.DataFrame:
    """Normalize numeric dtypes and sort rows so ordering alone does not fail comparison."""
    normalized = frame.copy()

    for column in normalized.columns:
        original = normalized[column]
        converted = pd.to_numeric(original, errors="coerce")
        if converted.notna().sum() == original.notna().sum():
            normalized[column] = converted.astype("float64")

    if len(normalized.columns) and not normalized.empty:
        normalized = normalized.sort_values(
            by=list(normalized.columns),
            kind="mergesort",
            na_position="last",
        )

    return normalized.reset_index(drop=True)


def _run_reference_query(sql: str) -> pd.DataFrame:
    """Execute fixed reference SQL using the configured read-only connection."""
    with reader_engine.begin() as connection:
        read_only = connection.execute(
            text("SHOW transaction_read_only")
        ).scalar_one()
        if read_only != "on":
            raise RuntimeError("Reference connection is not read-only.")

        connection.execute(text("SET LOCAL statement_timeout = '10s'"))
        return pd.read_sql_query(text(sql), connection)


def _compare_frames(actual: pd.DataFrame, expected: pd.DataFrame) -> tuple[bool, str]:
    if list(actual.columns) != list(expected.columns):
        return False, (
            f"Column mismatch. Actual={list(actual.columns)}; "
            f"reference={list(expected.columns)}"
        )

    actual_normalized = _normalize_for_comparison(actual)
    expected_normalized = _normalize_for_comparison(expected)

    try:
        assert_frame_equal(
            actual_normalized,
            expected_normalized,
            check_dtype=False,
            check_exact=False,
            rtol=1e-6,
            atol=1e-6,
        )
        return True, "Generated results match reference results."
    except AssertionError as error:
        return False, str(error).splitlines()[0]


def main() -> None:
    rows: list[dict] = []

    print("\n========== CLARIFYSQL REFERENCE-RESULT EVALUATION ==========")
    print(f"Reference scenarios: {len(CASES)}")

    for index, case in enumerate(CASES, start=1):
        print(f"\n[{index}/{len(CASES)}] {case['name']}")
        started = time.perf_counter()

        record = {
            "test_name": case["name"],
            "expected_intent": case["expected_intent"],
            "actual_intent": None,
            "backend_status": None,
            "intent_match": False,
            "reference_match": False,
            "actual_rows": 0,
            "reference_rows": 0,
            "repair_attempts": None,
            "latency_seconds": None,
            "details": "",
        }

        try:
            result = ask_clarifysql(case["question"])
            record["backend_status"] = result.get("status")
            record["actual_intent"] = result.get("intent")
            record["repair_attempts"] = result.get("repair_attempts")
            record["intent_match"] = (
                result.get("intent") == case["expected_intent"]
            )

            if result.get("status") != "success":
                record["details"] = result.get(
                    "reason", f"Backend status: {result.get('status')}"
                )
            else:
                actual = result.get("results")
                if not isinstance(actual, pd.DataFrame):
                    raise TypeError("Backend did not return a pandas DataFrame.")

                expected = _run_reference_query(case["reference_sql"])
                record["actual_rows"] = len(actual)
                record["reference_rows"] = len(expected)

                matches, details = _compare_frames(actual, expected)
                record["reference_match"] = matches
                record["details"] = details

        except Exception as error:  # Keep the benchmark running after one failed case.
            record["details"] = f"{type(error).__name__}: {error}"

        record["latency_seconds"] = round(
            time.perf_counter() - started, 2
        )
        rows.append(record)

        print("Backend status:", record["backend_status"])
        print("Intent match:", record["intent_match"])
        print("Reference result match:", record["reference_match"])
        print(
            "Rows (actual/reference):",
            f"{record['actual_rows']}/{record['reference_rows']}"
        )
        print("Repair attempts:", record["repair_attempts"])
        print("Latency:", record["latency_seconds"], "seconds")
        if record["details"] and not record["reference_match"]:
            print("Details:", record["details"])

    report = pd.DataFrame(rows)
    reports_dir = Path("reports")
    reports_dir.mkdir(parents=True, exist_ok=True)
    output_path = reports_dir / "reference_result_evaluation.csv"
    report.to_csv(output_path, index=False)

    total = len(report)
    intent_accuracy = (
        100.0 * report["intent_match"].mean() if total else 0.0
    )
    reference_match_rate = (
        100.0 * report["reference_match"].mean() if total else 0.0
    )
    successful_backend = int((report["backend_status"] == "success").sum())
    repair_attempts = pd.to_numeric(
        report["repair_attempts"], errors="coerce"
    )
    repaired_cases = int((repair_attempts.fillna(0) > 0).sum())
    average_latency = (
        report["latency_seconds"].mean() if total else 0.0
    )

    print("\n========== REFERENCE EVALUATION SUMMARY ==========")
    print("Scenarios:", total)
    print("Successful backend executions:", successful_backend)
    print(f"Intent accuracy: {intent_accuracy:.2f}%")
    print(f"Reference result match rate: {reference_match_rate:.2f}%")
    print(f"Cases requiring repair: {repaired_cases}/{total}")
    print(f"Average latency: {average_latency:.2f} seconds")
    print("Report saved to:", output_path)


if __name__ == "__main__":
    main()
