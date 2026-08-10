"""pending_question must round-trip through MessageOut, same as workflow_runs/chart_data."""
import uuid
from datetime import UTC, datetime


def test_message_out_carries_pending_question():
    from app.domains.chat.schemas import MessageOut

    out = MessageOut(
        id=uuid.uuid4(),
        role="assistant",
        content="Which office?",
        agent_id="hr",
        citations=None,
        pending_question={
            "node_id": "ask_office", "question": "Which office?",
            "answer_type": "text", "options": None, "answer": None, "answered_at": None,
        },
        created_at=datetime.now(UTC),
    )
    assert out.pending_question["question"] == "Which office?"
    assert out.pending_question["answer"] is None


def test_message_out_pending_question_defaults_to_none():
    from app.domains.chat.schemas import MessageOut

    out = MessageOut(
        id=uuid.uuid4(), role="user", content="hi", agent_id=None, citations=None,
        created_at=datetime.now(UTC),
    )
    assert out.pending_question is None
