import json
import os
import sys
from datetime import datetime as RealDateTime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import SubjectiveContextDataSource as context_module
from SubjectiveContextDataSource import SubjectiveContextDataSource


LIVE_CONTEXT_DIR = Path(
    r"C:\Users\pablo\.Subjective\com_subjective_userdata\com_subjective_context"
)


def _write_json_file(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _make_datasource(
    context_dir: Path,
    output_dir: Path,
) -> SubjectiveContextDataSource:
    return SubjectiveContextDataSource(
        connection={"context_dir": str(context_dir)},
        config={
            "connection_name": "pytest_contexts",
            "output_dir": str(output_dir),
        },
    )


def test_connection_schema_exposes_expected_metadata() -> None:
    schema = SubjectiveContextDataSource.connection_schema()

    assert set(schema.keys()) == {"context_dir"}
    assert schema["context_dir"]["type"] == "folder_path"


def test_run_filters_by_datasource_and_connection(tmp_path: Path) -> None:
    context_dir = tmp_path / "context"
    output_dir = tmp_path / "output"

    _write_json_file(
        context_dir / "2026_03_22_10_53_36-OpenaiChatGpt-chat_gpt_desktop-context.json",
        {
            "status": "ready",
            "message": "Started datasource",
        },
    )
    _write_json_file(
        context_dir / "2026_03_22_10_53_36-Gemini-chat_gemini-context.json",
        {
            "status": "ready",
            "message": "Gemini datasource",
        },
    )

    datasource = _make_datasource(context_dir, output_dir)
    result = datasource.run(
        {
            "start_timestamp": "2026-03-22 10:53:00",
            "end_timestamp": "2026-03-22 10:54:00",
            "datasource_name": "SubjectiveOpenaiChatGptDataSource",
            "connection_name": "chat_gpt_desktop",
            "content_contains": "Started",
            "write_context_file": False,
        }
    )

    assert result["success"] is True
    assert result["count"] == 1
    assert result["total_count"] == 1
    assert result["datasource_name"] == "SubjectiveOpenaiChatGptDataSource"
    assert result["connection_name"] == "chat_gpt_desktop"
    assert result["contexts"][0]["source_file"].startswith(
        "2026_03_22_10_53_36-OpenaiChatGpt"
    )


def test_output_scope_and_filename_filter(tmp_path: Path) -> None:
    context_dir = tmp_path / "context"
    output_dir = tmp_path / "output"

    _write_json_file(
        context_dir / "2026_03_22_10_00_00-Pipeline-worktwins-context.json",
        {"message": "context file"},
    )
    _write_json_file(
        context_dir / "worktwins_prompt_workepisode-output.json",
        {"text": "output payload"},
    )

    datasource = _make_datasource(context_dir, output_dir)
    result = datasource.run(
        {
            "date_preset": "all",
            "context_scope": "output",
            "file_name_contains": "workepisode",
            "write_context_file": False,
        }
    )

    assert result["success"] is True
    assert result["count"] == 1
    assert result["contexts"][0]["source_kind"] == "output"
    assert result["contexts"][0]["source_file"] == "worktwins_prompt_workepisode-output.json"


def test_yesterday_preset_filters_expected_day(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    context_dir = tmp_path / "context"
    output_dir = tmp_path / "output"

    _write_json_file(
        context_dir / "2026_03_21_09_00_00-Pipeline-worktwins-context.json",
        {"message": "Yesterday context"},
    )
    _write_json_file(
        context_dir / "2026_03_22_10_00_00-Pipeline-worktwins-context.json",
        {"message": "Today context"},
    )

    class FrozenDateTime(RealDateTime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 3, 22, 12, 0, 0, tzinfo=tz)

    monkeypatch.setattr(context_module, "datetime", FrozenDateTime)

    datasource = _make_datasource(context_dir, output_dir)
    result = datasource.run(
        {
            "date_preset": "yesterday",
            "datasource_name": "Pipeline",
            "write_context_file": False,
        }
    )

    assert result["success"] is True
    assert result["count"] == 1
    assert result["contexts"][0]["summary"] == "Yesterday context"
    assert result["contexts"][0]["timestamp"] == "20260321090000"


def test_run_reads_payload_metadata_for_misc_json(tmp_path: Path) -> None:
    context_dir = tmp_path / "context"
    output_dir = tmp_path / "output"
    misc_file = context_dir / "custom_snapshot.json"

    _write_json_file(
        misc_file,
        {
            "datasource_name": "LocalFolderMonitor",
            "connection_name": "golden_jouly_image_folder",
            "notification_text": "Monitoring started",
        },
    )
    os.utime(misc_file, (1_774_208_624, 1_774_208_624))

    datasource = _make_datasource(context_dir, output_dir)
    result = datasource.run(
        {
            "date_preset": "all",
            "context_scope": "misc",
            "datasource_name": "LocalFolderMonitor",
            "connection_name": "golden_jouly_image_folder",
            "write_context_file": False,
        }
    )

    assert result["success"] is True
    assert result["count"] == 1
    assert result["contexts"][0]["source_kind"] == "misc"
    assert result["contexts"][0]["datasource_name"] == "LocalFolderMonitor"
    assert result["contexts"][0]["connection_name"] == "golden_jouly_image_folder"


def test_run_writes_context_file(tmp_path: Path) -> None:
    context_dir = tmp_path / "context"
    output_dir = tmp_path / "output"

    _write_json_file(
        context_dir / "2026_03_22_10_53_36-Pipeline-worktwins-context.json",
        {"message": "Pipeline context"},
    )

    datasource = _make_datasource(context_dir, output_dir)
    result = datasource.run(
        {
            "date_preset": "all",
            "datasource_name": "Pipeline",
            "write_context_file": True,
        }
    )

    context_path = Path(result["context_file_path"])

    assert result["success"] is True
    assert context_path.is_file()

    payload = json.loads(context_path.read_text(encoding="utf-8"))
    assert payload["type"] == "contexts"
    assert payload["summary"]["count"] == 1
    assert payload["contexts"][0]["summary"] == "Pipeline context"


def test_live_context_folder_smoke(tmp_path: Path) -> None:
    if not LIVE_CONTEXT_DIR.is_dir():
        pytest.skip(f"Live context folder not found: {LIVE_CONTEXT_DIR}")

    datasource = _make_datasource(LIVE_CONTEXT_DIR, tmp_path / "output")
    result = datasource.run(
        {
            "date_preset": "today",
            "context_scope": "all",
            "max_entries": 1,
            "write_context_file": False,
        }
    )

    assert result["success"] is True
    assert result["count"] == 1
    assert result["total_count"] >= 1
    assert isinstance(result["contexts"], list)
    assert result["contexts"][0]["source_file"]
