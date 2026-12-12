"""ClarifySQL backend: intent detection, clarification, SQL generation,
validation, repair and read-only execution.

This module is based on the working functions from notebooks/03_clarification_design.ipynb.
"""

from __future__ import annotations

import json
import os
import re

import ollama
from groq import Groq
import pandas as pd
import sqlglot
from sqlglot import exp
from sqlalchemy import text

from app.database.connection import (
    ALLOWED_COLUMNS,
    ALLOWED_TABLES,
    foreign_keys,
    reader_engine,
    schema_context,
)

LLM_PROVIDER = os.getenv("LLM_PROVIDER", "ollama").lower()
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")

def chat_with_llm(prompt, stage):
    if LLM_PROVIDER == "groq":
        client = Groq()
        response = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
            temperature=0,
            max_completion_tokens=4096,
        )
        content = response.choices[0].message.content

    elif LLM_PROVIDER == "ollama":
        response = ollama.chat(
            model=OLLAMA_MODEL,
            messages=[{"role": "user", "content": prompt}],
            format="json",
            options={"temperature": 0},
        )
        content = response.message.content

    else:
        raise ValueError(
            f"Unsupported LLM_PROVIDER: {LLM_PROVIDER}"
        )

    print(f"\n========== {stage} COMPLETE ==========")
    print(f"Provider: {LLM_PROVIDER}")
    print("======================================")

    return content



def normalize_question(question):

    question = question.lower().strip()

    question = re.sub(
        r"[^a-z0-9]+",
        " ",
        question
    )

    return " ".join(question.split())


def contains_phrase(question, phrases):

    padded_question = " " + question + " "

    return any(
        " " + normalize_question(phrase) + " "
        in padded_question
        for phrase in phrases
    )


def detect_ambiguity(question):

    question = question.lower().strip()

    # 1. Check ranking metric ambiguity
    ranking_words = [
        "best", "top", "most", "highest", "popular"
    ]

    metric_words = [
        "sales", "revenue", "orders",
        "order item", "order items",
        "orders item", "orders items",
        "order-item frequency", "order item frequency",
        "distinct order", "distinct orders",
        "number of distinct orders",
        "quantity",
        "review", "reviews",
        "review score", "review scores",
        "rating", "ratings",
        "average review score", "average rating"
    ]

    if (
        any(word in question for word in ranking_words)
        and not any(word in question for word in metric_words)
    ):
        return {
            "is_ambiguous": True,
            "type": "metric",
            "reason": "Ranking metric is not specified.",
            "clarification": (
                "Should I rank by order-item frequency or "
                "number of distinct orders?"
            )
        }

    # 2. Check product scope ambiguity
    product_details = [
        "category", "categories", "price",
        "prices", "sales", "revenue",
        "rating", "reviews", "seller",
        "product id", "product ids"
    ]

    product_actions = ["show", "list", "display"]

    if (
        "product" in question
        and any(word in question for word in product_actions)
        and not any(word in question for word in product_details)
    ):
        return {
            "is_ambiguous": True,
            "type": "scope",
            "reason": "Product information is not specified.",
            "clarification": (
                "Would you like product IDs, categories, "
                "prices, or sales information?"
            )
        }

    # 3. Check missing time period
    time_words = [
        "trend", "trends", "monthly",
        "weekly", "daily", "growth"
    ]

    time_periods = [
    "today", "yesterday", "this month",
    "last month", "this year", "last year",
    "2016", "2017", "2018", "between", "since",
    "all available months",
    "all available dates",
    "all available data",
    "last 3 months",
    "last 6 months",
    "last 12 months"
    ]

    if (
        any(word in question for word in time_words)
        and not any(word in question for word in time_periods)
    ):
        return {
            "is_ambiguous": True,
            "type": "time_period",
            "reason": "Time period is not specified.",
            "clarification": (
                "Which time period would you like to analyze?"
            )
        }

    # 4. Check missing order status
    sales_words = ["sales", "revenue"]

    order_status_words = [
        "delivered", "shipped",
        "canceled", "cancelled",
        "unavailable", "invoiced",
        "processing", "created",
        "approved", "all orders",
        "all order statuses"
    ]

    has_sales_metric = any(
        word in question for word in sales_words
    )

    has_order_status = any(
        word in question for word in order_status_words
    )

    if has_sales_metric and not has_order_status:
        return {
            "is_ambiguous": True,
            "type": "order_status",
            "reason": "Order status is not specified.",
            "clarification": (
                "Should I calculate sales from all orders "
                "or delivered orders only?"
            )
        }

    # No supported ambiguity detected
    return {
        "is_ambiguous": False,
        "type": None,
        "reason": "No supported ambiguity rule matched.",
        "clarification": None
    }


def validate_clarification(ambiguity_type, answer):

    if not isinstance(answer, str):
        return False

    answer = answer.lower().strip()
    answer = " ".join(answer.replace("-", " ").split())

    if not answer:
        return False

    # 1. Product scope clarification
    if ambiguity_type == "scope":

        valid_words = [
            "category", "categories",
            "price", "prices",
            "sales", "revenue",
            "rating", "ratings",
            "review", "reviews",
            "product id", "product ids"
        ]

        return any(word in answer for word in valid_words)

# 2. Ranking metric clarification
    elif ambiguity_type == "metric":

        valid_words = [
            "sales", "revenue",
            "total sales value",

            "order item",
            "order items",
            "orders item",
            "orders items",

            "order item frequency",
            "order items frequency",
            "frequency of order items",
            "order item records",
            "number of order items",
            "count order items",
            "count of order items",

            "distinct order",
            "distinct orders",
            "number of distinct order",
            "unique order",
            "unique orders",
            "number of unique orders",
            "different order",
            "different orders"
        ]

        return any(word in answer for word in valid_words)

    # 3. Time period clarification
    elif ambiguity_type == "time_period":

        valid_periods = [
            "2016", "2017", "2018",
            "all available dates",
            "all available months",
            "all available data",
            "all time",
            "monthly", "weekly", "yearly",
            "last 3 months", "last 6 months",
            "last 12 months",
            "this month", "last month",
            "this year", "last year",
            "january", "february", "march",
            "april", "may", "june", "july",
            "august", "september", "october",
            "november", "december"
        ]

        return (
            any(period in answer for period in valid_periods)
            or bool(re.search(r"\d{4}-\d{2}-\d{2}", answer))
        )

    # 4. Order status clarification
    elif ambiguity_type == "order_status":

        valid_answers = [
            "all orders",
            "all order statuses",
            "all statuses",
            "all",
            "delivered orders",
            "delivered orders only",
            "delivered only",
            "only delivered orders",
            "only delivered",
            "delivered"
        ]

        return answer in valid_answers

    else:
        return False


