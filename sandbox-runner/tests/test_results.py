import importlib.util
import json
from pathlib import Path

import pandas as pd
import pytest


@pytest.fixture
def harness(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("harness_run", Path(__file__).parents[1] / "harness" / "run.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "OUTPUT_DIR", tmp_path / "output")
    return module


def test_save_table_and_metrics_and_collect_bounded_json(harness, tmp_path):
    import app

    save = harness._make_save_result()
    save(pd.DataFrame({"sales": [120], "cost": [80]}), id="summary", description="Reported prices")
    save({"profit": 40}, id="metrics")
    save({"profit": 40}, id="reported-metrics")
    values, notes = app._collect_results(tmp_path)
    assert not notes
    assert values["summary"]["data"]["columns"] == ["sales", "cost"]
    assert values["metrics"]["data"] == {"profit": 40}
    assert values["reported-metrics"]["data"] == {"profit": 40}
    assert app._collect_charts(tmp_path) == ({}, [])


def test_saved_results_reject_unsafe_names_large_values_and_nan(harness):
    save = harness._make_save_result()
    for value, id in [(1, "../escape"), ("x" * 200000, "large"), (float("nan"), "nonfinite")]:
        with pytest.raises(ValueError):
            save(value, id=id)


def test_result_collector_rejects_symlinks_and_malformed_json(tmp_path):
    import app

    directory = tmp_path / "output" / "results"
    directory.mkdir(parents=True)
    target = tmp_path / "outside.json"
    target.write_text(json.dumps({"kind": "json", "data": "private"}))
    (directory / "link.json").symlink_to(target)
    (directory / "bad.json").write_text('{"kind":"json","data":NaN}')
    values, notes = app._collect_results(tmp_path)
    assert not values and len(notes) == 2


def test_harness_loads_saved_data_but_does_not_restore_previous_variables(harness, tmp_path, monkeypatch, capsys):
    data = tmp_path / "data"
    data.mkdir()
    (data / "results.json").write_text(json.dumps({"result_id": {"sales": 120}}))
    script = tmp_path / "script.py"
    script.write_text('print(results["result_id"]["sales"]); previous_variable = 123')
    monkeypatch.setattr(harness, "DATA_DIR", data)
    monkeypatch.setattr(harness, "SCRIPT_PATH", script)
    assert harness.main() == 0
    assert "120" in capsys.readouterr().out
    script.write_text('print(previous_variable)')
    assert harness.main() == 1
