# ClarifySQL 🧠

**An AI-powered Text-to-SQL system with an intelligent clarification agent, SQL validation, and safe query execution.**

ClarifySQL allows users to query an e-commerce database using natural language. Instead of directly converting every question into SQL, it identifies ambiguity, asks clarification questions when necessary, generates SQL using a local Large Language Model (LLM), validates the generated query, and executes approved queries against PostgreSQL.

## Key Features

- **Natural Language to SQL:** Convert English questions into PostgreSQL queries.
- **Intelligent Clarification:** Detect ambiguous questions and ask users for missing information before generating SQL.
- **Intent Detection:** Identify the type of analysis requested.
- **Intent-Aware Schema Selection:** Provide the LLM with relevant database schema information.
- **LLM-Based SQL Generation:** Generate SQL using Ollama and Qwen2.5.
- **SQL Repair:** Attempt to correct SQL when validation fails.
- **Multi-Layer SQL Validation:** Validate SQL structure, tables, columns, joins, filters, and business rules.
- **Read-Only Execution:** Execute approved queries using a read-only PostgreSQL connection.
- **Interactive Interface:** Display generated SQL, query results, metrics, and charts through Streamlit.

## Architecture

```mermaid
flowchart TD
    A["User Question"] --> B["Ambiguity Detection"]
    B --> C{"Clarification Needed?"}
    C -->|Yes| D["Ask Clarification"]
    D --> E["Validate User Answer"]
    E --> B
    C -->|No| F["Intent Detection"]
    F --> G["Intent-Aware Schema Selection"]
    G --> H["Qwen2.5 via Ollama"]
    H --> I["SQL Generation"]
    I --> J["SQL Validation"]
    J --> K{"Validation Passed?"}
    K -->|No| L["SQL Repair"]
    L --> J
    K -->|Yes| M["Read-Only PostgreSQL Execution"]
    M --> N["Results and Charts"]
```

## Supported Query Categories

ClarifySQL currently supports 11 query intents:

| Intent                     | Description                                   |
| -------------------------- | --------------------------------------------- |
| `repeat_customers`         | Identify customers who placed multiple orders |
| `payment_analysis`         | Analyze payment values by payment method      |
| `category_review_analysis` | Analyze product category review scores        |
| `delivery_performance`     | Compare average delivery times                |
| `monthly_order_analysis`   | Analyze monthly order trends                  |
| `monthly_sales_analysis`   | Analyze monthly sales                         |
| `customer_geography`       | Analyze customers by geographic location      |
| `order_status_counts`      | Count orders by status                        |
| `seller_sales`             | Analyze seller revenue                        |
| `category_sales`           | Analyze product category sales                |
| `top_products`             | Rank products using selected metrics          |

## Technology Stack

- **Programming Language:** Python
- **Frontend:** Streamlit
- **LLM:** Qwen2.5:3B
- **LLM Runtime:** Ollama
- **Database:** PostgreSQL
- **Database Connectivity:** SQLAlchemy, Psycopg
- **SQL Parsing and Validation:** SQLGlot
- **Data Processing:** Pandas
- **Testing:** Pytest

## Project Structure

```text
ClarifySQL/
│
├── app/
│   ├── agents/
│   │   └── clarifysql_agent.py
│   │
│   ├── database/
│   │   └── connection.py
│   │
│   └── utils/
│       └── formatting.py
│
├── data/
│   └── raw/
│
├── notebooks/
│   ├── 01_data_understabding.ipynb
│   ├── 02_database_connection.ipynb
│   └── 03_clarification_design.ipynb
│
├── scripts/
│   ├── evaluate_live.py
│   └── evaluate_reference_results.py
│
├── tests/
│   ├── test_business_rule_validation.py
│   ├── test_clarification_workflow.py
│   ├── test_filter_validation.py
│   ├── test_intent_detection.py
│   ├── test_join_validation.py
│   ├── test_semantic_contracts.py
│   └── test_sql_safety.py
│
├── reports/
│   ├── live_integration_results.csv
│   └── reference_result_evaluation.csv
│
├── streamlit_app.py
├── requirements.txt
├── .env.example
└── README.md
```

## Dataset

This project uses the **Brazilian E-Commerce Public Dataset by Olist**.

The dataset contains information about:

- Customers
- Orders
- Order items
- Payments
- Reviews
- Products
- Sellers
- Product categories
- Geographic information

The application uses eight database tables:

`customers`, `orders`, `order_items`, `payments`, `reviews`, `products`, `sellers`, and `product_categories`.

The raw dataset files are kept under `data/raw/` and excluded from Git using `.gitignore`.

## Getting Started

### 1. Clone the repository