def detect_query_intent(question):

    question = normalize_question(question)

    # 1. Repeat customer analysis
    customer_words = [
        "customer", "customers",
        "buyer", "buyers",
        "shopper", "shoppers"
    ]

    repeat_words = [
        "repeat",
        "multiple orders",
        "more than one order",
        "at least two orders",
        "two or more orders",
        "multiple purchases",
        "multiple occasions",
        "several occasions",
        "another purchase",
        "returned",
        "purchased more than once",
        "second purchase",
        "twice",
        "repeat purchases",
        "several separate orders",
        "multiple separate transactions",
        "separate transactions",
        "multiple transactions",
        "at least two distinct purchases",
        "distinct purchases"
    ]

    if (
        contains_phrase(question, customer_words)
        and contains_phrase(question, repeat_words)
    ):
        return "repeat_customers"


    # 2. Payment analysis
    payment_words = [
        "payment", "payments",
        "payment method", "payment methods",
        "payment type", "payment types",
        "installment", "installments"
    ]

    payment_metrics = [
        "value", "amount", "total",
        "total value", "payment value",
        "highest", "revenue",
        "count", "generated",
        "distribution"
    ]

    if (
        contains_phrase(question, payment_words)
        and contains_phrase(question, payment_metrics)
    ):
        return "payment_analysis"


    # 3. Product category review analysis
    review_words = [
        "review", "reviews",
        "review score", "review scores",
        "rating", "ratings"
    ]

    review_category_words = [
        "category", "categories",
        "product category", "product categories",
        "product group", "product groups",
        "merchandise category", "merchandise categories"
    ]

    if (
        contains_phrase(question, review_words)
        and contains_phrase(question, review_category_words)
    ):
        return "category_review_analysis"


    # 4. Delivery performance analysis
    delivery_words = [
        "delivery time",
        "delivery duration",
        "delivery days",
        "average delivery",
        "shipping time",
        "delivered in"
    ]

    delivery_geography_words = [
        "state", "states",
        "customer state", "customer states",
        "region", "regions",
        "city", "cities"
    ]

    if (
        contains_phrase(question, delivery_words)
        and contains_phrase(question, delivery_geography_words)
    ):
        return "delivery_performance"


    # 5. Monthly order analysis
    month_words = [
        "month", "months",
        "monthly",
        "each month",
        "per month",
        "month by month"
    ]
        # Monthly sales analysis
    monthly_sales_words = [
        "sales", "revenue"
    ]

    if (
        contains_phrase(question, month_words)
        and contains_phrase(question, monthly_sales_words)
    ):
        return "monthly_sales_analysis"

    monthly_order_words = [
        "order", "orders",
        "order count",
        "number of orders",
        "total orders"
    ]

    if (
        contains_phrase(question, month_words)
        and contains_phrase(question, monthly_order_words)
    ):
        return "monthly_order_analysis"


    # 6. Customer geography analysis
    geographic_words = [
        "state", "states",
        "city", "cities",
        "region", "regions"
    ]

    customer_geography_words = [
        "customer", "customers",
        "buyer", "buyers",
        "distinct customers",
        "unique customers"
    ]

    if (
        contains_phrase(question, geographic_words)
        and contains_phrase(question, customer_geography_words)
    ):
        return "customer_geography"


    # 7. Order status analysis
    status_words = [
        "order status",
        "order statuses",
        "order state",
        "order states",
        "status distribution",
        "distribution of order status",
        "grouped by status",
        "orders grouped by status",
        "order counts by status",
        "counts by status",
        "break down order counts by status",
        "each status",
        "orders in each status",
        "count of orders for every status",
        "orders for every status",
        "count orders for every status",
        "order count for each status",
        "count orders by status",
        "every order status"
    ]

    if contains_phrase(question, status_words):
        return "order_status_counts"


    # 8. Seller sales analysis
    seller_words = [
        "seller", "sellers",
        "merchant", "merchants",
        "vendor", "vendors"
    ]

    seller_metrics = [
        "sales", "revenue",
        "generated", "highest",
        "largest", "rank",
        "top", "earned", "money",
        "biggest", "earning",
        "income", "earnings"
    ]

    if (
        contains_phrase(question, seller_words)
        and contains_phrase(question, seller_metrics)
    ):
        return "seller_sales"






    # 10. Top product frequency analysis
    product_words = [
        "product", "products",
        "product id", "product ids",
        "item", "items"
    ]

    frequency_words = [
        "order item", "order items",
        "orders item", "orders items",
        "order-item frequency",
        "frequently ordered",
        "most ordered",
        "popular products",
        "purchase frequency",
        "number of order items",
        "largest number of order items",
        "order item frequency",
        "order item records",
        "order item count",
        "order item counts",
        "ordered most",
        "greatest number of orders",
        "most orders",
        "number of orders",
        "most frequently purchased",
        "frequently purchased",
        "most frequently ordered",
        "greatest number of unique orders",
        "number of unique orders",
        "unique orders",
        "distinct orders",
        "how often",
        "appears as an order item",
        "as an order item",
        "different orders",
        "orders that contain it",
        "orders containing each product",
        "count the different orders",
        "count how often"
    ]

    if (
        contains_phrase(question, product_words)
        and contains_phrase(question, frequency_words)
    ):
        return "top_products"


    # 9. Product category sales
    category_words = [
        "category", "categories",
        "product group", "product groups",
        "merchandise group", "merchandise groups",
        "merchandise category", "merchandise categories"
    ]

    category_metrics = [
        "sales", "revenue",
        "sold", "selling",
        "most", "highest",
        "top", "best", "generated",
        "earnings", "income",
        "revenue contribution"
    ]

    if (
        contains_phrase(question, category_words)
        and contains_phrase(question, category_metrics)
    ):
        return "category_sales"


    # Unsupported question
    return "unsupported"


def detect_product_metric(question):

    question = normalize_question(question)

    # 1. Count different orders containing each product
    distinct_order_words = [
        "distinct orders",
        "number of distinct orders",
        "greatest number of orders",
        "number of orders",
        "different orders",
        "orders containing",
        "appear in the greatest number of orders",
        "orders per product",
        "greatest number of unique orders",
        "number of unique orders",
        "unique orders",
        "orders that contain it",
        "count the different orders",
        "different orders containing",
        "unique purchases"
    ]

    if contains_phrase(question, distinct_order_words):
        return "distinct_orders"

    # 2. Count order-item records
    order_item_words = [
        "orders items",
        "order item",
        "order items",
        "orders item",
        
        "order item records",
        "order item count",
        "order item counts",
        "number of order items",
        "order item frequency",
        "frequently ordered",
        "most frequently purchased",
        "frequently purchased",
        "most frequently ordered",
        "purchase frequency",
        "most ordered",
        "ordered most",
        "how often",
        "appears as an order item",
        "as an order item",
        "count how often"
    ]

    if contains_phrase(question, order_item_words):
        return "order_items"

    return "unclear"


def build_schema_for_intent(intent, user_question=""):

    intent_tables = {
        "payment_analysis": ["payments"],
        "category_review_analysis": [
            "reviews", "orders", "order_items",
            "products", "product_categories"
        ],
        "monthly_order_analysis": ["orders"],
        "monthly_sales_analysis": ["orders", "order_items"],
        "delivery_performance": ["orders", "customers"],
        "customer_geography": ["customers"],
        "repeat_customers": ["customers", "orders"],
        "category_sales": ["orders", "order_items", "products","product_categories"],
        "seller_sales": ["order_items", "sellers"],
        "order_status_counts": ["orders"],
        "top_products": [
            "order_items",
            "products",
            "product_categories"
        ]
    }

    all_tables = [
        "customers", "orders", "order_items", "payments",
        "products", "product_categories", "reviews", "sellers"
    ]

    selected_tables = list(intent_tables.get(intent, all_tables))

    # Delivered-only seller and product queries need orders.
    normalized_question = normalize_question(user_question)

    if (
        intent in {"seller_sales", "top_products"}
        and re.search(r"\bdelivered\b", normalized_question)
        and "orders" not in selected_tables
    ):
        selected_tables.append("orders")

    selected_set = set(selected_tables)

    lines = schema_context.splitlines()

    # Database name
    database_header = next(
        (line for line in lines if line.startswith("DATABASE:")),
        "DATABASE: clarify_sql"
    )

    # Extract individual table definitions
    table_pattern = re.compile(
        r"(?ms)^TABLE:\s+(\w+)\s*\n(.*?)(?=^TABLE:\s+|^FOREIGN KEY RELATIONSHIPS:|^BUSINESS RULES:|\Z)"
    )

    table_blocks = {}

    for match in table_pattern.finditer(schema_context):

        table_name = match.group(1)

        table_blocks[table_name] = (
            f"TABLE: {table_name}\n{match.group(2).strip()}"
        )

    # Extract foreign-key relationships
    fk_section = ""

    if "FOREIGN KEY RELATIONSHIPS:" in schema_context:

        fk_section = schema_context.split(
            "FOREIGN KEY RELATIONSHIPS:", 1
        )[1].split("BUSINESS RULES:", 1)[0]

    selected_relationships = []

    for line in fk_section.splitlines():

        match = re.search(
            r"-\s*(\w+)\.\w+\s+REFERENCES\s+(\w+)\.",
            line
        )

        if not match:
            continue

        source_table, target_table = match.groups()

        if source_table in selected_set and target_table in selected_set:
            selected_relationships.append(line.strip())

    # Reviews and order_items share orders.order_id.
    if intent == "category_review_analysis":

        selected_relationships.append(
            "- reviews.order_id and order_items.order_id "
            "can be joined directly using order_id because "
            "both reference orders.order_id."
        )

    # Include relevant business rules
    business_section = ""

    if "BUSINESS RULES:" in schema_context:

        business_section = schema_context.split(
            "BUSINESS RULES:", 1
        )[1]

    relevant_business_rules = []

    for line in business_section.splitlines():

        if not line.strip():
            continue

        if (
            "order_items" in selected_set
            and "order_items" in line
        ):
            relevant_business_rules.append(line.strip())

        elif (
            "customers" in selected_set
            and "customer_unique_id" in line
        ):
            relevant_business_rules.append(line.strip())

        elif (
            selected_set.intersection(
                {"products", "product_categories"}
            )
            and "product_category_name" in line
        ):
            relevant_business_rules.append(line.strip())

    # Build selected schema
    output = [database_header, ""]

    for table in selected_tables:

        if table in table_blocks:

            output.append(table_blocks[table])
            output.append("")

    output.append("FOREIGN KEY RELATIONSHIPS:")

    if selected_relationships:
        output.extend(selected_relationships)
    else:
        output.append("- No JOIN relationship required.")

    output.append("")
    output.append("BUSINESS RULES:")

    output.extend(relevant_business_rules)

    return "\n".join(output)


