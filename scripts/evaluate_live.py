
import time
from pathlib import Path

import pandas as pd

from app.agents.clarifysql_agent import ask_clarifysql


# Real LLM + PostgreSQL evaluation cases
TEST_CASES = [
    {
        "name": "Order Status",
        "intent": "order_status_counts",
        "question": "Show me the number of orders for each order status."
    },
    {
        "name": "Payment Analysis",
        "intent": "payment_analysis",
        "question": "Show the total payment value by payment method."
    },
    {
        "name": "Repeat Customers",
        "intent": "repeat_customers",
        "question": "Which customers placed multiple orders?"
    },
    {
        "name": "Category Review",
        "intent": "category_review_analysis",
        "question": (
            "Which product categories have "
            "the highest average review scores?"
        )
    },
    {
        "name": "Delivery Performance",
        "intent": "delivery_performance",
        "question": (
            "Which customer states have the "
            "longest average delivery times?"
        )
    },
    {
        "name": "Monthly Orders",
        "intent": "monthly_order_analysis",
        "question": (
            "Show me monthly orders. "
            "User clarification: all available months."
        )
    },
    {
        "name": "Monthly Sales",
        "intent": "monthly_sales_analysis",
        "question": (
            "Show me monthly sales. "
            "User clarification: all available months. "
            "User clarification: delivered orders only."
        )
    },
    {
        "name": "Customer Geography",
        "intent": "customer_geography",
        "question": "Show unique customers by state."
    },
    {
        "name": "Seller Sales",
        "intent": "seller_sales",
        "question": (
            "Which sellers generated the highest revenue? "
            "User clarification: delivered orders only."
        )
    },
    {
        "name": "Category Sales",
        "intent": "category_sales",
        "question": (
            "Show category sales for delivered orders only."
        )
    },
    {
        "name": "Top Products - Order Items",
        "intent": "top_products",
        "question": (
            "Which are the best products? "
            "User clarification: order items."
        )
    },
    {
        "name": "Top Products - Distinct Orders",
        "intent": "top_products",
        "question": (
            "Which are the best products? "
            "User clarification: distinct orders."
        )
    }
]


def run_evaluation():

    evaluation_results = []

    print("\n========== CLARIFYSQL LIVE EVALUATION ==========\n")

    for index, case in enumerate(TEST_CASES, start=1):

        print(f"\nTest {index}/{len(TEST_CASES)}: {case['name']}")

        start_time = time.perf_counter()

        try:
            result = ask_clarifysql(case["question"])

            elapsed = time.perf_counter() - start_time

            actual_intent = result.get("intent")
            status = result.get("status")

            results = result.get("results")

            row_count = (
                len(results)
                if isinstance(results, pd.DataFrame)
                else 0
            )

            intent_match = actual_intent == case["intent"]

            execution_success = (
                status == "success"
                and intent_match
                and row_count > 0
            )

            repair_attempts = result.get("repair_attempts")

            error = (
                ""
                if execution_success
                else result.get("reason", "Intent or execution failed")
            )

        except Exception as exc:

            elapsed = time.perf_counter() - start_time

            actual_intent = None
            status = "exception"
            row_count = 0
            intent_match = False
            execution_success = False
            repair_attempts = None
            error = str(exc)

        evaluation_results.append({
            "test_name": case["name"],
            "expected_intent": case["intent"],
            "actual_intent": actual_intent,
            "status": status,
            "intent_match": intent_match,
            "execution_success": execution_success,
            "result_rows": row_count,
            "repair_attempts": repair_attempts,
            "latency_seconds": round(elapsed, 2),
            "error": error
        })

        print("Status:", status)
        print("Intent:", actual_intent)
        print("Rows:", row_count)
        print("Repair attempts:", repair_attempts)
        print("Latency:", round(elapsed, 2), "seconds")

    # Save evaluation results
    df = pd.DataFrame(evaluation_results)

    reports_dir = Path("reports")
    reports_dir.mkdir(exist_ok=True)

    output_file = reports_dir / "live_integration_results.csv"

    df.to_csv(output_file, index=False)

    # Calculate evaluation metrics
    total = len(df)
    successful = int(df["execution_success"].sum())

    success_rate = (
        successful / total * 100
        if total else 0
    )

    intent_accuracy = (
        df["intent_match"].mean() * 100
        if total else 0
    )

    repair_rate = (
        df["repair_attempts"].fillna(0).gt(0).mean() * 100
        if total else 0
    )

    average_latency = (
        df["latency_seconds"].mean()
        if total else 0
    )

    print("\n========== EVALUATION SUMMARY ==========")

    print("Total test cases:", total)
    print("Successful executions:", successful)
    print("Failed executions:", total - successful)

    print(f"Execution success rate: {success_rate:.2f}%")
    print(f"Intent accuracy: {intent_accuracy:.2f}%")
    print(f"Repair rate: {repair_rate:.2f}%")
    print(f"Average latency: {average_latency:.2f} seconds")

    print("\nDetailed results:")
    print(df.to_string(index=False))

    print("\nResults saved to:", output_file)


if __name__ == "__main__":
    run_evaluation()
