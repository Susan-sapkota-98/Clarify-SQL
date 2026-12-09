
import pytest
from unittest.mock import patch

from app.agents.clarifysql_agent import process_clarification_turn


def test_empty_clarification_answer():
    result = process_clarification_turn(
        original_question="Which are the best products?",
        pending_ambiguity_type="metric",
        pending_question="Do you mean order items or distinct orders?",
        answer=" "
    )

    assert result["status"] == "clarification_needed"
    assert result["message"] == "Please provide an answer."
    assert result["ambiguity_type"] == "metric"


def test_invalid_clarification_answer():
    result = process_clarification_turn(
        original_question="Which are the best products?",
        pending_ambiguity_type="metric",
        pending_question="Do you mean order items or distinct orders?",
        answer="something"
    )

    assert result["status"] == "clarification_needed"
    assert result["message"] == "Please provide a clearer answer."


def test_valid_answer_requests_another_clarification():
    with patch(
        "app.agents.clarifysql_agent.check_user_question"
    ) as mock_check:

        mock_check.return_value = {
            "status": "clarification_needed",
            "question": "Which time period?",
            "type": "time_period"
        }

        result = process_clarification_turn(
            original_question="Which are the best products?",
            pending_ambiguity_type="metric",
            pending_question="Which metric?",
            answer="order items"
        )

    assert result["status"] == "clarification_needed"
    assert result["question"] == "Which time period?"
    assert "User clarification: order items" in result["clarified_question"]
    assert result["conversation_history"] == [
        {"type": "metric", "answer": "order items"}
    ]


def test_successful_clarification_executes_sql():
    with patch(
        "app.agents.clarifysql_agent.check_user_question"
    ) as mock_check, patch(
        "app.agents.clarifysql_agent.ask_clarifysql"
    ) as mock_ask:

        mock_check.return_value = {"status": "ready"}

        mock_ask.return_value = {
            "status": "success",
            "sql": "SELECT 1",
            "results": []
        }

        result = process_clarification_turn(
            original_question="Show payment analysis"
        )

    assert result["status"] == "success"
    assert result["conversation_history"] == []
    mock_ask.assert_called_once()


def test_llm_can_request_additional_clarification():
    with patch(
        "app.agents.clarifysql_agent.check_user_question"
    ) as mock_check, patch(
        "app.agents.clarifysql_agent.ask_clarifysql"
    ) as mock_ask:

        mock_check.return_value = {"status": "ready"}

        mock_ask.return_value = {
            "status": "clarification_needed",
            "question": "Could you specify the metric?"
        }

        result = process_clarification_turn(
            original_question="Show payment analysis"
        )

    assert result["status"] == "clarification_needed"
    assert result["ambiguity_type"] == "llm_clarification"
    assert result["question"] == "Could you specify the metric?"




def test_multiple_clarification_turns_preserve_history():
    with patch(
        "app.agents.clarifysql_agent.check_user_question"
    ) as mock_check, patch(
        "app.agents.clarifysql_agent.ask_clarifysql"
    ) as mock_ask:

        mock_check.side_effect = [
            {
                "status": "clarification_needed",
                "question": "Which time period?",
                "type": "time_period"
            },
            {
                "status": "ready"
            }
        ]

        mock_ask.return_value = {
            "status": "clarification_needed",
            "question": "Which region should I consider?"
        }

        # First clarification
        first_result = process_clarification_turn(
            original_question="Show monthly sales",
            pending_ambiguity_type="metric",
            pending_question="Which metric?",
            answer="revenue"
        )

        # Second clarification
        second_result = process_clarification_turn(
            original_question=first_result["original_question"],
            clarified_question=first_result["clarified_question"],
            conversation_history=first_result["conversation_history"],
            pending_ambiguity_type="llm_clarification",
            pending_question=first_result["question"],
            answer="last 12 months"
        )

    assert second_result["status"] == "clarification_needed"
    assert len(second_result["conversation_history"]) == 2

    assert second_result["conversation_history"][0]["answer"] == "revenue"
    assert second_result["conversation_history"][1]["answer"] == "last 12 months"

    assert "revenue" in second_result["clarified_question"]
    assert "last 12 months" in second_result["clarified_question"]

    mock_ask.assert_called_once()
