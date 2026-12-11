

from __future__ import annotations

import pandas as pd
import streamlit as st

import os

# Load Streamlit Cloud secrets before importing the backend.
try:
    for key in (
        "LLM_PROVIDER",
        "GROQ_API_KEY",
        "GROQ_MODEL",
        "OLLAMA_MODEL",
        "READONLY_DB_USER",
        "READONLY_DB_PASSWORD",
        "DB_HOST",
        "DB_PORT",
        "DB_NAME",
    ):
        if key in st.secrets:
            os.environ[key] = str(st.secrets[key])
except Exception:
    # Local development uses the project's .env file.
    pass

st.set_page_config(
    page_title="ClarifySQL",
    page_icon="🧠",
    layout="wide",
)

try:
    from app.agents.clarifysql_agent import (
        LLM_PROVIDER,
        GROQ_MODEL,
        OLLAMA_MODEL,
        process_clarification_turn,
    )
    from app.database.connection import check_database_connection
    from app.utils.formatting import get_chart_configuration
except Exception as error:
    st.title("ClarifySQL")
    st.error(
        "ClarifySQL could not load its backend. "
        "Check the .env settings and install the required packages."
    )
    st.exception(error)
    st.stop()


st.markdown(
    """
    <style>
    .block-container {padding-top: 2rem; padding-bottom: 2rem;}
    [data-testid="stChatMessage"] {border-radius: 12px;}
    </style>
    """,
    unsafe_allow_html=True,
)

st.title("🧠 ClarifySQL")
st.caption(
    "Ask questions about your e-commerce database in plain English. "
    "ClarifySQL will clarify your request, generate SQL, validate it, "
    "and return the results."
)

with st.sidebar:
    st.header("System status")

    database_ok, database_message = check_database_connection()
    if database_ok:
        st.success(database_message)
    else:
        st.error("Database connection issue")
        st.caption(database_message)

    if LLM_PROVIDER == "groq":
        st.info(f"Cloud LLM: `{GROQ_MODEL}`")
    else:
        st.info(f"Local LLM: `{OLLAMA_MODEL}`")
    st.caption("SQL execution uses the configured read-only PostgreSQL role.")

    if st.button("Clear conversation", use_container_width=True):
        st.session_state.messages = []
        st.session_state.pending_clarification = None
        st.rerun()

    st.divider()
    st.caption("ClarifySQL · Text-to-SQL with an intelligent clarification agent")


if "messages" not in st.session_state:
    st.session_state.messages = []

if "pending_clarification" not in st.session_state:
    st.session_state.pending_clarification = None


def render_result(result: dict) -> None:
    """Render a backend response inside an assistant chat message."""
    status = result.get("status")

    if status == "success":
        st.success("Query executed successfully.")

        meta_col1, meta_col2 = st.columns(2)
        meta_col1.metric("Detected intent", result.get("intent", "—"))
        meta_col2.metric(
            "SQL repair attempts",
            result.get("repair_attempts", 0),
        )

        with st.expander("View generated SQL", expanded=True):
            st.code(result.get("sql", ""), language="sql")

        dataframe = result.get("results")

        if isinstance(dataframe, pd.DataFrame):
            st.markdown("**Query results**")
            st.dataframe(
                dataframe,
                use_container_width=True,
                hide_index=True,
            )

            chart_config = get_chart_configuration(dataframe)
            if chart_config:
                x_column, y_column = chart_config
                with st.expander("View chart"):
                    chart_data = dataframe[[x_column, y_column]].copy()
                    chart_data = chart_data.set_index(x_column)
                    st.bar_chart(chart_data, use_container_width=True)

            st.caption(f"{len(dataframe):,} rows returned.")

    elif status == "unsupported":
        st.warning(
            result.get("message")
            or "This question type is not supported yet."
        )

    elif status == "rejected":
        st.error(
            "SQL was not approved. "
            + str(result.get("reason", "Validation or repair failed."))
        )

    elif status == "execution_failed":
        st.error(
            result.get("message")
            or "The query could not be executed."
        )

    elif status == "clarification_needed":
        st.info(result.get("question") or result.get("clarification_question"))

    else:
        st.error(
            result.get("message")
            or result.get("reason")
            or f"Request ended with status: {status}"
        )


# Display previous messages.
for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        kind = message.get("kind", "text")

        if kind == "result":
            render_result(message["result"])
        else:
            st.markdown(message.get("content", ""))


pending = st.session_state.pending_clarification
if pending:
    placeholder = "Type your answer to the clarification..."
else:
    placeholder = "Ask a question, e.g. Which payment methods generated the highest value?"

user_input = st.chat_input(placeholder)

if user_input:
    st.session_state.messages.append({
        "role": "user",
        "kind": "text",
        "content": user_input,
    })

    try:
        pending = st.session_state.pending_clarification

        if pending:
            response = process_clarification_turn(
                original_question=pending["original_question"],
                clarified_question=pending["clarified_question"],
                conversation_history=pending.get("conversation_history", []),
                pending_ambiguity_type=pending["ambiguity_type"],
                pending_question=pending["question"],
                answer=user_input,
            )
        else:
            response = process_clarification_turn(
                original_question=user_input,
            )

    except Exception as error:
        response = {
            "status": "error",
            "message": str(error),
        }

    if response.get("status") == "clarification_needed":
        st.session_state.pending_clarification = response

        assistant_text = response.get("question") or "Please clarify your request."
        if response.get("message"):
            assistant_text = response["message"] + "\n\n" + assistant_text

        st.session_state.messages.append({
            "role": "assistant",
            "kind": "text",
            "content": assistant_text,
        })

    else:
        st.session_state.pending_clarification = None
        st.session_state.messages.append({
            "role": "assistant",
            "kind": "result",
            "result": response,
        })

    st.rerun()
