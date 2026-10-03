import pytest

from app.domains.connectors.services.snowflake import _validate_query


CONFIG = {
    "database": "ANALYTICS",
    "schema": "REPORTING",
    "allowed_schemas": ["REPORTING"],
    "max_rows": 25,
}


def test_validate_query_allows_select_and_caps_rows():
    query = _validate_query("SELECT customer_id FROM REPORTING.SALES", CONFIG)

    assert query.endswith("LIMIT 25")


def test_validate_query_allows_cte_tables():
    query = _validate_query(
        "WITH recent AS (SELECT * FROM REPORTING.SALES) SELECT * FROM recent",
        CONFIG,
    )

    assert "LIMIT 25" in query


@pytest.mark.parametrize("query", [
    "UPDATE REPORTING.SALES SET amount = 0",
    "SELECT * FROM REPORTING.SALES; DROP TABLE REPORTING.SALES",
    "SELECT * FROM PRIVATE.SALES",
])
def test_validate_query_rejects_unsafe_or_unallowed_queries(query):
    with pytest.raises(ValueError):
        _validate_query(query, CONFIG)