def build_sql_prompt(
    user_question,
    clarification_history=None,
    product_metric=None
):

    # 1. Prepare conversation history
    if clarification_history:

        if isinstance(clarification_history, list):

            history_items = []

            for item in clarification_history:

                if isinstance(item, dict):
                    history_items.append(
                        f"{item.get('type', 'clarification')}: "
                        f"{item.get('answer', '')}"
                    )

                else:
                    history_items.append(str(item))

            history = "\n".join(history_items)

        else:
            history = str(clarification_history)

    else:
        history = "No clarification provided."

    # 2. Detect current intent
    intent = detect_query_intent(user_question)
    
    selected_schema = build_schema_for_intent(
    intent,
    user_question
)

    # 3. Prepare product metric instructions

    if product_metric == "order_items":

        product_metric_instructions = """
            Use order_items AS oi.

            Select oi.product_id.

            Count order-item records using COUNT(*).

            Use total_order_items as the result column.

            Group by oi.product_id.

            Order by total_order_items DESC.
        """

    elif product_metric == "distinct_orders":

        product_metric_instructions = """
            Use order_items AS oi.

            Select oi.product_id.

            Count different orders using COUNT(DISTINCT oi.order_id).

            Use total_orders as the result column.

            Group by oi.product_id.

            Order by total_orders DESC.
        """

    elif product_metric == "unclear":

        product_metric_instructions = """
            The product ranking metric is unclear.

            Ask whether the user wants:

            1. Number of order-item records.
            2. Number of distinct orders.

            Do not generate SQL until clarified.
        """

    else:

        product_metric_instructions = """
            Product metric instructions are not applicable
            unless the user asks about product frequency.
        """

        # 3.1 Detect additional product display information

    normalized_question = user_question.lower()

    if re.search(r"\b(categories|category)\b", normalized_question):

        product_display_instructions = """
            Display product categories.

            - Join products AS p using oi.product_id = p.product_id.
            - Join product_categories AS pc using
            p.product_category_name = pc.product_category_name.
            - Select pc.product_category_name_english.
            - Exclude NULL category names.
            - Include the category in GROUP BY.
        """

    elif re.search(r"\b(prices|price)\b", normalized_question):

        product_display_instructions = """
            Display the average product price.

            - Calculate AVG(oi.price) AS average_price.
            - Include the price expression in the SELECT clause.
        """

    elif re.search(r"\b(sales|revenue)\b", normalized_question):

        product_display_instructions = """
            Display total product sales.

            - Calculate SUM(oi.price) AS total_sales.
            - Include the sales expression in the SELECT clause.
        """

    else:

        product_display_instructions = """
            Display product IDs only, along with the selected ranking metric.
        """

    # 4. Instructions for new query types Q17-Q21

    new_intent_instructions = {

        # Q17: Payment analysis
        "payment_analysis": """
PAYMENT METHOD ANALYSIS:

- Use payments AS p.
- Group by p.payment_type.
- Count payment records using COUNT(*).
- Calculate total payment value using SUM(p.payment_value).
- Use payment_records as the count output alias.
- Use total_payment_value as the sum output alias.
- Sort by total_payment_value DESC.
- Return all payment types unless the user specifies otherwise.
- Do not join orders or order_items unnecessarily.
- Do not use oi.price as payment value.

Expected output columns:

payment_type,
payment_records,
total_payment_value
""",

        # Q18: Category review analysis
        "category_review_analysis": """
PRODUCT CATEGORY REVIEW ANALYSIS:

- Use reviews AS r.
- Join order_items AS oi using order_id.
- Join products AS p using product_id.
- Use p.product_category_name as the category.

IMPORTANT DUPLICATE HANDLING:

A single review can be associated with an order
containing multiple products from the same category.

Create a CTE named review_category.

Inside the CTE, select DISTINCT:

r.review_id,
r.order_id,
p.product_category_name,
r.review_score

Apply these filters inside the CTE:

r.review_score IS NOT NULL
p.product_category_name IS NOT NULL

This prevents repeated products from the same category
within one reviewed order from duplicating that review.

After the CTE:

- Join product_categories AS pc to review_category AS rc
  using product_category_name.
- Select pc.product_category_name.
- Calculate ROUND(AVG(rc.review_score)::numeric, 2)
  AS avg_review_score.
- Calculate COUNT(*) AS review_count.
- Group by pc.product_category_name.
- Sort by avg_review_score DESC.
- Return top 10 categories by default.

Do not calculate average review scores from duplicated rows.

Expected output columns:

product_category_name,
avg_review_score,
review_count
""",


        # Q19: Monthly order analysis
        "monthly_order_analysis": """
MONTHLY ORDER ANALYSIS:

- Use orders AS o.
- Use o.order_purchase_timestamp.
- Exclude NULL purchase timestamps.
- Group orders by calendar month.

Use exactly:

DATE_TRUNC(
    'month',
    o.order_purchase_timestamp
)::date AS purchase_month

- Count orders using COUNT(*).
- Use total_orders as the count output alias.
- Group by the same DATE_TRUNC expression.
- Use total_orders DESC as the default sorting order.
- Return top 10 months only when the user has not requested all months.

IMPORTANT TIME PERIOD RULES:

- If the user says "all available months", return ALL available months.
- Do NOT use LIMIT when the user requests all available months.
- If the user requests the last N months, anchor the period to the
  latest available order_purchase_timestamp in the orders table,
  NOT CURRENT_DATE.
- Identify the requested number of months as integer N.
- Replace N with its actual numeric value in the generated SQL.
- Calculate the lower bound using:
  DATE_TRUNC('month', (SELECT MAX(order_purchase_timestamp) FROM orders))
  - (N - 1) * INTERVAL '1 month'
- Example: last 12 months means 11 * INTERVAL '1 month'.
- Calculate the exclusive upper bound using:
  DATE_TRUNC('month', (SELECT MAX(order_purchase_timestamp) FROM orders))
  + INTERVAL '1 month'
- Apply both bounds to o.order_purchase_timestamp.
- If the user specifies a particular year or date range, apply the requested time filter.
- Never silently restrict the results to 10 months when the user explicitly requests all months.

IMPORTANT:

- Use purchase timestamp, not delivery timestamp.
- Do not apply order-status filters unless requested.
- Do not group by individual dates.
- Use calendar months.

Expected output columns:

purchase_month,
total_orders
""",



        # Monthly sales analysis
        "monthly_sales_analysis": """
MONTHLY SALES ANALYSIS:

TABLES AND JOIN:
- Use orders AS o.
- Use order_items AS oi.
- Join orders and order_items using:
  o.order_id = oi.order_id

SALES CALCULATION:
- Use o.order_purchase_timestamp as the sales date.
- Exclude NULL purchase timestamps.
- Calculate monthly sales using SUM(oi.price).
- Use total_sales as the sales output alias.
- Use order_items.price for sales calculation.
- Do NOT include freight_value in sales.
- Do NOT multiply sales through unnecessary joins.

MONTHLY GROUPING:

Use exactly:

DATE_TRUNC(
    'month',
    o.order_purchase_timestamp
)::date AS purchase_month

- Group by the same DATE_TRUNC expression.
- Return purchase_month and total_sales.
- Sort by purchase_month ASC.
- Return ALL available months by default.
- Do NOT add LIMIT unless the user explicitly requests
  a limited number of months.

TIME PERIOD RULES:

- If the user requests the last N months, anchor the period
  to the latest available order_purchase_timestamp in orders,
  NOT CURRENT_DATE.
- Identify the requested number of months as integer N.
- Replace N with its actual numeric value in the generated SQL.
- Calculate the lower bound using:
  DATE_TRUNC('month', (SELECT MAX(order_purchase_timestamp) FROM orders))
  - (N - 1) * INTERVAL '1 month'
- Example: last 12 months means 11 * INTERVAL '1 month'.
- Calculate the exclusive upper bound using:
  DATE_TRUNC('month', (SELECT MAX(order_purchase_timestamp) FROM orders))
  + INTERVAL '1 month'
- Apply both bounds to o.order_purchase_timestamp.
- If the user specifies a particular year or date range,
  apply the requested time filter.

ORDER STATUS RULES:

IMPORTANT: Follow the user's latest clarification answer
when deciding which orders to include.

1. If the user says "delivered orders only":

   Apply exactly this filter:

   o.order_status = 'delivered'

2. If the user says "all orders":

   - Include orders regardless of their order status.
   - Do NOT apply any order_status filter.
   - Do NOT use:
       o.order_status IS NOT NULL
       o.order_status != 'cancelled'
       o.order_status = 'delivered'
   - Do NOT add any other condition involving
     o.order_status.

3. Never assume that the user wants delivered orders.
   Follow the clarification answer.

TIME RULES:

- Use order_purchase_timestamp, not delivery timestamp.
- Do not group by individual dates.
- Use calendar months.
- Exclude NULL purchase timestamps only.

EXPECTED OUTPUT COLUMNS:

purchase_month,
total_sales
""",




        # Q20: Delivery performance

        "delivery_performance": """
DELIVERY PERFORMANCE ANALYSIS:

Generate the SQL using the exact structure below.
Do not change the CTE structure or move clauses.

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

OUTER QUERY:

SELECT
    customer_state,
    ROUND(AVG(delivery_days)::numeric, 2)
        AS avg_delivery_days,
    COUNT(DISTINCT order_id) AS delivered_orders
FROM delivery_records
GROUP BY customer_state
ORDER BY avg_delivery_days DESC
LIMIT 10;

IMPORTANT RULES:

1. The CTE must contain exactly ONE SELECT statement.
2. All three columns must be inside the CTE SELECT list.
3. Do not put SELECT after WHERE.
4. Do not put a comma before EXTRACT.
5. Do not put GROUP BY or ORDER BY inside the CTE.
6. The outer query must read FROM delivery_records.
7. Group only by customer_state.
8. Use COUNT(DISTINCT order_id) for delivered orders.
9. Sort using ORDER BY avg_delivery_days DESC.
10. Do not use ORDER BY AVG(delivery_days).
11. Use actual customer delivery date, not estimated delivery date.
12. Do not add unnecessary tables, filters, or joins.

Expected output columns:
customer_state,
avg_delivery_days,
delivered_orders
""",


        # Q21: Customer geography
        "customer_geography": """
CUSTOMER GEOGRAPHY ANALYSIS:

- Use customers AS c.
- Group by c.customer_state.
- Count distinct customers using:

COUNT(DISTINCT c.customer_unique_id)

- Use unique_customers as the output alias.
- Sort by unique_customers DESC.
- Return top 10 states by default.

IMPORTANT:

- Include ALL available customer states.
- Do not restrict results to SP, RJ, MG or any other
  selected states.
- Do not invent WHERE conditions.
- Do not add state filters unless the user explicitly
  requests a particular state or region.
- Do not join orders unnecessarily.
- Use customer_unique_id rather than customer_id
  when counting actual unique customers.

Expected output columns:

customer_state,
unique_customers
"""
    }

    # 5. Select instructions for detected intent

    intent_instructions = new_intent_instructions.get(
        intent,
        "Use the applicable query-specific rules below."
    )

    # 6. Build complete SQL prompt

    prompt = f"""
You are an intelligent Text-to-SQL assistant.

Generate correct PostgreSQL queries using the database schema.

DETECTED INTENT:
{intent}

DATABASE SCHEMA:
{selected_schema}


GENERAL RULES:

1. Use only tables and columns from the schema.

2. Use valid PostgreSQL syntax.

3. Generate only one SELECT query.

4. Never generate INSERT, UPDATE, DELETE,
   DROP, ALTER or TRUNCATE statements.

5. Use correct foreign-key relationships.

6. Never use undefined table aliases.

7. Do not join unnecessary tables.

8. Product sales means SUM(oi.price).

9. Shipping cost means SUM(oi.freight_value).

10. There is no separate product quantity column.

11. COUNT(*) on order_items counts order-item records,
    not physical product units.

12. Use customer_unique_id for actual customer analysis.

13. product_name_lenght is a length field,
    not an actual product name.

14. Use the exact output aliases specified
    in the query-specific instructions.

15. Do not invent filters, conditions, states,
    dates, or business requirements.

16. Do not silently restrict the dataset
    unless the user explicitly requests it.



CATEGORY SALES:

When finding product categories by sales, follow these exact rules:

TABLES AND JOINS:

- ALWAYS use order_items AS oi.
- Join products AS p using:
  oi.product_id = p.product_id
- Join product_categories AS pc using:
  p.product_category_name = pc.product_category_name.
- Join orders AS o using:
  oi.order_id = o.order_id.

CATEGORY DISPLAY:

- Select pc.product_category_name_english.
- Never use p.product_category_name_english.
- Exclude NULL English category names using:
  pc.product_category_name_english IS NOT NULL.
- Group by pc.product_category_name_english.

SALES:

- Calculate sales using exactly:
  SUM(oi.price) AS total_sales
- Do not include freight_value.
- Do not join payments.

ORDER STATUS:

- Apply o.order_status = 'delivered' ONLY when the user requests delivered orders.
- If the user requests all orders, do not apply any order_status filter.
- Never assume delivered orders.

RESULT:

- Sort by total_sales DESC.
- Return top 10 by default.

Expected output columns:

product_category_name_english,
total_sales


REPEAT CUSTOMER ANALYSIS:

When finding customers who placed multiple orders:

- Use customers AS c.
- Join orders AS o using customer_id.
- Group by c.customer_unique_id.
- Count distinct orders.
- Use total_orders as the output alias.
- Keep customers with more than one order.

Example:

SELECT
    c.customer_unique_id,
    COUNT(DISTINCT o.order_id) AS total_orders
FROM customers AS c
JOIN orders AS o
    ON c.customer_id = o.customer_id
GROUP BY c.customer_unique_id
HAVING COUNT(DISTINCT o.order_id) > 1
ORDER BY total_orders DESC;


TOP PRODUCTS ANALYSIS:

Use the following instructions according to
the detected product metric:

{product_metric_instructions}

Additional product display instructions:

{product_display_instructions}

Additional rules:

- ALWAYS use order_items AS oi.
- Use oi.product_id for product grouping.
- Join products only when product display instructions require it.
- Join product_categories only when category information is requested.
- Do not join unnecessary tables.
- Do NOT join orders unless delivered orders
  are explicitly requested.
- If delivered orders are requested, join orders AS o
  using oi.order_id = o.order_id.
- Apply o.order_status = 'delivered' ONLY when requested.
- Do NOT invent any order-status filters.
- Do NOT use SUM(oi.price) for order frequency.
- Return top 10 by default.
- Do not join unnecessary tables.




SELLER SALES:

When finding sellers by sales:

- ALWAYS use order_items AS oi.
- ALWAYS join sellers AS s.
- Use the exact table structure:

FROM order_items AS oi
JOIN sellers AS s
    ON oi.seller_id = s.seller_id

- Select s.seller_id.
- Calculate sales using exactly:

SUM(oi.price) AS total_sales

- Group by s.seller_id.
- Sort by total_sales DESC.
- Return top 10 sellers by default.

ORDER STATUS RULES:

1. If the user requests "all orders":

   - Do not join orders unnecessarily.
   - Do not apply any order_status filter.
   - Use order_items and sellers only.

2. If the user requests "delivered orders only":

   - Additionally join orders AS o using:

     oi.order_id = o.order_id

   - Apply exactly:

     o.order_status = 'delivered'

3. Do not assume delivered orders unless requested.

IMPORTANT:

- Use oi.price, not oi.freight_value.
- Do not invent a seller_name column.
- The sellers table contains seller_id, seller_city and seller_state.
- Do not omit the sellers JOIN.
- Do not change the required seller_id relationship.



ORDER STATUS ANALYSIS:

When counting orders by status:

- Use orders AS o.
- Select o.order_status.
- Count using COUNT(*) or COUNT(o.order_id).
- Use total_orders as the output alias.
- Group by o.order_status.
- Sort by total_orders DESC.

Do not sort alphabetically by order_status.


NEW QUERY TYPE INSTRUCTIONS:

{intent_instructions}


ORDER STATUS RULES:

1. The orders table contains order_status.

2. If the user explicitly says delivered orders,
   use o.order_status = 'delivered'.

3. Do not ask what delivered orders means.

4. Do not silently assume an order status.

5. Do not require order_delivered_customer_date
   unless the user specifically requests it.

6. Do not use OR to include other statuses when
   the user specifically requests delivered orders only.


CLARIFICATION RULES:

1. Ask for clarification when important information
   is missing or genuinely ambiguous.

2. Ask only one useful clarification question at a time.

3. Do not ask about information already provided.

4. Preserve previous clarification answers.

5. Do not invent business information.

6. Do not ask for clarification when the user's
   requested calculation and filters are clear.


CONVERSATION HISTORY:
{history}


USER QUESTION:
{user_question}


OUTPUT FORMAT:

Return valid JSON only.

If clarification is needed:

{{
    "status": "clarification_needed",
    "clarification_question": "Your question here",
    "sql": null
}}

If the question is clear:

{{
    "status": "ready",
    "clarification_question": null,
    "sql": "Your PostgreSQL query here"
}}

Do not include Markdown code fences.
Do not include explanations outside the JSON.
"""

    return prompt


