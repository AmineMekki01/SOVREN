import pytest


@pytest.mark.asyncio
async def test_paused_run_round_trips_variables_and_skipped_nodes(session_factory):
    from app.models import AgentSettings, AgentWorkflow, Conversation, Message, User, WorkflowPausedRun

    async with session_factory() as session:
        session.add(AgentSettings(slug="wf-pause-agent", name="Agent", agent_type="standard"))
        user = User(email="pause-user@example.com", password_hash="x")
        session.add(user)
        await session.commit()
        await session.refresh(user)

        workflow = AgentWorkflow(owner_agent_slug="wf-pause-agent", slug="main")
        session.add(workflow)
        conversation = Conversation(user_id=user.id, entry_agent="wf-pause-agent", title="t")
        session.add(conversation)
        await session.commit()
        await session.refresh(workflow)
        await session.refresh(conversation)

        message = Message(
            conversation_id=conversation.id, role="assistant", content="Which office?",
            pending_question={
                "node_id": "ask_shipping_office", "question": "Which office?",
                "answer_type": "options", "options": ["Paris", "Berlin"],
                "answer": None, "answered_at": None,
            },
        )
        session.add(message)
        await session.commit()
        await session.refresh(message)

        paused = WorkflowPausedRun(
            conversation_id=conversation.id,
            agent_workflow_id=workflow.id,
            message_id=message.id,
            paused_at_node_id="ask_shipping_office",
            variables={"input": {}, "fetch_employee": {"output": "ok"}},
            skipped_node_ids=["ship_return_box"],
        )
        session.add(paused)
        await session.commit()
        await session.refresh(paused)

        assert paused.variables["fetch_employee"]["output"] == "ok"
        assert paused.skipped_node_ids == ["ship_return_box"]
        assert message.pending_question["answer"] is None


@pytest.mark.asyncio
async def test_only_one_paused_run_per_conversation(session_factory):
    from sqlalchemy.exc import IntegrityError

    from app.models import AgentSettings, AgentWorkflow, Conversation, Message, User, WorkflowPausedRun

    async with session_factory() as session:
        session.add(AgentSettings(slug="wf-pause-agent-2", name="Agent", agent_type="standard"))
        user = User(email="pause-user-2@example.com", password_hash="x")
        session.add(user)
        await session.commit()
        await session.refresh(user)

        workflow = AgentWorkflow(owner_agent_slug="wf-pause-agent-2", slug="main")
        session.add(workflow)
        conversation = Conversation(user_id=user.id, entry_agent="wf-pause-agent-2", title="t")
        session.add(conversation)
        await session.commit()
        await session.refresh(workflow)
        await session.refresh(conversation)

        message_a = Message(conversation_id=conversation.id, role="assistant", content="Q1")
        message_b = Message(conversation_id=conversation.id, role="assistant", content="Q2")
        session.add_all([message_a, message_b])
        await session.commit()
        await session.refresh(message_a)
        await session.refresh(message_b)

        session.add(WorkflowPausedRun(
            conversation_id=conversation.id, agent_workflow_id=workflow.id, message_id=message_a.id,
            paused_at_node_id="ask_a", variables={}, skipped_node_ids=[],
        ))
        await session.commit()

        session.add(WorkflowPausedRun(
            conversation_id=conversation.id, agent_workflow_id=workflow.id, message_id=message_b.id,
            paused_at_node_id="ask_b", variables={}, skipped_node_ids=[],
        ))
        with pytest.raises(IntegrityError):
            await session.commit()
