import uuid
from datetime import datetime, timedelta, UTC


from app.domains.chat.services.projects import build_project_context, excerpt, list_project_memories
from app.models import Conversation, Message
from tests.chat.test_projects import project, chat


def test_query_excerpt_finds_relevant_text_in_one_long_line():
    content = 'unrelated ' * 4000 + 'margin treatment: keep transaction prices. END_DECISION'
    result = excerpt(content, 'margin treatment', limit=300)
    assert 'keep transaction prices' in result and 'END_DECISION' in result
    assert len(result) <= 304


async def test_relevance_beats_many_recent_single_keyword_answers_and_keeps_tail(
    client, auth_headers, session_factory,
):
    p = await project(client, auth_headers)
    older = await chat(client, auth_headers, p['id'])
    active = await chat(client, auth_headers, p['id'])
    async with session_factory() as db:
        db.add(Message(
            conversation_id=uuid.UUID(older['id']), role='assistant', status='success',
            content='unrelated ' * 3000 + 'margin treatment AGREED: keep prices',
            created_at=datetime.now(UTC)-timedelta(days=5),
        ))
        db.add_all([Message(
            conversation_id=uuid.UUID(older['id']), role='assistant', status='success',
            content='margin ' * 500 + f'noise {i}',
        ) for i in range(80)])
        await db.commit()
        from app.models import ConversationFolder
        proj = await db.get(ConversationFolder, uuid.UUID(p['id']))
        memories = await list_project_memories(db, proj, query='margin treatment', limit=8)
        assert 'AGREED: keep prices' in memories[0].content
        context = await build_project_context(db, await db.get(Conversation, uuid.UUID(active['id'])), 'margin treatment')
        assert 'AGREED: keep prices' in context.context
