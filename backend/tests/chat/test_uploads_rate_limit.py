"""upload_chat_file calls a vision-model describe_image() per image
attachment, real LLM cost with previously zero throttle."""
from app.core.config import settings as app_settings


async def test_upload_chat_file_is_rate_limited(client, auth_headers, monkeypatch):
    monkeypatch.setattr(app_settings, "rate_limit_actions", "2/minute")
    convo = (await client.post("/api/conversations", headers=auth_headers)).json()

    for _ in range(2):
        res = await client.post(
            f"/api/chat/{convo['id']}/upload",
            headers=auth_headers,
            files={"file": ("test.txt", b"hello", "text/plain")},
        )
        assert res.status_code != 429

    res = await client.post(
        f"/api/chat/{convo['id']}/upload",
        headers=auth_headers,
        files={"file": ("test.txt", b"hello", "text/plain")},
    )
    assert res.status_code == 429
