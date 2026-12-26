import json
import os
from pathlib import Path
import subprocess
import sys

from warehouse.logger import log_undo_action


def run_cli(*args, answers=""):
    root = Path(__file__).resolve().parents[1]
    return subprocess.run(
        [sys.executable, "-m", "warehouse.cli", *args],
        input=answers,
        env={**os.environ, "PYTHONPATH": str(root)},
        capture_output=True,
        text=True,
    )


def test_undo_cli_delete(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    file = Path("snippets/python/sample.json")
    file.parent.mkdir(parents=True)
    snippet = {"name": "sample", "code": "pass", "tags": ["test"]}
    file.write_text(json.dumps(snippet))

    assert run_cli(answers="3\npython\n1\ny\n").returncode == 0
    assert not file.exists()
    result = run_cli("--undo")

    assert result.returncode == 0, result.stderr
    assert "undo of delete" in result.stdout
    assert "Choose an option" not in result.stdout
    assert json.loads(file.read_text()) == snippet
    assert not list(Path("undo_logs").glob("*.json"))
    event = json.loads(Path("logs/activity.log").read_text().splitlines()[-1])
    assert event["action"] == "undo"
    assert event["details"]["action_type"] == "delete"


def test_undo_uses_latest_timestamp_across_action_types(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    log_undo_action("edit", "python", "old.json", {"code": "old"})
    file = Path("snippets/python/new.json")
    file.parent.mkdir(parents=True)
    file.write_text('{"code": "new"}')
    log_undo_action("add", "python", file.name)

    assert run_cli("--undo").returncode == 0
    assert not file.exists()
    assert len(list(Path("undo_logs").glob("edit*.json"))) == 1
    assert run_cli(answers="7\n").returncode == 0
    assert json.loads(file.with_name("old.json").read_text()) == {"code": "old"}


def test_no_history_or_invalid_entry_does_not_log_success(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert run_cli("--undo").returncode != 0
    log_undo_action("delete", "python", "../other.json", {"code": "pass"})
    assert run_cli("--undo").returncode != 0
    assert list(Path("undo_logs").glob("*.json"))
    assert not Path("logs/activity.log").exists()


def test_restore_old_record_without_overwriting_new_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    log = Path("undo_logs/delete_2025-06-07T00-00-01.json")
    log.parent.mkdir()
    snippet = {"name": "demo", "language": "python", "code": "pass"}
    log.write_text(json.dumps([{
        **snippet, "filename": "demo.json", "action_type": "delete",
        "timestamp": "2025-06-07T00:00:01", "path": "snippets/python/demo.json",
    }]))
    file = Path("snippets/python/demo.json")
    file.parent.mkdir(parents=True)
    file.write_text('{"name":"replacement"}')
    assert run_cli("--undo").returncode == 1
    assert log.exists()
    assert json.loads(file.read_text()) == {"name": "replacement"}
    file.unlink()
    assert run_cli("--undo").returncode == 0
    assert json.loads(file.read_text()) == snippet


def test_restore_legacy_edit_with_serialized_snippet(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    file = Path("snippets/python/test_snippet.json")
    file.parent.mkdir(parents=True)
    file.write_text('{"code":"changed"}')
    log = Path("undo_logs/EDIT_2025-06-07T09-19-48.json")
    log.parent.mkdir()
    snapshot = {"name": "test_snippet", "language": "python", "code": "pass"}
    log.write_text(json.dumps([{
        "action_type": "EDIT", "language": "python", "filename": file.name,
        "code": json.dumps(snapshot), "path": str(file),
    }]))

    result = run_cli("--undo")
    assert result.returncode == 0, result.stdout
    assert json.loads(file.read_text()) == snapshot
    assert not log.exists()


def test_incomplete_edit_retains_history_and_current_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    file = Path("snippets/python/sample.json")
    file.parent.mkdir(parents=True)
    file.write_text('{"code":"current"}')
    log = Path("undo_logs/EDIT_2025-06-07T09-19-48.json")
    log.parent.mkdir()
    log.write_text(json.dumps({
        "action_type": "EDIT", "language": "python", "filename": file.name,
        "code": '{"description":"missing code"}',
    }))

    assert run_cli("--undo").returncode == 1
    assert json.loads(file.read_text()) == {"code": "current"}
    assert log.exists()
    assert not Path("logs/activity.log").exists()
