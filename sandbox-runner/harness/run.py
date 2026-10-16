"""Entrypoint baked into the execution image. Runs inside the isolated,
network-disabled container: loads any parquet files staged at
/workspace/data, exposes them as `dataframes`/`df`, then execs the
submitted script."""
import sys
import traceback
import re
import json
from pathlib import Path

import pandas as pd

DATA_DIR = Path("/workspace/data")
SCRIPT_PATH = Path("/workspace/script.py")
OUTPUT_DIR = Path("/workspace/output")
MAX_CHART_COUNT = 10
MAX_CHART_BYTES = 512 * 1024
MAX_TOTAL_CHART_BYTES = 2 * 1024 * 1024
CHART_ID = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")
MAX_RESULT_BYTES = 128 * 1024
MAX_TOTAL_RESULT_BYTES = 512 * 1024
MAX_RESULT_COUNT = 10


def _make_save_result():
    destination = OUTPUT_DIR / "results"
    sizes = {}

    def save_result(value, id="result", description=""):
        if not CHART_ID.fullmatch(id):
            raise ValueError("result id must be a simple identifier")
        if id not in sizes and len(sizes) >= MAX_RESULT_COUNT:
            raise ValueError("too many saved results")
        if isinstance(value, pd.DataFrame):
            data = json.loads(value.to_json(orient="split", date_format="iso"))
            kind = "table"
        elif isinstance(value, pd.Series):
            data = json.loads(value.to_json(date_format="iso"))
            kind = "json"
        else:
            data, kind = value, "json"
        payload = json.dumps({"kind": kind, "description": str(description)[:500], "data": data}, allow_nan=False)
        size = len(payload.encode("utf-8"))
        if size > MAX_RESULT_BYTES or sum(sizes.values()) - sizes.get(id, 0) + size > MAX_TOTAL_RESULT_BYTES:
            raise ValueError("saved results exceed the JSON size limit")
        destination.mkdir(parents=True, exist_ok=True)
        (destination / f"{id}.json").write_text(payload, encoding="utf-8")
        sizes[id] = size

    return save_result


def _make_save_chart():
    OUTPUT_DIR.mkdir(exist_ok=True)
    saved_bytes = 0
    saved_ids: set[str] = set()

    def save_chart(fig, id: str = "chart") -> None:
        nonlocal saved_bytes
        if not CHART_ID.fullmatch(id):
            raise ValueError("chart id must be a simple identifier")
        if id not in saved_ids and len(saved_ids) >= MAX_CHART_COUNT:
            raise ValueError(f"chart count exceeds {MAX_CHART_COUNT}")
        payload = fig.to_json()
        payload_bytes = len(payload.encode("utf-8"))
        if payload_bytes > MAX_CHART_BYTES:
            raise ValueError(f"chart JSON exceeds {MAX_CHART_BYTES} bytes")
        next_total = saved_bytes + payload_bytes
        if id in saved_ids:
            previous = (OUTPUT_DIR / f"{id}.json").stat().st_size
            next_total -= previous
        if next_total > MAX_TOTAL_CHART_BYTES:
            raise ValueError(f"total chart JSON exceeds {MAX_TOTAL_CHART_BYTES} bytes")
        (OUTPUT_DIR / f"{id}.json").write_text(payload, encoding="utf-8")
        saved_ids.add(id)
        saved_bytes = next_total

    return save_chart


def main() -> int:
    dataframes = {}
    if DATA_DIR.exists():
        for f in sorted(DATA_DIR.glob("*.parquet")):
            dataframes[f.stem] = pd.read_parquet(f)
    df = next(iter(dataframes.values())) if len(dataframes) == 1 else None

    if not SCRIPT_PATH.exists():
        print("No script.py found at /workspace/script.py", file=sys.stderr)
        return 1
    code = SCRIPT_PATH.read_text()
    globals_dict = {
        "__name__": "__main__",
        "pd": pd,
        "dataframes": dataframes,
        "df": df,
        "save_chart": _make_save_chart(),
        "save_result": _make_save_result(),
        "results": json.loads((DATA_DIR / "results.json").read_text()) if (DATA_DIR / "results.json").exists() else {},
    }
    try:
        exec(compile(code, "<agent_code>", "exec"), globals_dict)
    except Exception:
        print(traceback.format_exc(), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