def generate_with_llm(user_question, clarification_history=None):

    # Detect question intent
    intent = detect_query_intent(user_question)

    # Detect product metric only for product questions
    product_metric = None

    if intent == "top_products":
        product_metric = detect_product_metric(user_question)

    # Build prompt
    prompt_text = build_sql_prompt(
        user_question,
        clarification_history,
        product_metric
    )

    response = chat_with_llm(
        prompt_text,
        "SQL GENERATION"
    )

    return response


def repair_sql_with_llm(query, failed_checks, user_question=""):

    # 1. Prepare validation feedback
    feedback = "\n".join(
        f"- {rule}" for rule in failed_checks
    )

    correction_rules = []

    question_lower = user_question.lower()

    # Deterministic repair for delivery-performance sorting
    if (
        detect_query_intent(user_question) == "delivery_performance"
        and "Business rule 15" in failed_checks
    ):

        corrected_query, replacements = re.subn(
            r"order\s+by\s+avg\s*\(\s*avg_delivery_days\s*\)\s+desc",
            "ORDER BY avg_delivery_days DESC",
            query,
            count=1,
            flags=re.IGNORECASE
        )

        if replacements:
            return json.dumps({
                "status": "ready",
                "sql": corrected_query
            })

    
    # Deterministic repair for Category Sales queries
    if (
        detect_query_intent(user_question) == "category_sales"
        and any(
            check.startswith("Required table")
            or check.startswith("Business rule")
            for check in failed_checks
        )
    ):

        question = user_question.lower()

        where_conditions = [
            "pc.product_category_name_english IS NOT NULL"
        ]

        if re.search(r"\bdelivered\b", question):
            where_conditions.append(
                "o.order_status = 'delivered'"
            )

        where_clause = " AND ".join(where_conditions)

        corrected_sql = f"""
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
            WHERE {where_clause}
            GROUP BY pc.product_category_name_english
            ORDER BY total_sales DESC
            LIMIT 10
        """

        return json.dumps({
            "status": "ready",
            "sql": corrected_sql
        })




    # Deterministic repair for Top Products queries
    if detect_query_intent(user_question) == "top_products":

        metric = detect_product_metric(user_question)
        question = user_question.lower()

        delivered_requested = "delivered" in question

        # Ranking metric
        if metric == "distinct_orders":
            count_expression = (
                "COUNT(DISTINCT oi.order_id) AS total_orders"
            )
            sort_column = "total_orders"

        elif metric == "order_items":
            count_expression = (
                "COUNT(*) AS total_order_items"
            )
            sort_column = "total_order_items"

        else:
            return json.dumps({
                "status": "rejected",
                "reason": "Unsupported product ranking metric."
            })

        # Additional display information
        extra_columns = []
        extra_joins = ""
        extra_filters = ""

        if re.search(r"\b(prices|price)\b", question):
            extra_columns.append(
                "AVG(oi.price) AS average_price"
            )

        if re.search(r"\b(sales|revenue)\b", question):
            extra_columns.append(
                "SUM(oi.price) AS total_sales"
            )

        if re.search(r"\b(categories|category)\b", question):
            extra_columns.append(
                "pc.product_category_name_english"
            )

            extra_joins = """
                JOIN products AS p
                    ON oi.product_id = p.product_id
                JOIN product_categories AS pc
                    ON p.product_category_name =
                       pc.product_category_name
            """

            extra_filters = """
                AND pc.product_category_name_english IS NOT NULL
            """

        # Build SELECT columns
        select_columns = [
            "oi.product_id",
            count_expression
        ] + extra_columns

        select_clause = ",\n                    ".join(select_columns)

        # Build optional delivered-order join
        delivered_join = ""
        where_clause = ""

        if delivered_requested:
            delivered_join = """
                JOIN orders AS o
                    ON oi.order_id = o.order_id
            """
            where_clause = """
                WHERE o.order_status = 'delivered'
            """

        # Add category filter if required
        if extra_filters:
            if where_clause:
                where_clause += extra_filters
            else:
                where_clause = (
                    "WHERE "
                    + extra_filters.replace("AND ", "", 1)
                )

        group_columns = ["oi.product_id"]

        if "pc.product_category_name_english" in extra_columns:
            group_columns.append(
                "pc.product_category_name_english"
            )

        group_clause = ", ".join(group_columns)

        corrected_sql = f"""
            SELECT
                {select_clause}
            FROM order_items AS oi
            {delivered_join}
            {extra_joins}
            {where_clause}
            GROUP BY {group_clause}
            ORDER BY {sort_column} DESC
            LIMIT 10
        """

        return json.dumps({
            "status": "ready",
            "sql": corrected_sql
        })



    # 2. Fix delivered-order condition
    if (
        "delivered" in question_lower
        and (
            "No OR condition" in failed_checks
            or "Delivered status filter" in failed_checks
        )
    ):


        correction_rules.append("""
        DELIVERED ORDER CORRECTION:

        - Use exactly: o.order_status = 'delivered'.
        - Remove OR conditions that allow other statuses.
        - Use AND when combining with other requested filters.
        - Do not use order_delivered_customer_date
        as an alternative to order_status.
        - Do NOT add:
        o.order_delivered_customer_date IS NOT NULL
        as an additional filter.
        - Do not exclude delivered-status orders merely
        because their delivery timestamp is NULL.
        - Apply only the filters explicitly requested
        by the user.
        """)


    # 3. Detect category-related question synonyms
    category_terms = [
        "category",
        "categories",
        "categorical",
        "merchandise",
        "merchandise group",
        "merchandise groups",
        "product group",
        "product groups"
    ]

    is_category_question = any(
        term in question_lower
        for term in category_terms
    )

    # 4. Fix missing product category condition
    if (
        "Business rule 2" in failed_checks
        and is_category_question
    ):

        category_instruction = """
CATEGORY SALES CORRECTION:

Always include:

p.product_category_name IS NOT NULL

Preserve existing JOIN relationships.
Preserve SUM(oi.price) for revenue.
Group by p.product_category_name.
Do not use OR to combine filters.
"""

        if "delivered" in question_lower:

            category_instruction += """
The user explicitly requested delivered orders only.

Also include:

o.order_status = 'delivered'

Combine both conditions using AND.
"""

        correction_rules.append(category_instruction)

    # 5. Detect order-status questions
    order_status_terms = [
        "order status",
        "order statuses",
        "order state",
        "order states",
        "orders for each status",
        "orders for every status",
        "orders by status",
        "order counts by status"
    ]

    is_order_status_question = any(
        term in question_lower
        for term in order_status_terms
    )

    # 6. Fix incorrect orders table alias and column
    if (
        is_order_status_question
        and (
            "Required table 1" in failed_checks
            or "Business rule 2" in failed_checks
        )
    ):

        correction_rules.append("""
ORDER STATUS SQL CORRECTION:

Use the orders table with alias o.

Use this exact structure:

SELECT
    o.order_status,
    COUNT(*) AS total_orders
FROM orders AS o
GROUP BY o.order_status
ORDER BY total_orders DESC;

Important:

- Always use orders AS o.
- Qualify order_status as o.order_status.
- Use GROUP BY o.order_status.
- Use COUNT(*) AS total_orders.
- Sort by total_orders DESC.
- Do not sort alphabetically by order_status.
- Do not introduce unnecessary JOINs.
""")

    # 7. Fix incorrect order-status ranking
    if "Order status ranking" in failed_checks:

        correction_rules.append("""
ORDER STATUS RANKING CORRECTION:

Always use:

ORDER BY total_orders DESC

Do not sort alphabetically by order_status.

The largest order count must appear first.

Preserve the existing GROUP BY order_status calculation.
""")

    # 8. Prepare correction instructions
    if correction_rules:

        extra_instructions = "\n".join(
            correction_rules
        )

    else:

        extra_instructions = """
Review all validation errors carefully.

Correct every reported validation error.
Preserve the original business logic.
Do not introduce unnecessary tables or filters.
"""

    # 9. Build repair prompt
    repair_prompt = f"""
You are a PostgreSQL SQL correction assistant.

DATABASE SCHEMA:
{schema_context}

USER REQUEST:
{user_question}

ORIGINAL SQL:
{query}

VALIDATION ERRORS:
{feedback}

REQUIRED CORRECTIONS:
{extra_instructions}

RULES:

1. Correct every reported validation error.
2. Preserve the user's original request.
3. Do not introduce unnecessary tables.
4. Use only existing columns and relationships.
5. Generate one SELECT query only.
6. Preserve correct calculations and JOINs.
7. Do not add filters that the user did not request.
8. Follow all required correction instructions.

Return valid JSON only:

{{
    "status": "ready",
    "sql": "Corrected PostgreSQL query"
}}

Do not include Markdown code fences.
Do not include explanations outside the JSON.
"""


    response = chat_with_llm(
        repair_prompt,
        "SQL REPAIR"
    )

    return response


