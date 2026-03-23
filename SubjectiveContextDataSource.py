import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from brainboost_configuration_package.BBConfig import BBConfig
from brainboost_data_source_logger_package.BBLogger import BBLogger
from subjective_abstract_data_source_package import SubjectiveDataSource


DATE_PRESET_OPTIONS = [
    "today",
    "yesterday",
    "week_ago",
    "this_week",
    "last_week",
    "last_7_days",
    "last_24_hours",
    "all",
    "custom",
]

CONTEXT_SCOPE_OPTIONS = ["all", "context", "output", "misc"]
SORT_ORDER_OPTIONS = ["desc", "asc"]

BOOLEAN_TRUE = {"1", "true", "yes", "on"}
BOOLEAN_FALSE = {"0", "false", "no", "off"}


class SubjectiveContextDataSource(SubjectiveDataSource):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        conn = getattr(self, "_connection", {}) or {}
        params = getattr(self, "params", {}) or {}

        self.context_dir = self._normalize_path(
            conn.get("context_dir")
            or params.get("context_dir")
            or self._default_context_dir()
        )
        self.default_date_preset = "today"
        self.default_context_scope = "all"
        self.default_max_entries = 50
        self.default_write_context_file = True

    @classmethod
    def connection_schema(cls) -> dict:
        default_dir = cls._default_context_dir()
        return {
            "context_dir": {
                "type": "folder_path",
                "label": "Context Folder",
                "description": "Folder that contains Subjective context JSON files.",
                "required": False,
                "default": default_dir,
                "placeholder": default_dir
                or "C:\\Users\\<user>\\.Subjective\\...\\com_subjective_context",
            }
        }

    @classmethod
    def request_schema(cls) -> dict:
        return {
            "date_preset": {
                "type": "select",
                "label": "Date Preset",
                "description": "Use custom with explicit timestamps.",
                "required": False,
                "options": DATE_PRESET_OPTIONS,
                "default": "today",
            },
            "start_timestamp": {
                "type": "text",
                "label": "Start Timestamp",
                "description": (
                    "Accepts YYYYMMDDHHMMSS, ISO time, YYYY-MM-DD,"
                    " or epoch seconds."
                ),
                "required": False,
                "placeholder": "20260322100000",
            },
            "end_timestamp": {
                "type": "text",
                "label": "End Timestamp",
                "description": (
                    "Accepts YYYYMMDDHHMMSS, ISO time, YYYY-MM-DD,"
                    " or epoch seconds."
                ),
                "required": False,
                "placeholder": "20260322115959",
            },
            "datasource_name": {
                "type": "text",
                "label": "Datasource Name",
                "description": "Filter by datasource or plugin name.",
                "required": False,
                "placeholder": "OpenaiChatGpt",
            },
            "connection_name": {
                "type": "text",
                "label": "Connection Name",
                "description": "Filter by connection name.",
                "required": False,
                "placeholder": "chat_gpt_desktop",
            },
            "file_name_contains": {
                "type": "text",
                "label": "File Name Contains",
                "description": "Substring filter for the JSON filename.",
                "required": False,
                "placeholder": "workepisode",
            },
            "content_contains": {
                "type": "text",
                "label": "Content Contains",
                "description": "Substring filter inside the JSON payload.",
                "required": False,
                "placeholder": "model_load_error",
            },
            "context_scope": {
                "type": "select",
                "label": "Context Scope",
                "description": "Search standard context files, output files, or misc JSON.",
                "required": False,
                "options": CONTEXT_SCOPE_OPTIONS,
                "default": "all",
            },
            "sort_order": {
                "type": "select",
                "label": "Sort Order",
                "description": "Newest first or oldest first.",
                "required": False,
                "options": SORT_ORDER_OPTIONS,
                "default": "desc",
            },
            "max_entries": {
                "type": "int",
                "label": "Max Entries",
                "description": "Use 0 for no limit.",
                "required": False,
                "default": 50,
                "min": 0,
            },
            "write_context_file": {
                "type": "bool",
                "label": "Write Context File",
                "description": "Override the saved behavior.",
                "required": False,
                "default": True,
            },
        }

    @classmethod
    def output_schema(cls) -> dict:
        return {
            "success": {"type": "bool", "label": "Success"},
            "status": {"type": "text", "label": "Status"},
            "message": {"type": "text", "label": "Message"},
            "error": {"type": "text", "label": "Error"},
            "count": {"type": "int", "label": "Returned Count"},
            "total_count": {"type": "int", "label": "Matched Count"},
            "files_scanned": {"type": "int", "label": "Files Scanned"},
            "start_timestamp": {"type": "text", "label": "Start Timestamp"},
            "end_timestamp": {"type": "text", "label": "End Timestamp"},
            "datasource_name": {"type": "text", "label": "Datasource Name"},
            "connection_name": {"type": "text", "label": "Connection Name"},
            "context_scope": {"type": "text", "label": "Context Scope"},
            "context_file_path": {
                "type": "text",
                "label": "Context File Path",
            },
            "text": {"type": "textarea", "label": "Context Text"},
            "contexts": {"type": "json", "label": "Contexts"},
        }

    @classmethod
    def icon(cls) -> str:
        icon_path = os.path.join(os.path.dirname(__file__), "icon.svg")
        try:
            with open(icon_path, "r", encoding="utf-8") as handle:
                return handle.read()
        except Exception as exc:
            BBLogger.log(f"Error reading icon file: {exc}")
            return ""

    def run(self, request: dict) -> Any:
        request = request or {}
        result = self._empty_result()
        try:
            context_dir_path = self._validated_context_dir()
            start_dt, end_dt, preset = self._resolve_time_window(request)
            filters = self._resolve_filters(request)
            files = self._select_candidate_files(
                context_dir=context_dir_path,
                context_scope=filters["context_scope"],
                start_dt=start_dt,
                end_dt=end_dt,
            )
            entries = self._collect_entries(
                files=files,
                start_dt=start_dt,
                end_dt=end_dt,
                datasource_filter=filters["datasource_name"],
                connection_filter=filters["connection_name"],
                file_name_filter=filters["file_name_contains"],
                content_filter=filters["content_contains"],
                sort_order=filters["sort_order"],
            )
            total_count = len(entries)
            limited_entries = (
                entries
                if filters["max_entries"] == 0
                else entries[: filters["max_entries"]]
            )
            for entry in limited_entries:
                entry.pop("_timestamp_dt", None)

            text_output = self._render_text_output(
                entries=limited_entries,
                total_count=total_count,
                start_dt=start_dt,
                end_dt=end_dt,
                resolved_preset=preset,
                filters=filters,
                files_scanned=len(files),
            )

            context_file_path = ""
            if filters["write_context_file"]:
                context_file_path = self._write_context_file(
                    entries=limited_entries,
                    total_count=total_count,
                    start_dt=start_dt,
                    end_dt=end_dt,
                    resolved_preset=preset,
                    filters=filters,
                    files_scanned=len(files),
                    text_output=text_output,
                )

            returned_count = len(limited_entries)
            truncated = total_count > returned_count
            result.update(
                {
                    "success": True,
                    "status": "completed",
                    "message": (
                        f"Returned {returned_count} of {total_count}"
                        " matching context files."
                        if truncated
                        else f"Returned {returned_count} matching context files."
                    ),
                    "count": returned_count,
                    "total_count": total_count,
                    "files_scanned": len(files),
                    "start_timestamp": self._format_output_timestamp(start_dt),
                    "end_timestamp": self._format_output_timestamp(end_dt),
                    "datasource_name": filters["datasource_name"],
                    "connection_name": filters["connection_name"],
                    "context_scope": filters["context_scope"],
                    "context_file_path": context_file_path,
                    "text": text_output,
                    "contexts": limited_entries,
                }
            )
            return result
        except Exception as exc:
            BBLogger.log(f"Context datasource failed: {exc}")
            result.update(
                {
                    "status": "error",
                    "message": "Failed to read context files.",
                    "error": str(exc),
                }
            )
            return result

    def _validated_context_dir(self) -> Path:
        if not self.context_dir:
            raise ValueError("Context folder is not configured.")
        path = Path(self.context_dir)
        if not path.exists():
            raise FileNotFoundError(f"Context folder does not exist: {path}")
        if not path.is_dir():
            raise NotADirectoryError(f"Configured context path is not a folder: {path}")
        return path

    def _resolve_filters(self, request: dict[str, Any]) -> dict[str, Any]:
        return {
            "datasource_name": self._string_or_empty(
                self._resolve_request_value(request, "datasource_name")
            ),
            "connection_name": self._string_or_empty(
                self._resolve_request_value(request, "connection_name")
            ),
            "file_name_contains": self._string_or_empty(
                self._resolve_request_value(request, "file_name_contains")
            ),
            "content_contains": self._string_or_empty(
                self._resolve_request_value(request, "content_contains")
            ),
            "context_scope": self._normalize_context_scope(
                self._resolve_request_value(request, "context_scope")
                or self.default_context_scope
            ),
            "sort_order": self._normalize_sort_order(
                self._resolve_request_value(request, "sort_order")
            ),
            "max_entries": self._coerce_int(
                self._resolve_request_value(request, "max_entries"),
                default=self.default_max_entries,
                minimum=0,
            ),
            "write_context_file": self._coerce_bool(
                self._resolve_request_value(request, "write_context_file"),
                default=self.default_write_context_file,
            ),
        }

    def _resolve_request_value(self, request: dict[str, Any], key: str) -> Any:
        value = request.get(key)
        if value not in (None, ""):
            return value
        conn = getattr(self, "_connection", {}) or {}
        value = conn.get(key)
        if value not in (None, ""):
            return value
        value = self.params.get(key)
        if value not in (None, ""):
            return value
        return None

    def _resolve_time_window(
        self, request: dict[str, Any]
    ) -> tuple[datetime | None, datetime | None, str]:
        explicit_start = self._resolve_request_value(request, "start_timestamp")
        explicit_end = self._resolve_request_value(request, "end_timestamp")
        if explicit_start not in (None, "") or explicit_end not in (None, ""):
            start_dt = (
                self._parse_timestamp(explicit_start, is_end=False)
                if explicit_start not in (None, "")
                else None
            )
            end_dt = (
                self._parse_timestamp(explicit_end, is_end=True)
                if explicit_end not in (None, "")
                else None
            )
            if start_dt and end_dt and start_dt > end_dt:
                raise ValueError(
                    "start_timestamp must be less than or equal to end_timestamp."
                )
            return start_dt, end_dt, "custom"

        preset = self._normalize_date_preset(
            self._resolve_request_value(request, "date_preset")
            or self.default_date_preset
        )
        return self._time_window_from_preset(preset)

    def _time_window_from_preset(
        self, preset: str
    ) -> tuple[datetime | None, datetime | None, str]:
        now = datetime.now()
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        if preset == "today":
            return today_start, now, preset
        if preset == "yesterday":
            start = today_start - timedelta(days=1)
            end = today_start - timedelta(seconds=1)
            return start, end, preset
        if preset == "week_ago":
            start = today_start - timedelta(days=7)
            end = start + timedelta(days=1) - timedelta(seconds=1)
            return start, end, preset
        if preset == "this_week":
            start = today_start - timedelta(days=today_start.weekday())
            return start, now, preset
        if preset == "last_week":
            this_week_start = today_start - timedelta(days=today_start.weekday())
            start = this_week_start - timedelta(days=7)
            end = this_week_start - timedelta(seconds=1)
            return start, end, preset
        if preset == "last_7_days":
            start = today_start - timedelta(days=6)
            return start, now, preset
        if preset == "last_24_hours":
            return now - timedelta(hours=24), now, preset
        if preset in {"all", "custom"}:
            return None, None, preset
        raise ValueError(f"Unsupported date_preset '{preset}'.")

    def _parse_timestamp(self, value: Any, *, is_end: bool) -> datetime:
        if isinstance(value, datetime):
            parsed = value
        elif isinstance(value, (int, float)):
            parsed = self._parse_epoch_timestamp(value)
        else:
            text = str(value or "").strip()
            if not text:
                raise ValueError("Timestamp value is empty.")
            if text.isdigit():
                if len(text) == 14:
                    parsed = datetime.strptime(text, "%Y%m%d%H%M%S")
                elif len(text) == 8:
                    parsed = datetime.strptime(text, "%Y%m%d")
                    if is_end:
                        parsed += timedelta(days=1) - timedelta(seconds=1)
                elif len(text) in {10, 13}:
                    parsed = self._parse_epoch_timestamp(int(text))
                else:
                    raise ValueError("Unsupported numeric timestamp format.")
            else:
                parsed = self._parse_text_timestamp(text, is_end=is_end)
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone().replace(tzinfo=None)
        return parsed

    def _parse_epoch_timestamp(self, value: int | float) -> datetime:
        epoch_value = float(value)
        if epoch_value > 1_000_000_000_000:
            epoch_value /= 1000.0
        return datetime.fromtimestamp(epoch_value)

    def _parse_text_timestamp(self, text: str, *, is_end: bool) -> datetime:
        normalized = text.replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(normalized)
            if parsed.tzinfo is None and len(text) <= 10 and is_end:
                parsed += timedelta(days=1) - timedelta(seconds=1)
            return parsed
        except ValueError:
            pass
        patterns = [
            ("%Y-%m-%d %H:%M:%S", False),
            ("%Y_%m_%d %H:%M:%S", False),
            ("%Y/%m/%d %H:%M:%S", False),
            ("%Y-%m-%d %H:%M", False),
            ("%Y_%m_%d %H:%M", False),
            ("%Y/%m/%d %H:%M", False),
            ("%Y-%m-%d", True),
            ("%Y_%m_%d", True),
            ("%Y/%m/%d", True),
        ]
        for pattern, date_only in patterns:
            try:
                parsed = datetime.strptime(text, pattern)
                if date_only and is_end:
                    parsed += timedelta(days=1) - timedelta(seconds=1)
                return parsed
            except ValueError:
                continue
        raise ValueError(f"Unsupported timestamp '{text}'.")

    def _select_candidate_files(
        self,
        *,
        context_dir: Path,
        context_scope: str,
        start_dt: datetime | None,
        end_dt: datetime | None,
    ) -> list[tuple[Path, dict[str, Any]]]:
        candidates: list[tuple[Path, dict[str, Any]]] = []
        for file_path in sorted(context_dir.iterdir()):
            if not file_path.is_file() or file_path.suffix.lower() != ".json":
                continue

            file_meta = self._inspect_context_file(file_path)
            if context_scope != "all" and file_meta["source_kind"] != context_scope:
                continue

            effective_dt = file_meta["timestamp_dt"] or datetime.fromtimestamp(
                file_path.stat().st_mtime
            )
            if start_dt and effective_dt < start_dt:
                continue
            if end_dt and effective_dt > end_dt:
                continue

            candidates.append((file_path, file_meta))
        return candidates

    def _inspect_context_file(self, file_path: Path) -> dict[str, Any]:
        stem = file_path.stem
        timestamp_dt = None
        remainder = stem

        if len(stem) > 20 and stem[:19].count("_") == 5 and stem[19] == "-":
            try:
                timestamp_dt = datetime.strptime(stem[:19], "%Y_%m_%d_%H_%M_%S")
                remainder = stem[20:]
            except ValueError:
                timestamp_dt = None

        source_kind = "misc"
        file_label = remainder
        if remainder.endswith("-context"):
            source_kind = "context"
            file_label = remainder[: -len("-context")]
        elif remainder.endswith("-output"):
            source_kind = "output"
            file_label = remainder[: -len("-output")]

        datasource_name, connection_name = self._split_file_label(file_label)
        return {
            "source_kind": source_kind,
            "file_label": file_label,
            "datasource_name": datasource_name,
            "connection_name": connection_name,
            "timestamp_dt": timestamp_dt,
        }

    def _split_file_label(self, file_label: Any) -> tuple[str, str]:
        label = self._string_or_empty(file_label)
        if not label:
            return "", ""
        if "-" not in label:
            return label, ""
        datasource_name, connection_name = label.split("-", 1)
        return datasource_name.strip(), connection_name.strip()

    def _collect_entries(
        self,
        *,
        files: list[tuple[Path, dict[str, Any]]],
        start_dt: datetime | None,
        end_dt: datetime | None,
        datasource_filter: str,
        connection_filter: str,
        file_name_filter: str,
        content_filter: str,
        sort_order: str,
    ) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        for file_path, file_meta in files:
            entry = self._read_context_file(file_path, file_meta)
            if not entry:
                continue
            if not self._entry_matches_filters(
                entry=entry,
                start_dt=start_dt,
                end_dt=end_dt,
                datasource_filter=datasource_filter,
                connection_filter=connection_filter,
                file_name_filter=file_name_filter,
                content_filter=content_filter,
            ):
                continue
            entries.append(entry)

        entries.sort(
            key=lambda item: (
                item["_timestamp_dt"],
                item["source_file"].lower(),
            ),
            reverse=sort_order == "desc",
        )
        return entries

    def _read_context_file(
        self,
        file_path: Path,
        file_meta: dict[str, Any],
    ) -> dict[str, Any] | None:
        try:
            with open(file_path, "r", encoding="utf-8", errors="replace") as handle:
                payload = json.load(handle)
        except Exception as exc:
            BBLogger.log(f"Failed reading context file {file_path}: {exc}")
            return None

        modified_dt = datetime.fromtimestamp(file_path.stat().st_mtime)
        effective_dt = file_meta["timestamp_dt"] or modified_dt
        payload_meta = self._extract_payload_metadata(payload)

        datasource_name = (
            payload_meta["datasource_name"] or file_meta["datasource_name"]
        )
        connection_name = (
            payload_meta["connection_name"] or file_meta["connection_name"]
        )

        return {
            "timestamp": effective_dt.strftime("%Y%m%d%H%M%S"),
            "timestamp_iso": effective_dt.isoformat(timespec="seconds"),
            "time_source": "filename" if file_meta["timestamp_dt"] else "modified",
            "modified_at": modified_dt.isoformat(timespec="seconds"),
            "datasource_name": datasource_name,
            "connection_name": connection_name,
            "payload_type": payload_meta["payload_type"],
            "payload_keys": payload_meta["payload_keys"],
            "source_kind": str(file_meta.get("source_kind") or ""),
            "file_label": str(file_meta.get("file_label") or ""),
            "source_file": file_path.name,
            "source_path": str(file_path.resolve()),
            "source_size_bytes": int(file_path.stat().st_size),
            "summary": self._summarize_payload(payload),
            "payload": payload,
            "_timestamp_dt": effective_dt,
        }

    def _extract_payload_metadata(self, payload: Any) -> dict[str, Any]:
        datasource_name = ""
        connection_name = ""
        payload_type = ""
        payload_keys: list[str] = []

        if isinstance(payload, dict):
            payload_keys = sorted(str(key) for key in payload.keys())
            datasource_name = self._string_or_empty(
                payload.get("datasource_name")
                or payload.get("plugin_name")
                or payload.get("source_datasource")
            )
            connection_name = self._string_or_empty(
                payload.get("connection_name") or payload.get("source_connection")
            )
            query = payload.get("query")
            if isinstance(query, dict):
                if not datasource_name:
                    datasource_name = self._string_or_empty(query.get("datasource_name"))
                if not connection_name:
                    connection_name = self._string_or_empty(
                        query.get("connection_name")
                    )
            payload_type = self._string_or_empty(
                payload.get("type")
                or payload.get("event_type")
                or payload.get("status")
                or payload.get("error_type")
            )
        elif isinstance(payload, list):
            payload_type = "list"
        elif payload is not None:
            payload_type = type(payload).__name__

        return {
            "datasource_name": datasource_name,
            "connection_name": connection_name,
            "payload_type": payload_type,
            "payload_keys": payload_keys,
        }

    def _entry_matches_filters(
        self,
        *,
        entry: dict[str, Any],
        start_dt: datetime | None,
        end_dt: datetime | None,
        datasource_filter: str,
        connection_filter: str,
        file_name_filter: str,
        content_filter: str,
    ) -> bool:
        timestamp_dt = entry["_timestamp_dt"]
        if start_dt and timestamp_dt < start_dt:
            return False
        if end_dt and timestamp_dt > end_dt:
            return False
        if datasource_filter and not self._datasource_matches(
            entry["datasource_name"], datasource_filter
        ):
            return False
        if connection_filter and not self._contains_value(
            entry["connection_name"], connection_filter
        ):
            return False
        if file_name_filter and not self._contains_value(
            entry["source_file"], file_name_filter
        ):
            return False
        if content_filter:
            payload_text = json.dumps(
                entry["payload"],
                ensure_ascii=False,
                sort_keys=True,
                default=str,
            )
            if not self._contains_value(payload_text, content_filter):
                return False
        return True

    def _render_text_output(
        self,
        *,
        entries: list[dict[str, Any]],
        total_count: int,
        start_dt: datetime | None,
        end_dt: datetime | None,
        resolved_preset: str,
        filters: dict[str, Any],
        files_scanned: int,
    ) -> str:
        lines = [
            "Subjective Context Query",
            f"preset: {resolved_preset}",
            (
                f"range: {self._format_output_timestamp(start_dt) or 'unbounded'}"
                f" -> {self._format_output_timestamp(end_dt) or 'unbounded'}"
            ),
            f"context_scope: {filters['context_scope']}",
            f"datasource_name: {filters['datasource_name'] or '*'}",
            f"connection_name: {filters['connection_name'] or '*'}",
            f"file_name_contains: {filters['file_name_contains'] or '*'}",
            f"content_contains: {filters['content_contains'] or '*'}",
            f"files_scanned: {files_scanned}",
            f"matched_entries: {total_count}",
            "",
        ]
        if not entries:
            lines.append("No context files matched the request.")
            return "\n".join(lines)

        for entry in entries:
            lines.append(
                f"{entry['timestamp_iso']} | {entry['source_kind']} | "
                f"{entry['datasource_name'] or '*'} | "
                f"{entry['connection_name'] or '*'} | "
                f"{entry['source_file']} | {entry['summary']}"
            )
        return "\n".join(lines)

    def _write_context_file(
        self,
        *,
        entries: list[dict[str, Any]],
        total_count: int,
        start_dt: datetime | None,
        end_dt: datetime | None,
        resolved_preset: str,
        filters: dict[str, Any],
        files_scanned: int,
        text_output: str,
    ) -> str:
        output_dir = str(getattr(self, "_config", {}).get("output_dir") or "").strip()
        if not output_dir:
            return ""

        target_dir = Path(output_dir).expanduser().resolve()
        target_dir.mkdir(parents=True, exist_ok=True)

        label_parts = ["contexts"]
        if filters["datasource_name"]:
            label_parts.append(
                self._sanitize_filename_component(filters["datasource_name"])
            )
        if filters["connection_name"]:
            label_parts.append(
                self._sanitize_filename_component(filters["connection_name"])
            )
        file_label = "-".join(part for part in label_parts if part) or "contexts"
        context_path = target_dir / (
            f"{datetime.now().strftime('%Y_%m_%d_%H_%M_%S')}-"
            f"{file_label}-context.json"
        )

        payload = {
            "type": "contexts",
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "query": {
                "preset": resolved_preset,
                "start_timestamp": self._format_output_timestamp(start_dt),
                "end_timestamp": self._format_output_timestamp(end_dt),
                "datasource_name": filters["datasource_name"],
                "connection_name": filters["connection_name"],
                "file_name_contains": filters["file_name_contains"],
                "content_contains": filters["content_contains"],
                "context_scope": filters["context_scope"],
            },
            "summary": {
                "count": len(entries),
                "total_count": total_count,
                "files_scanned": files_scanned,
            },
            "text": text_output,
            "contexts": entries,
        }

        with open(context_path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, ensure_ascii=False)
        return str(context_path)

    def _summarize_payload(self, payload: Any) -> str:
        if isinstance(payload, dict):
            for key in ("message", "notification_text", "text", "response"):
                value = payload.get(key)
                text = self._string_or_empty(value)
                if text:
                    return self._truncate_text(text, limit=160)
            if payload:
                preview_keys = ", ".join(sorted(str(key) for key in payload.keys())[:8])
                return f"keys: {preview_keys}"
            return "empty object"
        if isinstance(payload, list):
            return f"list[{len(payload)}]"
        return self._truncate_text(str(payload), limit=160) or "empty value"

    def _datasource_matches(self, current_value: Any, filter_value: str) -> bool:
        normalized_current = self._normalize_datasource_token(current_value)
        normalized_filter = self._normalize_datasource_token(filter_value)
        if not normalized_filter:
            return True
        return normalized_filter in normalized_current

    def _normalize_datasource_token(self, value: Any) -> str:
        text = self._string_or_empty(value)
        if text.startswith("Subjective"):
            text = text[len("Subjective") :]
        for suffix in (
            "RealTimeDataSource",
            "OnDemandDataSource",
            "PipelineDataSource",
            "DataSource",
        ):
            if text.endswith(suffix):
                text = text[: -len(suffix)]
        return "".join(ch.lower() for ch in text if ch.isalnum())

    def _contains_value(self, current_value: Any, filter_value: str) -> bool:
        current_text = self._string_or_empty(current_value).lower()
        filter_text = self._string_or_empty(filter_value).lower()
        if not filter_text:
            return True
        return filter_text in current_text

    def _empty_result(self) -> dict[str, Any]:
        return {
            "success": False,
            "status": "error",
            "message": "",
            "error": "",
            "count": 0,
            "total_count": 0,
            "files_scanned": 0,
            "start_timestamp": "",
            "end_timestamp": "",
            "datasource_name": "",
            "connection_name": "",
            "context_scope": "",
            "context_file_path": "",
            "text": "",
            "contexts": [],
        }

    @classmethod
    def _default_context_dir(cls) -> str:
        for env_key in ("CONTEXT_PATH", "CONTEXT_DIR"):
            env_value = cls._normalize_path(os.environ.get(env_key, ""))
            if env_value:
                return env_value

        for config_key in ("CONTEXT_PATH", "context_dir", "CONTEXT_DIR"):
            config_path = cls._normalize_path(cls._safe_get_config_value(config_key))
            if config_path:
                return config_path

        userdata_path = (
            cls._safe_get_config_value("USERDATA_PATH")
            or os.environ.get("USERDATA_PATH", "")
        )
        normalized_userdata = cls._normalize_path(userdata_path)
        if normalized_userdata:
            return cls._normalize_path(
                os.path.join(normalized_userdata, "com_subjective_context")
            )

        return cls._normalize_path(
            os.path.join(
                "~",
                ".Subjective",
                "com_subjective_userdata",
                "com_subjective_context",
            )
        )

    @staticmethod
    def _safe_get_config_value(key: str) -> Any:
        try:
            return BBConfig.get(key)
        except Exception:
            return None

    @staticmethod
    def _normalize_path(path_value: Any) -> str:
        text = str(path_value or "").strip()
        if not text:
            return ""
        text = os.path.expandvars(os.path.expanduser(text))
        if not os.path.isabs(text):
            text = os.path.abspath(text)
        return os.path.normpath(text)

    @staticmethod
    def _string_or_empty(value: Any) -> str:
        return str(value or "").strip()

    @staticmethod
    def _coerce_bool(value: Any, *, default: bool) -> bool:
        if value in (None, ""):
            return default
        if isinstance(value, bool):
            return value
        normalized = str(value).strip().lower()
        if normalized in BOOLEAN_TRUE:
            return True
        if normalized in BOOLEAN_FALSE:
            return False
        return bool(value)

    @staticmethod
    def _coerce_int(value: Any, *, default: int, minimum: int = 0) -> int:
        if value in (None, ""):
            return default
        coerced = int(value)
        if coerced < minimum:
            raise ValueError(
                f"Expected an integer greater than or equal to {minimum}."
            )
        return coerced

    @staticmethod
    def _normalize_date_preset(value: Any) -> str:
        preset = str(value or "today").strip().lower()
        return preset if preset in DATE_PRESET_OPTIONS else "today"

    @staticmethod
    def _normalize_context_scope(value: Any) -> str:
        scope = str(value or "all").strip().lower()
        return scope if scope in CONTEXT_SCOPE_OPTIONS else "all"

    @staticmethod
    def _normalize_sort_order(value: Any) -> str:
        order = str(value or "desc").strip().lower()
        return order if order in SORT_ORDER_OPTIONS else "desc"

    @staticmethod
    def _format_output_timestamp(value: datetime | None) -> str:
        return value.isoformat(timespec="seconds") if value else ""

    @staticmethod
    def _sanitize_filename_component(value: str) -> str:
        cleaned = "".join(
            ch if ch.isalnum() or ch in ("-", "_") else "_"
            for ch in str(value or "")
        )
        return cleaned.strip("._-") or "contexts"

    @staticmethod
    def _truncate_text(text: str, *, limit: int) -> str:
        if len(text) <= limit:
            return text
        return text[: limit - 3].rstrip() + "..."
