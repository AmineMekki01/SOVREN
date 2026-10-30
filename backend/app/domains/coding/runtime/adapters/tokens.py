"""Managed-model token counting for runtime context budgeting."""
from __future__ import annotations

import json

import litellm

from app.domains.agents.runtime.catalogue import get_entry
from app.domains.coding.runtime.types import Message


class ManagedTokenCounter:
    def __init__(self, model_id: str):
        entry = get_entry(model_id)
        self.model_name = entry.litellm_model if entry else model_id

    def __call__(self, message: Message) -> int:
        payload = json.dumps({
            "role": str(message.role),
            "content": message.content,
            "tool_calls": [
                {"id": call.id, "name": call.name, "arguments": dict(call.arguments)}
                for call in message.tool_calls
            ],
            "tool_call_id": message.tool_call_id,
            "name": message.name,
        }, ensure_ascii=False, default=str)
        try:
            return litellm.token_counter(model=self.model_name, text=payload) + 8
        except Exception:
            return max(1, len(payload) // 4) + 8