INTENT_RULES = {

    "category_sales": {

        "Required tables": [
            r"\b(?:from|join)\s+orders\s+(?:as\s+)?o\b",
            r"\b(?:from|join)\s+order_items\s+(?:as\s+)?oi\b",
            r"\bjoin\s+products\s+(?:as\s+)?p\b",
            r"\bjoin\s+product_categories\s+(?:as\s+)?pc\b"
        ],

        "Required logic": [
            r"sum\s*\(\s*oi\.price\s*\)",
            r"oi\.product_id\s*=\s*p\.product_id",
            r"p\.product_category_name\s*=\s*pc\.product_category_name",
            r"pc\.product_category_name_english\s+is\s+not\s+null",
            r"group\s+by\s+pc\.product_category_name_english"
        ]
    },

    "seller_sales": {
        "Required tables": [
            r"\b(?:from|join)\s+order_items\s+(?:as\s+)?oi\b",
            r"\bjoin\s+sellers\s+(?:as\s+)?s\b"
        ],
        "Required logic": [
            r"sum\s*\(\s*oi\.price\s*\)",
            r"oi\.seller_id\s*=\s*s\.seller_id",
            r"group\s+by\s+s\.seller_id"
        ]
    },

    "repeat_customers": {
        "Required tables": [
            r"\bfrom\s+customers\s+(?:as\s+)?c\b",
            r"\bjoin\s+orders\s+(?:as\s+)?o\b"
        ],
        "Required logic": [
            r"c\.customer_id\s*=\s*o\.customer_id",
            r"c\.customer_unique_id",
            r"count\s*\(\s*distinct\s+o\.order_id\s*\)",
            r"having\s+count\s*\(\s*distinct\s+o\.order_id\s*\)\s*>\s*1"
        ]
    },

    "top_products": {
    "Required tables": [
        r"\b(?:from|join)\s+order_items\s+(?:as\s+)?oi\b"
    ],
    "Required logic": [
        r"\boi\.product_id\b",
        r"count\s*\(\s*\*\s*\)",
        r"group\s+by\s+oi\.product_id",
        r"order\s+by\s+total_order_items\s+desc",
        r"limit\s+10"
    ]
},


    "order_status_counts": {

        "Required tables": [
            r"\borders\b"
        ],

        "Required logic": [
            r"count\s*\(\s*(?:\*|(?:distinct\s+)?(?:o\.)?order_id)\s*\)",
            r"group\s+by\s+(?:o\.)?order_status"
        ]
    }
}



