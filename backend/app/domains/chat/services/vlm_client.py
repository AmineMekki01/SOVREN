"""Vision-language model client for describing images embedded in documents.
Reuses the existing chat-model infrastructure (get_chat_model) rather than a
separate HTTP client. The model is resolved per-tenant via resolve_vision_model(),
so a frontier tenant uses its configured frontier vision model and an EU-sovereign
tenant uses the sovereign default -- both set from the platform LLM settings page."""
import base64

from langchain_core.messages import HumanMessage

from app.domains.agents.runtime.llm import get_chat_model, resolve_vision_model
from app.core.execution_context import record_usage_from_context

_DESCRIBE_IMAGE_PROMPT = (
    "Describe this image in detail for someone who cannot see it. If it is a "
    "chart, graph, or diagram, describe what it shows including any visible "
    "categories, labels, and approximate values. If it contains any text, "
    "numbers, or tables, transcribe them precisely and completely. "
    "Exact transcription matters more than a general description for any text or "
    "numeric content."
)


class VLMError(Exception):
    """Raised when a VLM image-description call fails for any reason.
    Callers are expected to catch this and degrade gracefully."""


async def describe_image(image_bytes: bytes, mime_type: str = "image/png") -> str:
    """Sends an image to a vision-capable chat model and returns a detailed
    text description, including precise transcription of any visible text."""
    encoded = base64.b64encode(image_bytes).decode("ascii")
    message = HumanMessage(content=[
        {"type": "text", "text": _DESCRIBE_IMAGE_PROMPT},
        {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{encoded}"}},
    ])
    try:
        model_id = await resolve_vision_model()
        model = get_chat_model(model_id)
        resp = await model.ainvoke([message])
        record_usage_from_context(resp, model_id, operation="vision_image_description")
        return resp.content
    except Exception as exc:
        raise VLMError(f"VLM image description failed: {exc}") from exc
