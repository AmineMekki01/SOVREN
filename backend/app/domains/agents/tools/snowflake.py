"""Native, read-only Snowflake tools bound to an agent's connectors."""

import logging
from typing import Annotated

from langchain_core.tools import StructuredTool

from app.domains.connectors.services.snowflake import describe_table, list_tables, query_snowflake, serialise_rows

logger = logging.getLogger(__name__)


def _log_failure(action: str, slug: str, exc: Exception) -> None:
    """Connector exception text can embed the failing SQL statement and bound
    literals, so only the error class and DB error codes go to the log."""
    orig = getattr(exc, "orig", exc)
    logger.warning(
        "Snowflake %s failed for connector %s (%s errno=%s sqlstate=%s)",
        action, slug, type(exc).__name__,
        getattr(orig, "errno", None), getattr(orig, "sqlstate", None),
    )


def make_snowflake_definition_tools(slug: str, connector_slug: str, description: str, scope: dict | None = None) -> list[StructuredTool]:
    safe_slug = slug.replace("-", "_")
    return [
        StructuredTool.from_function(
            coroutine=lambda connector_slug=connector_slug, scope=scope: _list_tables(connector_slug, scope),
            name=f"{safe_slug}_list_tables",
            description=f"List approved tables for {description}",
        ),
        StructuredTool.from_function(
            coroutine=lambda schema_name, table, connector_slug=connector_slug, scope=scope: _describe_table(connector_slug, schema_name, table, scope),
            name=f"{safe_slug}_describe_table",
            description=f"Describe an approved table before querying it for {description}",
        ),
        StructuredTool.from_function(
            coroutine=lambda sql, connector_slug=connector_slug, scope=scope: _query(connector_slug, sql, scope),
            name=slug,
            description=description,
        ),
    ]


def make_snowflake_tools(connector_slugs: list[str]) -> list[StructuredTool]:
    tools: list[StructuredTool] = []
    for slug in connector_slugs:
        safe_slug = slug.replace("-", "_")
        tools.extend([
            StructuredTool.from_function(
                coroutine=lambda slug=slug: _list_tables(slug),
                name=f"snowflake_{safe_slug}_list_tables",
                description=f"Use when you need to discover which Snowflake tables are available before answering a data question. Lists only approved tables through connector '{slug}'.",
            ),
            StructuredTool.from_function(
                coroutine=lambda schema_name, table, slug=slug: _describe_table(slug, schema_name, table),
                name=f"snowflake_{safe_slug}_describe_table",
                description=f"Use before querying an unfamiliar table to learn its columns and data types. Describes only approved tables through connector '{slug}'.",
            ),
            StructuredTool.from_function(
                coroutine=lambda sql, slug=slug: _query(slug, sql),
                name=f"snowflake_{safe_slug}_query",
                description=f"Use for business questions that require data from Snowflake. Runs one guarded read-only SELECT query through connector '{slug}'; never use it to modify data.",
            ),
        ])
    return tools


async def _list_tables(slug: str, scope: dict | None = None) -> str:
    try:
        return serialise_rows(await list_tables(slug, scope))
    except Exception as exc:
        _log_failure("table listing", slug, exc)
        return f"Snowflake table listing failed: {exc}"


async def _describe_table(slug: str, schema: str, table: str, scope: dict | None = None) -> str:
    try:
        return serialise_rows(await describe_table(slug, schema, table, scope))
    except Exception as exc:
        _log_failure("table description", slug, exc)
        return f"Snowflake table description failed: {exc}"


async def _query(slug: str, sql: Annotated[str, "A single read-only SELECT query"], scope: dict | None = None) -> str:
    try:
        rows = await query_snowflake(slug, sql, scope)
        return serialise_rows(rows)
    except Exception as exc:
        _log_failure("query", slug, exc)
        return f"Snowflake query failed: {exc}"
