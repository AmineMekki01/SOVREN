import logging

from langchain_core.messages import HumanMessage, SystemMessage

from app.domains.agents.runtime.catalogue import get_entry, is_available
from app.domains.agents.graph.content import as_text
from app.domains.agents.runtime.llm import get_chat_model, resolve_internal_model
from app.core.execution_context import record_usage_from_context

logger = logging.getLogger(__name__)

_TITLE_PROMPT = (
    "Generate a very short title (3-6 words, no quotes, no trailing period) "
    "summarizing the user's message. Use the same language as the message."
)


def _truncate(text: str, limit: int = 60) -> str:
    """
    Truncate text to a maximum length, adding an ellipsis if needed.
    
    Args:
        text: Text to truncate
        limit: Maximum length of the text
        
    Returns:
        str: Truncated text
    """
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


async def generate_title(first_message: str) -> str:
    """
    Generate a short conversation title from the first user message.
    
    Args:
        first_message: First user message
        
    Returns:
        str: Generated title
    """
    model_id = await resolve_internal_model()
    entry = get_entry(model_id)
    if entry is None or not is_available(entry):
        return _truncate(first_message)

    try:
        llm = get_chat_model(model_id, temperature=0.2)
        response = await llm.ainvoke(
            [SystemMessage(content=_TITLE_PROMPT), HumanMessage(content=first_message[:2000])]
        )
        record_usage_from_context(response, model_id, operation="conversation_title")
        title = as_text(response.content).strip().strip('"').strip()
        return _truncate(title) if title else _truncate(first_message)
    except Exception:
        logger.exception("Title generation failed, falling back to truncation")
        return _truncate(first_message)
