"""chart_data must round-trip through the model."""
import pytest
from sqlalchemy import select

from app.models import Conversation, Message
from app.models.user import User

pytestmark = pytest.mark.asyncio


async def test_message_chart_data_roundtrip(session_factory):
    async with session_factory() as session:
        user = await session.scalar(select(User).where(User.email == "tester@example.com"))
        if user is None:
            from app.core.security import hash_password
            user = User(email="tester@example.com", password_hash=hash_password("password123"))
            session.add(user)
            await session.commit()
            await session.refresh(user)

        convo = Conversation(user_id=user.id, title="Test Convo")
        session.add(convo)
        await session.commit()
        await session.refresh(convo)

        msg = Message(
            conversation_id=convo.id,
            role="assistant",
            content="Revenue is up.",
            chart_data={"revenue": {"data": [], "layout": {}}},
        )
        session.add(msg)
        await session.commit()
        await session.refresh(msg)
        assert msg.chart_data == {"revenue": {"data": [], "layout": {}}}
