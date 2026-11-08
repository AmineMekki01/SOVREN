import uuid

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import exists, select
from sqlalchemy.orm import selectinload

from app.api.deps import CurrentUser, DbSession
from app.domains.agents.services.analysis_activity import with_analysis_history
from app.models import Conversation, Message, User
from app.domains.chat.schemas import ConversationCreate, ProjectTransferRequest, ProjectMemorySetting, ConversationDetail, ConversationOut, MessageOut, MoveToFolderRequest, RenameConversationRequest

router = APIRouter(prefix="/conversations", tags=["conversations"])


async def get_owned_conversation(
    conversation_id: uuid.UUID, user_id: uuid.UUID, db
) -> Conversation:
    """
    Fetch a conversation and verify the requesting user owns it.
    
    Args:
        conversation_id: The conversation ID
        user_id: The user ID
        db: Database session
        
    Returns:
        Conversation object
        
    Raises:
        HTTPException: If conversation not found or not owned by user
    """
    conversation = await db.get(Conversation, conversation_id)
    if conversation is None or conversation.user_id != user_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found"
        )
    return conversation


@router.get("", response_model=list[ConversationOut])
async def list_conversations(
    user: CurrentUser,
    db: DbSession,
    folder_id: uuid.UUID | None = Query(None),
    project_id: uuid.UUID | None = Query(None),
    unfiled: bool = Query(False, description="Filter conversations with no folder"),
) -> list[ConversationOut]:
    """
    List all conversations for the current user.

    Optionally filter by folder_id, or pass unfiled=true to get conversations
    with no folder assigned.

    Args:
        user: The authenticated user
        db: Database session
        folder_id: Optional folder ID filter
        unfiled: If true, return only conversations with no folder

    Returns:
        List of ConversationOut objects
    """
    stmt = (
        select(Conversation)
        .where(Conversation.user_id == user.id, Conversation.channel == "chat")
        .order_by(Conversation.updated_at.desc())
    )
    if project_id is not None:
        stmt = stmt.where(Conversation.project_id == project_id)
    if unfiled:
        stmt = stmt.where(Conversation.folder_id.is_(None))
        if project_id is None:
            stmt = stmt.where(Conversation.project_id.is_(None))
    elif folder_id is not None:
        stmt = stmt.where(Conversation.folder_id == folder_id)
    result = await db.scalars(stmt)
    return [ConversationOut.model_validate(c) for c in result.all()]


@router.get("/search", response_model=list[ConversationOut])
async def search_conversations(
    q: str = Query("", max_length=500, description="Search query"),
    agent_slug: str | None = Query(
        None,
        min_length=1,
        max_length=50,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$",
        description="Only include conversations containing a response from this agent",
    ),
    user: CurrentUser = None,
    db: DbSession = None,
) -> list[ConversationOut]:
    """
    Search conversations by title or message content, optionally filtered to an
    agent that replied in the conversation.

    Uses ILIKE for case-insensitive partial matching on conversation titles
    and message content. Returns conversations owned by the current user,
    sorted by updated_at descending.

    Args:
        q: Search query string
        user: The authenticated user
        db: Database session

    Returns:
        List of matching ConversationOut objects
    """
    query = q.strip()
    if not query and agent_slug is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Provide a search query or an agent filter",
        )

    agent_filter = (
        exists(
            select(1)
            .select_from(Message)
            .where(
                Message.conversation_id == Conversation.id,
                Message.agent_id == agent_slug,
            )
            .correlate(Conversation)
        )
        if agent_slug is not None
        else None
    )

    base_filters = [
        Conversation.user_id == user.id,
        Conversation.channel == "chat",
    ]
    if agent_filter is not None:
        base_filters.append(agent_filter)

    if not query:
        stmt = select(Conversation).where(*base_filters).order_by(Conversation.updated_at.desc())
        result = await db.scalars(stmt)
        return [ConversationOut.model_validate(c) for c in result.all()]

    pattern = f"%{query}%"

    title_stmt = (
        select(Conversation)
        .where(
            *base_filters,
            Conversation.title.ilike(pattern),
        )
    )

    msg_stmt = (
        select(Conversation)
        .join(Message, Message.conversation_id == Conversation.id)
        .where(
            *base_filters,
            Message.content.ilike(pattern),
        )
        .distinct()
    )

    title_results = (await db.scalars(title_stmt)).all()
    msg_results = (await db.scalars(msg_stmt)).all()

    seen: set[uuid.UUID] = set()
    combined: list[Conversation] = []
    for c in title_results:
        if c.id not in seen:
            seen.add(c.id)
            combined.append(c)
    for c in msg_results:
        if c.id not in seen:
            seen.add(c.id)
            combined.append(c)

    combined.sort(key=lambda c: c.updated_at, reverse=True)
    return [ConversationOut.model_validate(c) for c in combined]


@router.post("", response_model=ConversationOut, status_code=status.HTTP_201_CREATED)
async def create_conversation(user: CurrentUser, db: DbSession, body: ConversationCreate | None = None) -> ConversationOut:
    """
    Create a new empty conversation.
    
    Args:
        user: The authenticated user
        db: Database session
        
    Returns:
        ConversationOut object representing the created conversation
    """
    project_id = body.project_id if body else None
    if project_id:
        from app.domains.chat.services.projects import get_owned_project
        await get_owned_project(db, project_id, user.id, user.tenant_id)
    folder_id = body.folder_id if body else None
    if folder_id is not None:
        from app.domains.chat.routers.folders import get_owned_folder
        folder = await get_owned_folder(folder_id, user.id, db)
        if folder.tenant_id != user.tenant_id or folder.project_id != project_id:
            raise HTTPException(status_code=409, detail="Folder must belong to the same project as the conversation")
    conversation = Conversation(user_id=user.id, project_id=project_id, folder_id=folder_id)
    db.add(conversation)
    await db.commit()
    await db.refresh(conversation)
    return ConversationOut.model_validate(conversation)


