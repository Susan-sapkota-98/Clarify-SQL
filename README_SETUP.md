# ClarifySQL Streamlit Application

This package adds a Streamlit interface around the backend functions in
`notebooks/03_clarification_design.ipynb`.

## Files included

- `app.py` — Streamlit chat interface.
- `app/agents/clarifysql_agent.py` — intent detection, clarification,
  SQL prompt generation, Qwen/Ollama calls, SQL validation, repair,
  and read-only execution.
- `app/database/connection.py` — read-only PostgreSQL connection and
  live database schema/foreign-key metadata.
- `app/utils/formatting.py` — result-chart helper.
- `requirements.txt` — application dependencies.
- `.env.example` — environment-variable template (contains placeholders only).

## Setup in the existing ClarifySQL project

1. Extract this ZIP into the existing `ClarifySQL` project root.
   Merge the `app/` folder with the existing `app/` folder.
   Do not delete your notebooks, data, tests, or existing `.env` file.

2. Open a terminal in the `ClarifySQL` project root.

3. Install dependencies in the same Python environment where Streamlit
   was checked successfully:

   `/home/susan/miniconda3/bin/python -m pip install -r requirements.txt`

4. Open the existing root `.env` file. Keep its current settings.
   Ensure it contains these application settings:

   - `DB_HOST`
   - `DB_PORT`
   - `DB_NAME`
   - `READONLY_DB_USER`
   - `READONLY_DB_PASSWORD`

   The app uses the read-only database credentials only. Do not put a
   database password in source code or upload `.env` to GitHub.

5. Make sure PostgreSQL is running and the configured read-only role can
   access the eight public tables used by ClarifySQL.

6. Make sure Ollama is running and the model `qwen2.5:3b` is available.
   Check with `ollama list`. If it is not listed, download it with:

   `ollama pull qwen2.5:3b`

7. Start the application from the project root:

   `/home/susan/miniconda3/bin/python -m streamlit run app.py`

8. Streamlit will print a local URL in the terminal. Open that URL in
   your browser.

## Important

- The original notebooks are not modified by this package.
- The application connects using the configured read-only PostgreSQL role.
- SQL is checked before execution and a 10-second statement timeout is set.
- The app is a first integrated frontend around the existing notebook
  workflow. Run the end-to-end checks before publishing or deploying it.