```bash
git clone https://github.com/YOUR_USERNAME/ClarifySQL.git
cd ClarifySQL
```

Replace `YOUR_USERNAME` with your GitHub username.

### 2. Create and activate a virtual environment

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment variables

Create your local environment file:

```bash
cp .env.example .env
```

Update `.env` with your PostgreSQL read-only credentials:

```env
DB_HOST=localhost
DB_PORT=5432
DB_NAME=clarify_sql
READONLY_DB_USER=your_readonly_username
READONLY_DB_PASSWORD=your_readonly_password

OLLAMA_MODEL=qwen2.5:3b
```

**Important:** Never commit `.env` or expose database credentials in source code.

### 5. Configure PostgreSQL

Make sure PostgreSQL is running and the configured read-only user can access the eight required public tables.

The database must contain the Olist dataset with the expected schema.

ClarifySQL checks that its configured database connection is read-only before using it.

### 6. Install and start Ollama

Install Ollama from [ollama.com](https://ollama.com/).

Download the required model:

```bash
ollama pull qwen2.5:3b
```

Make sure the Ollama service is running before starting the application.

### 7. Run ClarifySQL

From the project root:

```bash
python -m streamlit run streamlit_app.py
```

Open the local URL displayed by Streamlit, usually:

```text
http://localhost:8501
```

## Example Questions

Try asking ClarifySQL:

- Show the number of orders for each order status.
- Which payment methods generated the highest payment value?
- Which customers placed multiple orders?
- Which product categories have the highest average review scores?
- Which customer states have the longest average delivery times?
- Show monthly sales for delivered orders only.
- Which sellers generated the highest revenue?
- Which are the best products?

For ambiguous questions, ClarifySQL can ask for additional information before generating SQL.

## SQL Validation and Safety

Generated SQL passes through multiple validation stages:

1. SQL AST validation using SQLGlot.
2. Table and column validation.
3. Join relationship validation.
4. SQL structure validation.
5. Requested filter validation.
6. Business-rule validation.
7. SQL repair and revalidation when applicable.

The application uses a configured read-only PostgreSQL connection and checks the transaction's read-only status.

The reference evaluation also applies a 10-second statement timeout to its reference queries.

## Evaluation

ClarifySQL includes three evaluation layers.

### 1. Automated Tests

Run the test suite:

```bash
PYTHONPATH=. pytest tests/ -v
```

The latest recorded test run completed with **72 passed**.

The test suite covers intent detection, clarification workflows, SQL safety, join validation, filter validation, business rules, and semantic contracts.

### 2. Live LLM and Database Evaluation

Run:

```bash
python -m scripts.evaluate_live
```

This evaluation runs 12 test scenarios using the actual LLM and PostgreSQL database.

It measures:

- Execution success rate
- Intent accuracy
- SQL repair rate
- Average query latency

Latest recorded results:

| Metric                 |        Result |
| ---------------------- | ------------: |
| Test scenarios         |            12 |
| Successful executions  |            12 |
| Execution success rate |          100% |
| Intent accuracy        |          100% |
| Repair rate            |           25% |
| Average latency        | 41.06 seconds |

Results are saved to `reports/live_integration_results.csv`.

### 3. Reference-Result Evaluation

Run:

```bash
python -m scripts.evaluate_reference_results
```

This evaluation compares ClarifySQL's generated query results against independently written reference SQL results.

Latest recorded results:

| Metric                        | Result |
| ----------------------------- | -----: |
| Reference scenarios           |      8 |
| Successful backend executions |      8 |
| Reference-result matches      |      8 |
| Reference-result match rate   |   100% |
| Intent accuracy               |   100% |
| Cases requiring repair        |      3 |

Results are saved to `reports/reference_result_evaluation.csv`.

**Evaluation note:** These are observed results from the current test scenarios and local environment. They do not establish correctness for every possible natural-language question. Latency can vary depending on hardware, model loading, and database performance.

## Current Limitations

- The system currently supports 11 predefined query intents.
- Query interpretation and SQL generation depend on LLM output.
- The current evaluation covers a limited set of scenarios and database-specific business rules.
- The application currently depends on a locally running Ollama service and PostgreSQL database.
- Cloud deployment and broader evaluation across different databases remain future work.

## Future Improvements

- Expand evaluation with more diverse natural-language questions.
- Evaluate clarification quality and ambiguity resolution systematically.
- Improve query-generation reliability and latency.
- Add broader database compatibility.
- Deploy a publicly accessible demonstration.

## Author

**Susan Sapkota** 

GitHub: https://github.com/Susan-sapkota-98

---

_ClarifySQL — Making database querying more accessible through natural language and intelligent clarification._