@router.get("/{conversation_id}", response_model=ConversationDetail)
async def get_conversation(
    conversation_id: uuid.UUID, user: CurrentUser, db: DbSession
) -> ConversationDetail:
    """
    Get a single conversation with all its messages.
    
    Args:
        conversation_id: The conversation ID
        user: The authenticated user
        db: Database session
        
    Returns:
        ConversationDetail object with messages
        
    Raises:
        HTTPException: If conversation not found or not owned by user
    """
    conversation = await get_owned_conversation(conversation_id, user.id, db)
    result = await db.scalars(
        select(Message)
        .where(Message.conversation_id == conversation.id)
        .order_by(Message.created_at.asc())
        .options(selectinload(Message.attachments))
    )
    messages = [MessageOut.model_validate(m) for m in result.all()]
    for message in messages:
        message.tool_calls_log = with_analysis_history(message.tool_calls_log)
    shared_by_name: str | None = None
    if conversation.shared_by_user_id is not None:
        sharer = await db.get(User, conversation.shared_by_user_id)
        if sharer is not None:
            parts = [p for p in (sharer.first_name, sharer.last_name) if p]
            shared_by_name = " ".join(parts) if parts else sharer.email
    return ConversationDetail(
        **ConversationOut.model_validate(conversation).model_dump(),
        messages=messages,
        shared_by_name=shared_by_name,
    )


@router.patch("/{conversation_id}", response_model=ConversationOut)
async def rename_conversation(
    conversation_id: uuid.UUID,
    body: RenameConversationRequest,
    user: CurrentUser,
    db: DbSession,
) -> ConversationOut:
    """
    Rename a conversation.

    Args:
        conversation_id: The conversation ID
        body: Request body with the new title
        user: The authenticated user
        db: Database session

    Returns:
        Updated ConversationOut object

    Raises:
        HTTPException: If conversation not found or not owned by user
    """
    conversation = await get_owned_conversation(conversation_id, user.id, db)
    conversation.title = body.title
    await db.commit()
    await db.refresh(conversation)
    return ConversationOut.model_validate(conversation)


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(
    conversation_id: uuid.UUID, user: CurrentUser, db: DbSession
) -> None:
    """
    Delete a conversation and all its messages.
    
    Args:
        conversation_id: The conversation ID
        user: The authenticated user
        db: Database session
        
    Raises:
        HTTPException: If conversation not found or not owned by user
    """
    conversation = await get_owned_conversation(conversation_id, user.id, db)
    await db.delete(conversation)
    await db.commit()


@router.patch("/{conversation_id}/folder", response_model=ConversationOut)
async def move_conversation_to_folder(
    conversation_id: uuid.UUID,
    body: MoveToFolderRequest,
    user: CurrentUser,
    db: DbSession,
) -> ConversationOut:
    """
    Move a conversation to a folder (or remove from folder).
    
    Args:
        conversation_id: The conversation ID
        body: Move request with target folder_id or null
        user: The authenticated user
        db: Database session
        
    Returns:
        Updated ConversationOut object
        
    Raises:
        HTTPException: If conversation not found or not owned by user
    """
    conversation = await db.scalar(select(Conversation).where(
        Conversation.id == conversation_id, Conversation.user_id == user.id,
        Conversation.tenant_id == user.tenant_id,
    ).with_for_update())
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    if body.folder_id is not None:
        from app.domains.chat.routers.folders import get_owned_folder
        folder = await get_owned_folder(body.folder_id, user.id, db)
        if folder.tenant_id != user.tenant_id:
            raise HTTPException(status_code=404, detail="Folder not found")
        if folder.project_id != conversation.project_id:
            raise HTTPException(status_code=409, detail="Choose a folder inside this conversation's project. Changing projects requires the separate project transfer action.")
    conversation.folder_id = body.folder_id
    await db.commit()
    await db.refresh(conversation)
    return ConversationOut.model_validate(conversation)


@router.patch("/{conversation_id}/project-memory", response_model=ConversationOut)
async def set_project_memory(conversation_id: uuid.UUID, body: ProjectMemorySetting, user: CurrentUser, db: DbSession):
    conversation = await get_owned_conversation(conversation_id, user.id, db)
    conversation.project_memory_enabled = body.enabled
    await db.commit()
    await db.refresh(conversation)
    return ConversationOut.model_validate(conversation)


@router.patch("/{conversation_id}/project", response_model=ConversationOut)
async def transfer_conversation_project(conversation_id: uuid.UUID, body: ProjectTransferRequest, user: CurrentUser, db: DbSession):
    from app.domains.chat.services.projects import get_owned_project
    conversation = await db.scalar(select(Conversation).where(
        Conversation.id == conversation_id, Conversation.user_id == user.id,
        Conversation.tenant_id == user.tenant_id,
    ).with_for_update())
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    await get_owned_project(db, body.project_id, user.id, user.tenant_id)
    if conversation.project_id == body.project_id:
        return ConversationOut.model_validate(conversation)
    if conversation.project_id is not None and not body.confirm_context_change:
        raise HTTPException(status_code=409, detail="Confirm the change of project instructions, files and memory before moving this conversation")
    conversation.project_id = body.project_id
    conversation.folder_id = None
    await db.commit()
    await db.refresh(conversation)
    return ConversationOut.model_validate(conversation)
