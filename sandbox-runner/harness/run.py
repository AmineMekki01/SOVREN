"""Entrypoint baked into the execution image. Runs inside the isolated,
network-disabled container: loads any parquet files staged at
/workspace/data, exposes them as `dataframes`/`df`, then execs the
submitted script."""
import sys
import traceback
from pathlib import Path

import pandas as pd

DATA_DIR = Path("/workspace/data")
SCRIPT_PATH = Path("/workspace/script.py")
OUTPUT_DIR = Path("/workspace/output")


def _make_save_chart():
    OUTPUT_DIR.mkdir(exist_ok=True)

    def save_chart(fig, id: str = "chart") -> None:
        (OUTPUT_DIR / f"{id}.json").write_text(fig.to_json())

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
    }
    try:
        exec(compile(code, "<agent_code>", "exec"), globals_dict)
    except Exception:
        print(traceback.format_exc(), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