def validate_by_intent(query, intent):

    # 1. Define validation rules for new query types

    NEW_INTENT_RULES = {

        # Q17: Payment analysis
        "payment_analysis": {

            "Required tables": [
                r"\bpayments\b"
            ],

            "Required logic": [
                r"\bpayment_type\b",
                r"\bpayment_value\b",
                r"sum\s*\(\s*(?:p\.)?payment_value\s*\)",
                r"count\s*\(\s*\*\s*\)",
                r"\bpayment_records\b",
                r"\btotal_payment_value\b",
                r"order\s+by\s+total_payment_value\s+desc"
            ]
        },

        # Q18: Category review analysis
        "category_review_analysis": {

            "Required tables": [
                r"\breviews\b",
                r"\border_items\b",
                r"\bproducts\b",
                r"\bproduct_categories\b"
            ],

            "Required logic": [
                r"\bwith\s+review_category\b",
                r"\bselect\s+distinct\b",
                r"\breview_id\b",
                r"\breview_score\b",
                r"\bproduct_category_name\b",
                r"review_score\s+is\s+not\s+null",
                r"product_category_name\s+is\s+not\s+null",
                r"avg\s*\(\s*(?:rc\.)?review_score\s*\)",
                r"\bavg_review_score\b",
                r"count\s*\(\s*\*\s*\)",
                r"\breview_count\b",
                r"group\s+by",
                r"order\s+by\s+avg_review_score\s+desc"
            ]
        },

        # Q19: Monthly order analysis
        "monthly_order_analysis": {

            "Required tables": [
                r"\borders\b"
            ],

            "Required logic": [
                r"date_trunc\s*\(\s*'month'",
                r"order_purchase_timestamp",
                r"::date",
                r"\bpurchase_month\b",
                r"count\s*\(\s*\*\s*\)",
                r"\btotal_orders\b",
                r"group\s+by\s+(?:date_trunc|purchase_month)",
                r"order\s+by\s+total_orders\s+desc"
            ]
        },


        # Monthly sales analysis
        "monthly_sales_analysis": {

            "Required tables": [
                r"\borders\b",
                r"\border_items\b"
            ],

            "Required logic": [
                r"date_trunc\s*\(\s*'month'",
                r"order_purchase_timestamp",
                r"::date",
                r"\bpurchase_month\b",
                r"sum\s*\(\s*(?:oi\.)?price\s*\)",
                r"\btotal_sales\b",
                r"group\s+by\s+(?:date_trunc|purchase_month)",
                r"order\s+by\s+purchase_month(?:\s+asc)?"
            ]
        },


        # Q20: Delivery performance
        "delivery_performance": {

            "Required tables": [
                r"\borders\b",
                r"\bcustomers\b"
            ],

            "Required logic": [
                r"\bwith\s+delivery_records\b",
                r"\bcustomer_state\b",
                r"\border_id\b",
                r"\border_status\s*=\s*'delivered'",
                r"order_purchase_timestamp",
                r"order_delivered_customer_date",
                r"extract\s*\(\s*epoch",
                r"86400",
                r"\bdelivery_days\b",
                r"avg\s*\(\s*delivery_days\s*\)",
                r"\bavg_delivery_days\b",
                r"count\s*\(\s*distinct\s+order_id\s*\)",
                r"\bdelivered_orders\b",
                r"group\s+by",
                r"order\s+by\s+(?:avg_delivery_days|avg\s*\(\s*delivery_days\s*\))\s+desc"
            ]
        },

        # Q21: Customer geography
        "customer_geography": {

            "Required tables": [
                r"\bcustomers\b"
            ],

            "Required logic": [
                r"\bcustomer_state\b",
                r"count\s*\(\s*distinct\s+(?:c\.)?customer_unique_id\s*\)",
                r"\bunique_customers\b",
                r"group\s+by\s+(?:c\.)?customer_state",
                r"order\s+by\s+unique_customers\s+desc"
            ]
        }
    }

    # 2. Select the appropriate validation profile
    # New rules take priority; existing rules remain available.

    if intent in NEW_INTENT_RULES:

        profile = NEW_INTENT_RULES[intent]

    elif intent in INTENT_RULES:

        profile = INTENT_RULES[intent]

    else:

        return False, {
            "Unsupported intent": False
        }

    # 3. Normalize SQL

    normalized_query = " ".join(
        query.lower().split()
    )

    checks = {}

    # 4. Check required tables

    for index, pattern in enumerate(
        profile["Required tables"], 1
    ):

        checks[f"Required table {index}"] = bool(
            re.search(pattern, normalized_query)
        )

    # 5. Check required business logic

    for index, pattern in enumerate(
        profile["Required logic"], 1
    ):

        checks[f"Business rule {index}"] = bool(
            re.search(pattern, normalized_query)
        )

    # 6. Final validation result

    all_passed = all(checks.values())

    return all_passed, checks



def validate_product_query(query, product_metric, user_question=""):

    query = " ".join(query.lower().split())
    question = user_question.lower()

    checks = {}

    # Common checks
    checks["Order items table"] = bool(
        re.search(
            r"\bfrom\s+order_items\s+(?:as\s+)?oi\b",
            query
        )
    )

    checks["Product ID grouping"] = bool(
        re.search(r"group\s+by\s+oi\.product_id", query)
    )

    checks["Top 10 limit"] = bool(
        re.search(r"\blimit\s+10\b", query)
    )

    # Ranking metric validation
    if product_metric == "order_items":

        checks["Correct count"] = bool(
            re.search(r"count\s*\(\s*\*\s*\)", query)
        )

        checks["Correct sorting"] = bool(
            re.search(
                r"order\s+by\s+total_order_items\s+desc",
                query
            )
        )

    elif product_metric == "distinct_orders":

        checks["Correct count"] = bool(
            re.search(
                r"count\s*\(\s*distinct\s+(?:oi|o)\.order_id\s*\)",
                query
            )
        )

        checks["Correct sorting"] = bool(
            re.search(
                r"order\s+by\s+total_orders\s+desc",
                query
            )
        )

    else:
        checks["Supported metric"] = False

    # Additional display validation
    if re.search(r"\b(prices|price)\b", question):

        checks["Average product price"] = bool(
            re.search(r"avg\s*\(\s*oi\.price\s*\)", query)
        )

    elif re.search(r"\b(sales|revenue)\b", question):

        checks["Total product sales"] = bool(
            re.search(r"sum\s*\(\s*oi\.price\s*\)", query)
        )

    elif re.search(r"\b(categories|category)\b", question):

        checks["Products join"] = bool(
            re.search(
                r"\bjoin\s+products\s+(?:as\s+)?p\b",
                query
            )
        )

        checks["Category table join"] = bool(
            re.search(
                r"\bjoin\s+product_categories\s+(?:as\s+)?pc\b",
                query
            )
        )

        checks["English category selected"] = bool(
            re.search(
                r"\bpc\.product_category_name_english\b",
                query
            )
        )

    return all(checks.values()), checks



def validate_sql_ast(query):

    if not query or not query.strip():
        return False, "SQL query is empty."

    try:
        # Parse PostgreSQL SQL
        statements = sqlglot.parse(
            query,
            read="postgres"
        )

        # Remove empty statements
        statements = [
            statement for statement in statements
            if statement is not None
        ]

        # Allow only one SQL statement
        if len(statements) != 1:
            return False, "Only one SQL statement is allowed."

        parsed = statements[0]

        # Allow only SELECT queries
        if not isinstance(parsed, exp.Select):
            return False, "Only SELECT queries are allowed."

        # Identify all CTE names
        cte_names = set()

        for cte in parsed.find_all(exp.CTE):
            cte_names.add(cte.alias_or_name.lower())

        # Collect physical tables separately
        used_tables = set()

        for table in parsed.find_all(exp.Table):

            table_name = table.name.lower()

            # Ignore CTE references
            if table_name in cte_names:
                continue

            used_tables.add(table_name)

        if not used_tables:
            return False, "No database table found."

        # Validate physical tables
        unknown_tables = used_tables - ALLOWED_TABLES

        if unknown_tables:
            return False, f"Unknown tables: {unknown_tables}"

        return True, "SQL passed AST validation."

    except Exception as error:

        return False, f"SQL parsing failed: {error}"


