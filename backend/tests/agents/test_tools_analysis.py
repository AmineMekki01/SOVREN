"""Unit tests for the execute_code tool wrapper."""
from unittest.mock import AsyncMock, patch

import pytest

pytestmark = pytest.mark.asyncio


async def test_execute_code_returns_stdout_on_success():
    from app.domains.agents.tools.analysis import execute_code

    with patch(
        "app.domains.agents.tools.analysis.call_sandbox",
        new=AsyncMock(return_value={"stdout": "42\n", "error": None, "charts": {}}),
    ):
        result = await execute_code.ainvoke({"code": "print(42)", "task": "Print the answer", "dataframe_refs": []})
        assert "42" in result


async def test_execute_code_surfaces_error_for_retry():
    from app.domains.agents.tools.analysis import execute_code

    with patch(
        "app.domains.agents.tools.analysis.call_sandbox",
        new=AsyncMock(return_value={"stdout": "", "error": "NameError: x is not defined", "charts": {}}),
    ):
        result = await execute_code.ainvoke({"code": "print(x)", "task": "Print an undefined variable", "dataframe_refs": []})
        assert "NameError" in result


async def test_execute_code_returns_clean_message_when_sandbox_unreachable():
    """sandbox-runner being down must not crash the turn -- the LLM should
    see a plain error string it can react to (e.g. tell the user), not an
    unhandled exception."""
    import httpx

    from app.domains.agents.tools.analysis import execute_code

    with patch(
        "app.domains.agents.tools.analysis.call_sandbox",
        new=AsyncMock(side_effect=httpx.ConnectError("connection refused")),
    ):
        result = await execute_code.ainvoke({"code": "print(1)", "task": "Print a number", "dataframe_refs": []})
        assert "unavailable" in result.lower()


async def test_execute_code_rejects_multi_panel_charts_before_the_sandbox():
    from app.domains.agents.tools.analysis import execute_code

    with patch("app.domains.agents.tools.analysis.call_sandbox", new=AsyncMock()) as call_sandbox:
        result = await execute_code.ainvoke({
            "code": "from plotly.subplots import make_subplots\nfig = make_subplots(rows=2, cols=1)",
            "task": "Build a dashboard",
            "dataframe_refs": [],
        })

    assert "separate figures" in result
    call_sandbox.assert_not_awaited()


async def test_execute_code_rejects_missing_modules_before_the_sandbox():
    """An import the sandbox image does not ship can only end in a
    ModuleNotFoundError -- fail fast with the installed list instead of
    spending a sandbox call on it."""
    from app.domains.agents.tools.analysis import execute_code

    with patch("app.domains.agents.tools.analysis.call_sandbox", new=AsyncMock()) as call_sandbox:
        result = await execute_code.ainvoke({
            "code": "import sklearn\nsklearn.__version__",
            "task": "Check sklearn version",
            "dataframe_refs": [],
        })

    assert "no module named 'sklearn'" in result
    assert "statsmodels" in result
    call_sandbox.assert_not_awaited()


async def test_execute_code_allows_installed_and_stdlib_imports():
    from app.domains.agents.tools.analysis import execute_code

    with patch(
        "app.domains.agents.tools.analysis.call_sandbox",
        new=AsyncMock(return_value={"stdout": "ok\n", "error": None, "charts": {}}),
    ) as call_sandbox:
        result = await execute_code.ainvoke({
            "code": "import pandas as pd\nimport statsmodels.api as sm\nfrom datetime import date\nprint('ok')",
            "task": "Use installed packages",
            "dataframe_refs": [],
        })

    assert result == "ok\n"
    call_sandbox.assert_awaited_once()
