"""Tests for the VLM image-description client. Mocks the chat model -- no real API calls."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.domains.chat.services.vlm_client import VLMError, describe_image

pytestmark = pytest.mark.asyncio


async def test_describe_image_returns_model_response():
    with patch("app.domains.chat.services.vlm_client.get_chat_model") as mock_get_model, patch(
        "app.domains.chat.services.vlm_client.resolve_vision_model",
        new_callable=AsyncMock, return_value="fixture-vision-model",
    ):
        mock_model = AsyncMock()
        mock_response = MagicMock()
        mock_response.content = "A bar chart showing regional revenue."
        mock_model.ainvoke = AsyncMock(return_value=mock_response)
        mock_get_model.return_value = mock_model

        result = await describe_image(b"fake-png-bytes", mime_type="image/png")

        assert result == "A bar chart showing regional revenue."
        mock_get_model.assert_called_once_with("fixture-vision-model")
        sent_messages = mock_model.ainvoke.call_args.args[0]
        content = sent_messages[0].content
        assert content[1]["image_url"]["url"].startswith("data:image/png;base64,")


async def test_describe_image_raises_vlm_error_on_failure():
    with patch("app.domains.chat.services.vlm_client.get_chat_model") as mock_get_model:
        mock_model = AsyncMock()
        mock_model.ainvoke = AsyncMock(side_effect=Exception("model unavailable"))
        mock_get_model.return_value = mock_model

        with pytest.raises(VLMError):
            await describe_image(b"fake-png-bytes")