def validate_columns_ast(query):

    try:
        parsed = sqlglot.parse_one(
            query,
            read="postgres"
        )

        if not isinstance(parsed, exp.Select):
            return False, "Only SELECT queries are allowed."

        # Step 1: Identify CTEs and their output columns
        cte_columns = {}

        for cte in parsed.find_all(exp.CTE):

            cte_name = cte.alias_or_name.lower()

            # Get the SELECT query inside the CTE
            cte_query = cte.this

            if isinstance(cte_query, exp.Select):

                output_columns = set()

                for expression in cte_query.expressions:

                    # Explicit alias, e.g. p.category AS category
                    if expression.alias:
                        output_columns.add(
                            expression.alias.lower()
                        )

                    # Direct column, e.g. p.product_category_name
                    elif isinstance(expression, exp.Column):
                        output_columns.add(
                            expression.name.lower()
                        )

                # Respect an explicit CTE column list, if present
                cte_alias = cte.args.get("alias")

                if cte_alias and cte_alias.args.get("columns"):
                    output_columns = {
                        col.name.lower()
                        for col in cte_alias.args["columns"]
                    }

                cte_columns[cte_name] = output_columns

        # Step 2: Build table alias mapping
        aliases = {}

        for table in parsed.find_all(exp.Table):

            table_name = table.name.lower()
            alias_name = table.alias_or_name.lower()

            aliases[alias_name] = table_name

        # Step 3: Validate qualified columns
        for column in parsed.find_all(exp.Column):

            column_name = column.name.lower()
            table_alias = column.table.lower()

            # Skip unqualified columns for now
            if not table_alias:
                continue

            # Check whether alias exists
            if table_alias not in aliases:
                return False, (
                    f"Unknown table alias: {table_alias}"
                )

            table_name = aliases[table_alias]

            # Check CTE output columns
            if table_name in cte_columns:

                if column_name not in cte_columns[table_name]:
                    return False, (
                        f"Unknown column: "
                        f"{table_alias}.{column_name}"
                    )

                continue

            # Check physical database columns
            if column_name not in ALLOWED_COLUMNS.get(
                table_name, set()
            ):
                return False, (
                    f"Unknown column: "
                    f"{table_alias}.{column_name}"
                )

        return True, "All qualified columns are valid."

    except Exception as error:

        return False, f"Validation failed: {error}"


def validate_joins_ast(query):

    try:
        parsed = sqlglot.parse_one(
            query,
            read="postgres"
        )

        # Step 1: Identify CTE names
        cte_names = {
            cte.alias_or_name.lower()
            for cte in parsed.find_all(exp.CTE)
            if cte.alias_or_name
        }

        # Step 2: Map physical table aliases
        aliases = {}

        for table in parsed.find_all(exp.Table):

            table_name = table.name.lower()

            if table_name in cte_names:
                continue

            aliases[table.alias_or_name.lower()] = table_name

        # Step 2.1: Map CTE aliases
        cte_aliases = {}

        for table in parsed.find_all(exp.Table):

            table_name = table.name.lower()

            if table_name in cte_names:
                cte_aliases[table.alias_or_name.lower()] = table_name

        # Step 2.2: Map CTE output columns to their source columns
        cte_column_sources = {}

        for cte in parsed.find_all(exp.CTE):

            cte_name = cte.alias_or_name.lower()
            cte_query = cte.this

            if not isinstance(cte_query, exp.Select):
                continue

            cte_alias = cte.args.get("alias")
            explicit_columns = (
                (cte_alias.args.get("columns") or [])
                if cte_alias
                else []
            )

            for index, expression in enumerate(cte_query.expressions):

                if index < len(explicit_columns):
                    output_name = explicit_columns[index].name.lower()

                elif isinstance(expression, exp.Alias):
                    output_name = expression.alias.lower()

                elif isinstance(expression, exp.Column):
                    output_name = expression.name.lower()

                else:
                    continue

                source_expression = (
                    expression.this
                    if isinstance(expression, exp.Alias)
                    else expression
                )

                if not isinstance(source_expression, exp.Column):
                    continue

                source_alias = source_expression.table.lower()
                source_table = aliases.get(source_alias)

                if source_table:
                    cte_column_sources.setdefault(
                        cte_name, {}
                    )[output_name] = (
                        source_table,
                        source_expression.name.lower()
                    )

        # Step 3: Build direct foreign-key relationships
        allowed_joins = set()

        # Also build a graph of table relationships
        relationship_graph = {}

        for _, row in foreign_keys.iterrows():

            left = (
                row["table_name"].lower(),
                row["column_name"].lower()
            )

            right = (
                row["referenced_table"].lower(),
                row["referenced_column"].lower()
            )

            allowed_joins.add(
                frozenset([left, right])
            )

            # Store table-level relationships
            left_table = left[0]
            right_table = right[0]

            relationship_graph.setdefault(
                left_table, set()
            ).add(right_table)

            relationship_graph.setdefault(
                right_table, set()
            ).add(left_table)

        # Step 4: Check each JOIN
        for join in parsed.find_all(exp.Join):

            joined_table = join.this

            if not isinstance(joined_table, exp.Table):
                return False, "Unsupported JOIN structure."

            joined_table_name = joined_table.name.lower()
            joined_alias = joined_table.alias_or_name.lower()

            # CTE JOINs are handled separately
            if joined_table_name in cte_names:
                continue

            on_condition = join.args.get("on")

            if on_condition is None:
                return False, "JOIN condition is missing."

            valid_relationship = False

            for condition in on_condition.find_all(exp.EQ):

                left = condition.this
                right = condition.expression

                if not (
                    isinstance(left, exp.Column)
                    and isinstance(right, exp.Column)
                ):
                    continue

                left_alias = left.table.lower()
                right_alias = right.table.lower()

                left_table = aliases.get(left_alias)
                right_table = aliases.get(right_alias)

                if left_table:
                    left_key = (
                        left_table,
                        left.name.lower()
                    )
                else:
                    cte_name = cte_aliases.get(left_alias)
                    left_key = (
                        cte_column_sources.get(cte_name, {}).get(
                            left.name.lower()
                        )
                        if cte_name else None
                    )

                if right_table:
                    right_key = (
                        right_table,
                        right.name.lower()
                    )
                else:
                    cte_name = cte_aliases.get(right_alias)
                    right_key = (
                        cte_column_sources.get(cte_name, {}).get(
                            right.name.lower()
                        )
                        if cte_name else None
                    )

                if left_key is None or right_key is None:
                    continue

                relationship = frozenset([
                    left_key,
                    right_key
                ])

                # Check direct foreign-key relationship
                if relationship in allowed_joins:
                    valid_relationship = True
                    break

                # Check shared-parent relationship
                # Example: reviews.order_id = order_items.order_id
                shared_tables = (
                    relationship_graph.get(left_key[0], set())
                    &
                    relationship_graph.get(right_key[0], set())
                )

                if (
                    left_key[1] == right_key[1]
                    and shared_tables
                ):
                    valid_relationship = True
                    break

            if not valid_relationship:
                return False, (
                    f"Invalid JOIN relationship for "
                    f"table: {joined_table.name}"
                )

        return True, "All JOIN relationships are valid."

    except Exception as error:

        return False, f"JOIN validation failed: {error}"


def validate_sql_structure(query):

    # 1. Validate SQL and tables
    table_valid, message = validate_sql_ast(query)

    if not table_valid:
        return False, message

    # 2. Validate columns and aliases
    column_valid, message = validate_columns_ast(query)

    if not column_valid:
        return False, message

    # 3. Validate JOIN relationships
    join_valid, message = validate_joins_ast(query)

    if not join_valid:
        return False, message

    return True, "SQL passed all structural checks."


def validate_requested_filters(query, user_question):

    question = user_question.lower()

    checks = {}

    if "delivered" in question:

        try:
            parsed = sqlglot.parse_one(
                query,
                read="postgres"
            )

            where_clause = parsed.find(exp.Where)

            if where_clause is None:
                checks["Delivered status filter"] = False
                checks["No OR condition"] = False

            else:
                # Check delivered status condition
                has_delivered_filter = any(
                    isinstance(node.this, exp.Column)
                    and node.this.name.lower() == "order_status"
                    and isinstance(node.expression, exp.Literal)
                    and node.expression.this.lower() == "delivered"
                    for node in where_clause.this.find_all(exp.EQ)
                )

                # Reject OR conditions for delivered-only queries
                has_or_condition = any(
                    isinstance(node, exp.Or)
                    for node in where_clause.this.walk()
                )

                checks["Delivered status filter"] = has_delivered_filter

                checks["No OR condition"] = not has_or_condition

        except Exception:
            checks["SQL parsing"] = False

    return all(checks.values()), checks


def validate_order_status_ranking(query):

    try:
        parsed = sqlglot.parse_one(
            query,
            read="postgres"
        )

        order_clause = parsed.args.get("order")

        if order_clause is None:
            return False, "ORDER BY clause is missing."

        order_expressions = order_clause.expressions

        if not order_expressions:
            return False, "ORDER BY expression is missing."

        # Check the first sorting expression
        first_order = order_expressions[0]

        if not isinstance(first_order, exp.Ordered):
            return False, "Explicit DESC sorting is required."

        sort_column = first_order.this

        correct_column = (
            isinstance(sort_column, exp.Column)
            and sort_column.name.lower() == "total_orders"
        )

        descending = first_order.args.get("desc") is True

        if not correct_column:
            return False, "Must sort by total_orders."

        if not descending:
            return False, "Must use DESC sorting."

        return True, "Order status ranking is correct."

    except Exception as error:

        return False, f"Ranking validation failed: {error}"


