"""Guarded Snowflake access for tenant-owned connectors."""

import asyncio
import json
import re
from typing import Any

import sqlglot
from sqlglot import exp
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import select

from app.db.session import tenant_scoped_session
from app.domains.connectors.services.credentials import get_connector_credentials
from app.models import Connector

_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_$]*$")
_WRITE_EXPRESSIONS = {"Insert", "Update", "Delete", "Create", "Drop", "Alter", "Merge", "Copy"}


def _identifier(value: str) -> str:
    if not _IDENTIFIER.fullmatch(value):
        raise ValueError(f"Invalid Snowflake identifier: {value}")
    return f'"{value.upper()}"'


def _private_key(credentials: dict[str, Any]) -> bytes:
    raw = credentials["private_key"].encode()
    password = credentials.get("private_key_passphrase")
    key = serialization.load_pem_private_key(raw, password=password.encode() if password else None)
    if not isinstance(key, rsa.RSAPrivateKey):
        raise ValueError("Snowflake private key must be RSA")
    return key.private_bytes(
        serialization.Encoding.DER,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )


async def _connector_config(slug: str, scope: dict[str, Any] | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    async with tenant_scoped_session() as session:
        connector = await session.scalar(
            select(Connector).where(Connector.slug == slug, Connector.connector_type == "snowflake")
        )
        if connector is None:
            raise ValueError(f"Snowflake connector '{slug}' is not configured")
        config = dict(connector.config or {})
        if scope:
            for key in ("allowed_schemas", "allowed_tables"):
                scoped = {str(value).upper() for value in scope.get(key, [])}
                configured = {str(value).upper() for value in config.get(key, [])}
                if scoped:
                    intersection = scoped & configured
                    config[key] = sorted(intersection) if intersection else (sorted(scoped) if not configured else ["__SOVREN_NO_MATCH__"])
        return get_connector_credentials(connector), config


def _connect(credentials: dict[str, Any], config: dict[str, Any]):
    import snowflake.connector

    return snowflake.connector.connect(
        account=credentials["account"],
        user=credentials["user"],
        private_key=_private_key(credentials),
        role=config.get("role"),
        warehouse=config["warehouse"],
        database=config["database"],
        schema=config.get("schema") or config.get("default_schema"),
        login_timeout=10,
        network_timeout=30,
        client_session_keep_alive=False,
    )


def _allowed_table(config: dict[str, Any], database: str | None, schema: str | None, table: str) -> bool:
    allowed_tables = {str(v).upper() for v in config.get("allowed_tables", [])}
    allowed_schemas = {str(v).upper() for v in config.get("allowed_schemas", [])}
    effective_schema = (schema or config.get("schema") or config.get("default_schema") or "").upper()
    if not allowed_schemas and not allowed_tables:
        return False
    if allowed_schemas and effective_schema not in allowed_schemas:
        return False
    if not allowed_tables:
        return True
    candidates = {table.upper(), f"{effective_schema}.{table.upper()}"}
    if database:
        candidates.add(f"{database.upper()}.{effective_schema}.{table.upper()}")
    return bool(candidates & allowed_tables)


def _validate_query(query: str, config: dict[str, Any]) -> str:
    sql = query.strip().rstrip(";").strip()
    if not sql or ";" in sql:
        raise ValueError("Only one SQL statement is allowed")
    try:
        expression = sqlglot.parse_one(sql, read="snowflake")
    except sqlglot.errors.ParseError as exc:
        raise ValueError(f"Invalid Snowflake SQL: {exc}") from exc
    if expression.__class__.__name__ != "Select":
        raise ValueError("Only SELECT queries are allowed")
    for node in expression.walk():
        if node.__class__.__name__ in _WRITE_EXPRESSIONS:
            raise ValueError("Only read-only SELECT queries are allowed")
    cte_names = {cte.alias_or_name.upper() for cte in expression.find_all(exp.CTE)}
    for table in expression.find_all(exp.Table):
        if table.name.upper() in cte_names:
            continue
        if not _allowed_table(config, table.catalog, table.db, table.name):
            raise ValueError(f"Table '{table.sql(dialect='snowflake')}' is outside the connector allowlist")
    max_rows = max(1, min(int(config.get("max_rows", 1000)), 10000))
    return f"SELECT * FROM ({sql}) AS SOVREN_RESULT LIMIT {max_rows}"


def _run_query(credentials: dict[str, Any], config: dict[str, Any], sql: str) -> list[dict[str, Any]]:
    connection = _connect(credentials, config)
    try:
        cursor = connection.cursor()
        try:
            cursor.execute(sql, timeout=max(1, min(int(config.get("query_timeout_seconds", 30)), 300)))
            columns = [column[0] for column in cursor.description or []]
            return [dict(zip(columns, row)) for row in cursor.fetchall()]
        finally:
            cursor.close()
    finally:
        connection.close()


async def query_snowflake(slug: str, sql: str, scope: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    credentials, config = await _connector_config(slug, scope)
    validated = _validate_query(sql, config)
    return await asyncio.to_thread(_run_query, credentials, config, validated)


async def list_tables(slug: str, scope: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    credentials, config = await _connector_config(slug, scope)
    database = _identifier(config["database"])
    schemas = config.get("allowed_schemas") or [config.get("schema") or config.get("default_schema")]
    schemas = [s for s in schemas if s]
    if not schemas:
        raise ValueError("Configure at least one allowed Snowflake schema")
    where = ", ".join(f"'{str(s).replace(chr(39), chr(39) + chr(39))}'" for s in schemas)
    sql = f"SELECT TABLE_SCHEMA, TABLE_NAME, TABLE_TYPE FROM {database}.INFORMATION_SCHEMA.TABLES WHERE TABLE_SCHEMA IN ({where}) ORDER BY TABLE_SCHEMA, TABLE_NAME"
    return await asyncio.to_thread(_run_query, credentials, config, sql)


async def describe_table(slug: str, schema: str, table: str, scope: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    credentials, config = await _connector_config(slug, scope)
    if not _allowed_table(config, config["database"], schema, table):
        raise ValueError(f"Table '{schema}.{table}' is outside the connector allowlist")
    database = _identifier(config["database"])
    sql = (
        f"SELECT TABLE_SCHEMA, TABLE_NAME, COLUMN_NAME, DATA_TYPE, IS_NULLABLE "
        f"FROM {database}.INFORMATION_SCHEMA.COLUMNS "
        "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s ORDER BY ORDINAL_POSITION"
    )
    return await asyncio.to_thread(_describe_sync, credentials, config, sql, schema.upper(), table.upper())


def _describe_sync(credentials: dict[str, Any], config: dict[str, Any], sql: str, schema: str, table: str) -> list[dict[str, Any]]:
    connection = _connect(credentials, config)
    try:
        cursor = connection.cursor()
        try:
            cursor.execute(sql, (schema, table))
            columns = [column[0] for column in cursor.description or []]
            return [dict(zip(columns, row)) for row in cursor.fetchall()]
        finally:
            cursor.close()
    finally:
        connection.close()


async def test_connection(slug: str) -> None:
    credentials, config = await _connector_config(slug)
    await asyncio.to_thread(_run_query, credentials, config, "SELECT CURRENT_ACCOUNT()")


def serialise_rows(rows: list[dict[str, Any]]) -> str:
    return json.dumps(rows, default=str)
