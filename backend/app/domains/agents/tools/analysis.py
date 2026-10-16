"""The execute_code tool: runs agent-authored pandas/plotly code against
uploaded spreadsheets in the isolated sandbox-runner service.

Chart output is returned as a plain (text, charts) tuple from
run_execute_code(), which the tools-dispatch node in graph.py calls
*directly* rather than going through execute_code.ainvoke(). A LangChain
@tool's return value must be a single string, and an earlier version of
this tried smuggling the charts dict out via a contextvar set inside the
tool call -- that does not work: LangChain's tool invocation isolates the
contextvar mutation from the caller's context (confirmed empirically), so
it never survived back to the dispatch branch. run_execute_code() is the
one real implementation; execute_code is a thin @tool wrapper around it
that exists only so the LLM sees a bound tool schema to call."""
import ast
import logging
import re
import sys
from typing import Annotated
from dataclasses import dataclass, field

import httpx
from langchain_core.tools import tool

from app.domains.agents.services.sandbox_client import call_sandbox

logger = logging.getLogger(__name__)

_MULTI_PANEL_CHART_CODE = re.compile(
    r"\bmake_subplots\b|\bfacet_(?:row|col|col_wrap)\s*=",
    re.IGNORECASE,
)

_SANDBOX_PACKAGES = {
    "pandas", "numpy", "plotly", "scipy", "openpyxl", "pyarrow", "statsmodels",
}
_SANDBOX_IMPORTABLE = _SANDBOX_PACKAGES | set(sys.stdlib_module_names)


def _missing_imports(code: str) -> list[str]:
    """Top-level modules the code imports that the sandbox cannot provide."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []
    missing = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots = [a.name.split(".")[0] for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            roots = [node.module.split(".")[0]]
        else:
            continue
        missing.update(r for r in roots if r not in _SANDBOX_IMPORTABLE)
    return sorted(missing)


@dataclass(frozen=True)
class AnalysisOutput:
    text: str
    charts: dict
    results: dict = field(default_factory=dict)

    def __iter__(self):
        # Preserve the public text/charts unpacking contract for callers.
        yield self.text
        yield self.charts


async def run_execute_code(code: str, dataframe_refs: list[dict], *, saved_results: dict | None = None) -> AnalysisOutput:
    """Returns (text_result, charts). text_result is the code's stdout, or
    a Python traceback/clean error message if it failed."""
    if _MULTI_PANEL_CHART_CODE.search(code):
        return AnalysisOutput(
            "Execution rejected: charts in chat must be separate figures. "
            "Create one Plotly figure and one save_chart call for each requested chart; "
            "do not use subplots or facets.",
            {},
        )
    missing = _missing_imports(code)
    if missing:
        return AnalysisOutput(
            f"Execution rejected: the sandbox has no module named "
            f"{', '.join(repr(m) for m in missing)}. Installed packages: "
            f"{', '.join(sorted(_SANDBOX_PACKAGES))}, plus the Python standard "
            "library. Rewrite the code using only those and retry.",
            {},
        )
    try:
        kwargs = {"saved_results": saved_results} if saved_results else {}
        result = await call_sandbox(code=code, dataframe_refs=dataframe_refs, **kwargs)
    except httpx.HTTPError:
        logger.exception("sandbox-runner unreachable during execute_code")
        return AnalysisOutput("Execution failed: the analysis environment is unavailable right now. Try again shortly.", {})

    charts = result.get("charts") or {}
    if result.get("truncated") and any(result["truncated"].values()):
        truncated_names = [n for n, v in result["truncated"].items() if v]
        logger.info("Dataset truncated at row ceiling for: %s", truncated_names)
    if result.get("error"):
        return AnalysisOutput(f"Execution failed:\n{result['error']}", charts)
    return AnalysisOutput(result.get("stdout") or "(no output)", charts, result.get("results") or {})


@tool
async def execute_code(
    code: Annotated[str, "Python code to run against the loaded dataframe(s)"],
    task: Annotated[
        str,
        "One short plain-English sentence describing what this code does, e.g. "
        "'Compute average order value by customer segment'. Shown to the user "
        "live while the code runs, so never put code, variable, or column names in it.",
    ],
    dataframe_refs: Annotated[list[dict], "Injected by the tools node, not the LLM"] = [],
    result_ids: Annotated[list[str], "Optional saved result IDs from the current conversation to load into results[id]"] = [],
) -> str:
    """
    Run Python code against the uploaded spreadsheet data in an isolated
    sandbox. `df` (if exactly one file was uploaded) or `dataframes["name"]`
    (for multiple files) is already loaded -- do not try to read the file
    yourself. pandas is available as `pd`.

    Installed packages: pandas, numpy, plotly, scipy, openpyxl, pyarrow,
    statsmodels, plus the Python standard library. Any other import fails.
    To include a chart in your
    answer, call `save_chart(fig, id="some_id")` with a Plotly figure, then
    reference it in your final answer as `![description](chart:some_id)`.

    Charts render inside a chat column, not a dashboard page. Give each
    chart its own figure and its own save_chart call with a distinct id --
    never combine several panels into one figure with make_subplots, and
    never set width or height on the layout, since the UI sizes the chart
    to the column. For a multi-part answer, save several charts and place
    each one next to the text that discusses it.

    A single call may save at most 20 charts; extras are dropped and noted
    in the output, so split a larger dashboard across several calls. Keep
    chart saves at the end of the code, after the printed analysis.

    Each call starts fresh. Save reusable metrics or small tables with
    save_result(value, id="sales_metrics", description="Calculation basis").
    value must be JSON-compatible, a pandas DataFrame or Series. A call may
    save 10 results, at most 128 KiB each and 512 KiB total. The tool returns
    stable result IDs. To reuse one, pass its ID in result_ids and access
    results["result_ID"] (a table has columns/index/data). These are historical
    computations, not automatically verified facts; check the calculation basis.
    Table data reloads as JSON: reconstruct the DataFrame and parse dates or
    other types explicitly rather than assuming Python dtypes were preserved.

    Returns the code's stdout, or a Python traceback if it raised -- read
    the traceback and retry with corrected code if it failed.
    """
    if result_ids:
        return "Saved results require an authorized conversation execution context."
    text, _charts = await run_execute_code(code, dataframe_refs)
    return text


@tool
async def read_analysis_result(result_id: str, section: str = "data", start_char: int = 0, max_chars: int = 8000) -> dict:
    """Read saved computation data or code by stable result ID from this conversation. Returns bounded sections and file-version provenance; historical results are not automatically verified facts."""
    return {"error": "This tool requires an authorized conversation result context."}