def execute_validated_query(validation_result):

    if validation_result.get("status") != "validated":
        print("Execution blocked: SQL is not validated.")
        return None

    query = validation_result["sql"]
    intent = validation_result["intent"]
    product_metric = validation_result.get("product_metric")
    user_question = validation_result.get("user_question", "")

    # 1. Check AST structure
    syntax_valid, message = validate_sql_structure(query)

    if not syntax_valid:
        print("Execution blocked:", message)
        return None

    # 2. Check business rules
    if intent == "top_products":

        business_valid, checks = validate_product_query(
            query, product_metric,user_question
        )

    else:

        business_valid, checks = validate_by_intent(
            query, intent
        )

    if not business_valid:
        print("Execution blocked: Business rules failed.")
        print(checks)
        return None

    # 3. Execute through read-only connection
    try:

        with reader_engine.begin() as connection:

            read_only = connection.execute(
                text("SHOW transaction_read_only")
            ).scalar_one()

            if read_only != "on":
                print("Execution blocked: Database is not read-only.")
                return None

            connection.execute(
                text("SET LOCAL statement_timeout = '10s'")
            )

            results = pd.read_sql_query(query, connection)

        print("Query executed successfully!")

        return results

    except Exception as error:

        print("Query execution failed:", error)
        return None


def execute_checked_query(validation_result, user_question):

    # Check whether SQL passed validation
    if validation_result.get("status") != "validated":
        print("Query rejected.")
        return None

    # Check requested filters
    filter_valid, filter_checks = validate_requested_filters(
        validation_result["sql"],
        user_question
    )

    if not filter_valid:
        print("Query rejected: Requested filters are missing.")
        print(filter_checks)
        return None

    # Execute through our read-only connection
    return execute_validated_query(validation_result)


def run_clarifysql(user_question, max_repairs=2):

    # 1. Detect intent
    intent = detect_query_intent(user_question)

    if intent == "unsupported":
        return {
            "status": "unsupported",
            "reason": "Question type is not supported."
        }

    print("Detected intent:", intent)

    # 2. Detect product metric when required
    product_metric = None

    if intent == "top_products":

        product_metric = detect_product_metric(user_question)

        if product_metric == "unclear":
            return {
                "status": "clarification_needed",
                "question": (
                    "Do you want to count order-item records "
                    "or distinct orders?"
                )
            }

    # 3. Generate SQL
    print("Generating SQL...")

    response = generate_with_llm(user_question)

    try:
        data = json.loads(response)

    except json.JSONDecodeError:
        return {
            "status": "rejected",
            "reason": "Invalid JSON response."
        }

    if data.get("status") == "clarification_needed":
        return data

    query = data.get("sql")

    if not isinstance(query, str) or not query.strip():
        return {
            "status": "rejected",
            "reason": "Missing SQL query."
        }

    # 4. Validation and automatic repair loop
    for attempt in range(max_repairs + 1):

        print(f"\nValidation attempt: {attempt + 1}")

        # 4.1 AST validation
        syntax_valid, syntax_message = validate_sql_structure(
            query
        )

        # 4.2 Business-rule validation
        if intent == "top_products":

            business_valid, checks = validate_product_query(
                query,product_metric,user_question
            )

        else:

            business_valid, checks = validate_by_intent(
                query,
                intent
            )

        # 4.3 Requested filter validation
        filter_valid, filter_checks = validate_requested_filters(
            query,
            user_question
        )

        # 4.4 Collect failed business rules
        failed_checks = [
            name
            for name, passed in checks.items()
            if not passed
        ]

        failed_checks += [
            name
            for name, passed in filter_checks.items()
            if not passed
        ]

        # 4.5 Check AST validation
        if not syntax_valid:
            failed_checks.append(syntax_message)

        # 4.6 Check order-status ranking
        ranking_valid = True

        if intent == "order_status_counts":

            ranking_valid, ranking_message = (
                validate_order_status_ranking(query)
            )

            if not ranking_valid:

                failed_checks.append("Order status ranking")

                print(
                    "Ranking validation failed:",
                    ranking_message
                )

        # 5. Approve SQL only when every check passes
        if (
            syntax_valid
            and business_valid
            and filter_valid
            and ranking_valid
        ):

            print("SQL validation successful!")

            return {
                "status": "validated",
                "intent": intent,
                "product_metric": product_metric,
                "user_question": user_question,
                "sql": query,
                "repair_attempts": attempt
            }

        if intent == "delivery_performance":

            print("\n========== DELIVERY DEBUG ==========")
            print("Generated SQL:\n", query)
            print("Business checks:", checks)
            print("Filter checks:", filter_checks)
            print("Failed checks:", failed_checks)
            print("====================================")

        # 6. Validation failed
        print("Validation failed:", failed_checks)

        if attempt == max_repairs:
            break

        # 7. Ask Qwen to repair SQL
        print("Repairing SQL...")

        repair_response = repair_sql_with_llm(
            query,
            failed_checks,
            user_question
        )

        try:
            repair_data = json.loads(repair_response)

        except json.JSONDecodeError:
            return {
                "status": "rejected",
                "reason": "Invalid repair response."
            }

        if repair_data.get("status") != "ready":
            return {
                "status": "rejected",
                "reason": "SQL repair unsuccessful."
            }

        query = repair_data.get("sql")

        if not isinstance(query, str) or not query.strip():
            return {
                "status": "rejected",
                "reason": "Empty repaired SQL."
            }

    # 8. Maximum repair attempts reached
    return {
        "status": "rejected",
        "reason": "Maximum repair attempts reached."
    }


def ask_clarifysql(user_question, max_repairs=2):

    # Generate and validate SQL
    validation_result = run_clarifysql(
        user_question,
        max_repairs
    )

    if validation_result.get("status") != "validated":
        return validation_result

    # Execute with filter validation
    results = execute_checked_query(
        validation_result,
        user_question
    )

    if results is None:
        return {
            "status": "execution_failed",
            "message": "SQL execution was unsuccessful."
        }

    return {
        "status": "success",
        "intent": validation_result["intent"],
        "product_metric": validation_result.get("product_metric"),
        "sql": validation_result["sql"],
        "repair_attempts": validation_result["repair_attempts"],
        "results": results
    }


def check_user_question(question):

    # First, check ambiguity
    ambiguity = detect_ambiguity(question)

    if ambiguity["is_ambiguous"]:

        return {
            "status": "clarification_needed",
            "type": ambiguity["type"],
            "question": ambiguity["clarification"]
        }

    # Then, detect query intent
    intent = detect_query_intent(question)

    if intent == "unsupported":

        return {
            "status": "unsupported",
            "message": "This question type is not supported yet."
        }

    return {
        "status": "ready",
        "intent": intent
    }


def process_clarification_turn(
    original_question,
    clarified_question=None,
    conversation_history=None,
    pending_ambiguity_type=None,
    pending_question=None,
    answer=None
):

    if conversation_history is None:
        conversation_history = []

    else:
        conversation_history = list(conversation_history)

    if clarified_question is None:
        clarified_question = original_question

    # 1. Validate the user's clarification answer
    if pending_ambiguity_type is not None:

        if not isinstance(answer, str) or not answer.strip():

            return {
                "status": "clarification_needed",
                "question": pending_question,
                "ambiguity_type": pending_ambiguity_type,
                "message": "Please provide an answer.",
                "original_question": original_question,
                "clarified_question": clarified_question,
                "conversation_history": conversation_history
            }

        answer = answer.strip()

        # LLM-generated clarification accepts any non-empty answer.
        if pending_ambiguity_type == "llm_clarification":
            answer_valid = True

        else:
            answer_valid = validate_clarification(
                pending_ambiguity_type,
                answer
            )

        if not answer_valid:

            return {
                "status": "clarification_needed",
                "question": pending_question,
                "ambiguity_type": pending_ambiguity_type,
                "message": "Please provide a clearer answer.",
                "original_question": original_question,
                "clarified_question": clarified_question,
                "conversation_history": conversation_history
            }

        # Save accepted clarification
        conversation_history.append({
            "type": pending_ambiguity_type,
            "answer": answer
        })

        # Update the complete question
        clarified_question += (
            "\nUser clarification: " + answer
        )

    # 2. Check whether more clarification is needed
    check = check_user_question(clarified_question)

    if check["status"] == "unsupported":

        return {
            "status": "unsupported",
            "message": check.get("message"),
            "conversation_history": conversation_history
        }

    if check["status"] == "clarification_needed":

        return {
            "status": "clarification_needed",
            "question": check["question"],
            "ambiguity_type": check["type"],
            "message": None,
            "original_question": original_question,
            "clarified_question": clarified_question,
            "conversation_history": conversation_history
        }

    # 3. All clarifications completed: generate and execute SQL
    print("All clarifications completed!")

    result = ask_clarifysql(clarified_question)

    if not isinstance(result, dict):
        return {
            "status": "error",
            "message": "Unexpected backend response."
        }

    # Handle any additional clarification requested by the LLM
    if result.get("status") == "clarification_needed":

        next_question = (
            result.get("question")
            or result.get("clarification_question")
        )

        if next_question:

            return {
                "status": "clarification_needed",
                "question": next_question,
                "ambiguity_type": "llm_clarification",
                "message": None,
                "original_question": original_question,
                "clarified_question": clarified_question,
                "conversation_history": conversation_history
            }

    result["conversation_history"] = conversation_history

    return result



def get_supported_intents() -> list[str]:
    """Return intent names supported by the current ClarifySQL rules."""
    return sorted({
        "repeat_customers",
        "payment_analysis",
        "category_review_analysis",
        "delivery_performance",
        "monthly_order_analysis",
        "monthly_sales_analysis",
        "customer_geography",
        "order_status_counts",
        "seller_sales",
        "category_sales",
        "top_products",
    })

