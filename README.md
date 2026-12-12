# ClarifySQL 🧠

**ClarifySQL is a Text-to-SQL application that lets users query a database using natural language.**

The idea behind this project is simple: users should not need to know SQL to get information from a database.

However, not every question is clear enough to generate SQL directly. ClarifySQL handles this by identifying ambiguous questions, asking for clarification when needed, generating SQL, validating the query, and executing it against a PostgreSQL database.

## Live Demo

Try the deployed application:

**[Open ClarifySQL](https://clarify-sql-c5kaymud4kopblh6q4pgam.streamlit.app/)**

## Key Features

- **Natural Language to SQL:** Ask questions in English and get results from the database.
- **Clarification Agent:** Ask follow-up questions when the user's request is ambiguous.
- **Intent Detection:** Identify the type of analysis requested.
- **Schema Selection:** Provide relevant database schema information to the LLM.
- **SQL Generation:** Generate PostgreSQL queries using an LLM.
- **SQL Validation:** Check tables, columns, JOIN relationships, filters, and business rules.
- **SQL Repair:** Attempt to fix queries that fail validation.
- **Read-Only Execution:** Execute approved queries through a read-only PostgreSQL connection.
- **Data Visualization:** Display query results using tables, metrics, and charts.

## How It Works

The application follows a sequence of steps before executing a query.

```mermaid
flowchart TD
    A["User Question"] --> B["Clarification Handling"]
    B --> C{"Clarification Needed?"}
    C -->|Yes| D["Ask Follow-up Question"]
    D --> E["Process User Answer"]
    E --> B
    C -->|No| F["Intent Detection"]
    F --> G["Intent-Aware Schema Selection"]
    G --> H["LLM Provider: Groq or Ollama"]
    H --> I["SQL Generation"]
    I --> J["SQL Validation"]
    J --> K{"Validation Passed?"}
    K -->|No| L["SQL Repair"]
    L --> J
    K -->|Yes| M["Read-Only PostgreSQL Execution"]
    M --> N["Display Results and Charts"]
```

The validation step is important because a query can be syntactically correct but still contain incorrect JOIN relationships, missing filters, or violations of business rules.

## Supported Query Categories

ClarifySQL currently supports 11 predefined query intents.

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

| Component                  | Technology           |
| -------------------------- | -------------------- |
| Programming Language       | Python               |
| Frontend                   | Streamlit            |
| Cloud LLM                  | Groq                 |
| Cloud Model                | `openai/gpt-oss-20b` |
| Local LLM                  | Ollama               |
| Local Model                | `qwen2.5:3b`         |
| Database                   | PostgreSQL           |
| Cloud Database             | Neon PostgreSQL      |
| Database Connectivity      | SQLAlchemy, Psycopg  |
| SQL Parsing and Validation | SQLGlot              |
| Data Processing            | Pandas               |
| Testing                    | Pytest               |

ClarifySQL supports both Groq and Ollama. The provider can be selected through the `LLM_PROVIDER` environment variable.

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
│
├── scripts/
│   ├── evaluate_live.py
│   └── evaluate_reference_results.py
│
├── tests/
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

The dataset contains information about customers, orders, products, payments, reviews, sellers, and product categories.

The application uses eight database tables:

- `customers`
- `orders`
- `order_items`
- `payments`
- `reviews`
- `products`
- `sellers`
- `product_categories`

The raw dataset files are stored in `data/raw/` and excluded from Git using `.gitignore`.

## Getting Started

### 1. Clone the Repository

```bash
git clone https://github.com/Susan-sapkota-98/Clarify-SQL.git
cd Clarify-SQL
```

### 2. Create a Virtual Environment

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install Dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure Environment Variables

Create a local environment file:

```bash
cp .env.example .env
```

Update the database credentials in `.env`:

```env
DB_HOST=localhost
DB_PORT=5432
DB_NAME=clarify_sql
READONLY_DB_USER=your_readonly_username
READONLY_DB_PASSWORD=your_readonly_password
```

Choose an LLM provider.

**Option A: Ollama (Local)**

```env
LLM_PROVIDER=ollama
OLLAMA_MODEL=qwen2.5:3b
```

Install and download the model:

```bash
ollama pull qwen2.5:3b
```

Make sure the Ollama service is running before starting the application.

**Option B: Groq (Cloud)**

```env
LLM_PROVIDER=groq
GROQ_API_KEY=your_groq_api_key
GROQ_MODEL=openai/gpt-oss-20b
```

You need a valid Groq API key to use this option.

### 5. Configure PostgreSQL

Make sure PostgreSQL is running and the configured read-only database user has access to the required eight tables.

The application expects the Olist dataset with the schema used by this project.

### 6. Run the Application

From the project root:

```bash
python -m streamlit run streamlit_app.py
```

Open the local URL displayed by Streamlit, usually:

```text
http://localhost:8501
```

**Note:** For the deployed application, Streamlit Community Cloud secrets are used for configuration, Groq provides the LLM, and Neon provides the PostgreSQL database.

Never commit `.env` or expose database credentials and API keys in source code.

## Example Questions

Here are some questions you can try:

- Show the number of orders for each order status.
- Which payment methods generated the highest payment value?
- Which customers placed multiple orders?
- Which product categories have the highest average review scores?
- Which customer states have the longest average delivery times?
- Show monthly sales for delivered orders only.
- Which sellers generated the highest revenue?
- Which are the best products?

Some questions require additional information. For example, when asking about the best products, the application can ask whether to rank them by order-item records or distinct orders.

## SQL Validation and Safety

Generated SQL goes through several validation steps before execution.

1. SQL parsing and AST validation using SQLGlot.
2. Validation of allowed database tables and columns.
3. JOIN relationship validation using database foreign-key relationships.
4. CTE-aware JOIN validation.
5. Requested filter validation.
6. Business-rule validation.
7. SQL repair and revalidation when validation fails.

The application uses a read-only PostgreSQL connection and checks the transaction's read-only status before executing queries.

## Evaluation

ClarifySQL has three evaluation layers.

### 1. Automated Tests

Run the test suite:

```bash
python -m pytest tests/ -v
```

Latest recorded result:

**72 tests passed.**

The tests cover:

- Intent detection
- Clarification workflows
- SQL safety
- JOIN validation
- Filter validation
- Business rules
- Semantic contracts

### 2. Live LLM and Database Evaluation

Run:

```bash
python -m scripts.evaluate_live
```

This evaluation runs 12 predefined questions using the actual LLM and PostgreSQL database.

Latest recorded results:

| Metric                 |        Result |
| ---------------------- | ------------: |
| Test scenarios         |            12 |
| Successful executions  |            12 |
| Failed executions      |             0 |
| Execution success rate |          100% |
| Intent accuracy        |          100% |
| Repair rate            |            0% |
| Average latency        | 13.65 seconds |

All 12 questions were executed successfully, and none required SQL repair in this evaluation run.

Results are saved to:

`reports/live_integration_results.csv`

### 3. Reference-Result Evaluation

Run:

```bash
python -m scripts.evaluate_reference_results
```

This evaluation compares ClarifySQL's query results with results produced by independently written reference SQL queries.

Latest recorded results:

| Metric                        | Result |
| ----------------------------- | -----: |
| Reference scenarios           |      8 |
| Successful backend executions |      8 |
| Reference-result matches      |      8 |
| Reference-result match rate   |   100% |
| Intent accuracy               |   100% |
| Cases requiring repair        |      0 |

Results are saved to:

`reports/reference_result_evaluation.csv`

**Evaluation note:** These results are based on the current test scenarios and database. They do not guarantee correctness for every possible natural-language question. Latency can also vary depending on the LLM provider, network, hardware, and database performance.

## Current Limitations

- The system currently supports 11 predefined query intents.
- Query generation and interpretation depend on LLM output.
- The evaluation dataset is still relatively small.
- Business rules and schema information are designed around the Olist dataset.
- Performance depends on the selected LLM provider and database connection.
- Generalization to other database schemas has not yet been evaluated.

## Future Work

There are several areas I would like to explore further:

- Expand the evaluation dataset with more diverse natural-language questions.
- Compare ClarifySQL with direct LLM-to-SQL generation.
- Study how clarification affects query-generation accuracy.
- Perform an ablation study of the clarification, validation, and SQL repair components.
- Evaluate performance on more complex queries and different database schemas.
- Improve query-generation latency and reliability.

These experiments will help evaluate how much each component contributes to the overall system.

## Author

**Susan Sapkota**

GitHub: [Susan-sapkota-98](https://github.com/Susan-sapkota-98)

---

_ClarifySQL — Making database querying easier through natural language and clarification._
