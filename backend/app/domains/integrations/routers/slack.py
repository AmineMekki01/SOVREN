"""
Slack integration endpoints.

This module provides public, unauthenticated Slack endpoints for:
- Events API webhook
- /agents slash command

These endpoints handle Slack's signature verification and team_id lookups.
"""

import logging

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import select

from app.api.deps import PlatformDb
from app.domains.agents.services.visibility import agent_visible
from app.domains.connectors.services.credentials import decrypt_credentials
from app.clients.slack import SlackService, verify_slack_signature
from app.models import AgentSettings, Connector, User

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/integrations/slack", tags=["integrations"])


async def _find_slack_connector(db, team_id: str) -> Connector | None:
    result = await db.execute(
        select(Connector)
        .where(Connector.connector_type == "slack")
        .where(Connector.config["team_id"].as_string() == team_id)
    )
    return result.scalars().first()


def _verify_or_401(connector: Connector, raw_body: bytes, request: Request) -> str | None:
    """Return the connector's signing secret if the request's signature
    checks out against it, else None."""
    creds = decrypt_credentials(connector.secret.credentials_encrypted)
    signing_secret = creds.get("signing_secret")
    if not signing_secret or not verify_slack_signature(
        signing_secret,
        raw_body,
        request.headers.get("X-Slack-Request-Timestamp"),
        request.headers.get("X-Slack-Signature"),
    ):
        return None
    return signing_secret


def _ephemeral(text: str) -> JSONResponse:
    return JSONResponse({"response_type": "ephemeral", "text": text})


@router.post("/events")
async def slack_events(request: Request, db: PlatformDb) -> Response:
    raw_body = await request.body()
    try:
        payload = await request.json()
    except Exception:
        return Response(status_code=400)

    if payload.get("type") == "url_verification":
        return {"challenge": payload.get("challenge")}

    team_id = payload.get("team_id")
    if not team_id:
        return Response(status_code=200)

    connector = await _find_slack_connector(db, team_id)
    if connector is None or connector.secret is None:
        logger.warning("Slack event for unrecognized team_id=%s", team_id)
        return Response(status_code=200)

    if _verify_or_401(connector, raw_body, request) is None:
        logger.warning("Slack signature verification failed for team_id=%s", team_id)
        return Response(status_code=401)

    if request.headers.get("X-Slack-Retry-Num"):
        return Response(status_code=200)

    event = payload.get("event") or {}
    if payload.get("type") == "event_callback" and event.get("type") == "app_mention":
        from app.domains.integrations.tasks.slack import handle_slack_mention

        handle_slack_mention.delay(
            tenant_id=str(connector.tenant_id),
            connector_id=str(connector.id),
            event=event,
        )

    return Response(status_code=200)


@router.post("/commands")
async def slack_commands(request: Request, db: PlatformDb) -> Response:
    """The /agents slash command: replies privately with the list of agents
    the invoking user has access to, so they know what to @mention."""
    raw_body = await request.body()
    form = await request.form()

    team_id = form.get("team_id")
    if not team_id:
        return Response(status_code=200)

    connector = await _find_slack_connector(db, str(team_id))
    if connector is None or connector.secret is None:
        logger.warning("Slack command for unrecognized team_id=%s", team_id)
        return Response(status_code=200)

    if _verify_or_401(connector, raw_body, request) is None:
        logger.warning("Slack signature verification failed for team_id=%s", team_id)
        return Response(status_code=401)

    if form.get("command") != "/agents":
        return Response(status_code=200)

    slack_user_id = form.get("user_id")
    if not slack_user_id:
        return Response(status_code=200)

    creds = decrypt_credentials(connector.secret.credentials_encrypted)
    slack = SlackService(bot_token=creds["bot_token"])

    email = await slack.get_user_email(str(slack_user_id))
    user = await db.scalar(select(User).where(User.email == email)) if email else None
    if user is None:
        return _ephemeral(
            "I couldn't find a platform account for you"
            + (f" (email: {email})" if email else "")
            + ". Ask your admin to add you as a user first."
        )

    rows = (
        await db.scalars(select(AgentSettings).where(AgentSettings.tenant_id == connector.tenant_id))
    ).all()
    agent_options = [(row.slug, row.name or row.slug) for row in rows if agent_visible(row, user)]

    if not agent_options:
        return _ephemeral("You don't have access to any agents yet.")

    lines = "\n".join(f"• `@{slug}` — {name}" for slug, name in agent_options)
    return _ephemeral(f"Agents you can @mention:\n{lines}")
