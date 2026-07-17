import importlib
import inspect
import json
from dataclasses import asdict, is_dataclass
from pathlib import Path
from types import SimpleNamespace

import pytest

from influencer_marketing_system.shared.utils import read_jsonl


ADAPTER_MODULE = "influencer_marketing_system.scripts.import_last30days_evidence"


def _adapter():
    return pytest.importorskip(
        ADAPTER_MODULE,
        reason="optional last30days adapter has not landed in this worktree yet",
    )


def _require_func(module, *names):
    for name in names:
        func = getattr(module, name, None)
        if callable(func):
            return func
    pytest.fail(f"{ADAPTER_MODULE} must expose one of: {', '.join(names)}")


def _call_with_supported_kwargs(func, **kwargs):
    signature = inspect.signature(func)
    if any(
        param.kind == inspect.Parameter.VAR_KEYWORD
        for param in signature.parameters.values()
    ):
        return func(**kwargs)
    accepted = {
        name: value
        for name, value in kwargs.items()
        if name in signature.parameters
    }
    if accepted:
        return func(**accepted)

    required_positional = [
        param
        for param in signature.parameters.values()
        if param.default is inspect._empty
        and param.kind
        in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
    ]
    if len(required_positional) == 1:
        return func(kwargs["source_path"])
    if len(required_positional) == 2:
        return func(kwargs["source_path"], kwargs["data_root"])
    return func()


def _write_fixture(path: Path, items: list[dict]):
    by_source: dict[str, list[dict]] = {}
    for item in items:
        by_source.setdefault(str(item.get("source") or "unknown"), []).append(item)
    path.write_text(
        json.dumps(
            {
                "topic": "Lumos bike helmet market voice",
                "generated_at": "2026-07-09T09:00:00",
                "sources": ["youtube", "instagram", "tiktok"],
                "items_by_source": by_source,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return path


def _source_item(**overrides):
    item = {
        "source_item_id": "yt_helmet_review_1",
        "item_id": "yt_helmet_review_1",
        "source": "youtube",
        "platform": "youtube",
        "creator_id": "youtube_city_rider",
        "creator_name": "City Rider",
        "author": "City Rider",
        "title": "Lumos Ultra helmet night ride review",
        "url": "https://www.youtube.com/watch?v=lumos-review-1&utm_source=last30days",
        "published_at": "2026-07-01",
        "engagement": {
            "views": 12_500,
            "likes": 860,
            "comments": 44,
            "shares": 19,
        },
        "content_type": "review",
        "metadata": {"query": "Lumos bike helmet"},
        "collected_at": "2026-07-09T09:00:00",
        "date_confidence": "high",
    }
    item.update(overrides)
    return item


def _as_dict(value):
    if hasattr(value, "to_dict"):
        return value.to_dict()
    if is_dataclass(value):
        return asdict(value)
    return dict(value)


def _parsed_rows(module, source_path):
    parse_func = _require_func(
        module,
        "parse_source_items",
        "load_source_items",
        "parse_last30days_json",
        "parse_last30days_source_items",
    )
    rows = _call_with_supported_kwargs(
        parse_func,
        source_path=source_path,
        path=source_path,
        input_path=source_path,
        evidence_path=source_path,
        json_path=source_path,
    )
    return [_as_dict(row) for row in rows]


def _run_import(module, source_path, data_root):
    for name in (
        "import_last30days_evidence",
        "import_evidence",
        "build_content_metrics_from_last30days",
    ):
        import_func = getattr(module, name, None)
        if callable(import_func):
            return _call_with_supported_kwargs(
                import_func,
                source_path=source_path,
                path=source_path,
                input_path=source_path,
                evidence_path=source_path,
                json_path=source_path,
                data_root=data_root,
                output_root=data_root,
            )

    parse_func = _require_func(module, "parse_last30days_json")
    append_func = _require_func(module, "append_content_metrics")
    metrics = parse_func(source_path)
    return append_func(data_root, metrics)


def test_parse_source_items_maps_provenance_and_quality_flags(tmp_path):
    module = _adapter()
    source_path = _write_fixture(tmp_path / "last30days.json", [_source_item()])

    rows = _parsed_rows(module, source_path)

    assert len(rows) == 1
    row = rows[0]
    assert row["creator_id"] == "youtube_city_rider"
    assert row["platform"] == "youtube"
    assert row["title"] == "Lumos Ultra helmet night ride review"
    assert row["url"].startswith("https://www.youtube.com/watch?v=lumos-review-1")
    assert row["published_at"] == "2026-07-01"
    assert row["views"] == 12_500
    assert row["likes"] == 860
    assert row["comments"] == 44
    assert row["engagement_rate"] == 6.88
    flags = row.get("data_quality_flags", [])
    assert "missing_published_at" not in flags
    assert "missing_views" not in flags
    assert "missing_likes" not in flags
    assert "last30days.json" in str(row.get("source_file") or row.get("provenance") or "")


def test_import_duplicate_url_is_idempotent(tmp_path):
    module = _adapter()
    data_root = tmp_path / "data"
    source_path = _write_fixture(
        tmp_path / "last30days.json",
        [
            _source_item(source_item_id="yt_1"),
            _source_item(source_item_id="yt_1_duplicate", item_id="yt_1_duplicate", title="Duplicate repost"),
        ],
    )

    _run_import(module, source_path, data_root)
    _run_import(module, source_path, data_root)

    rows = read_jsonl(data_root / "raw" / "content_metrics.jsonl")
    assert len(rows) == 1
    assert rows[0]["url"].startswith("https://www.youtube.com/watch?v=lumos-review-1")


def test_missing_publish_and_engagement_fields_become_quality_flags(tmp_path):
    module = _adapter()
    source_path = _write_fixture(
        tmp_path / "last30days_missing_fields.json",
        [
            _source_item(
                source="instagram",
                platform="instagram",
                source_item_id="ig_missing_metrics",
                creator_id="instagram_city_rider",
                title="Lumos commute reel",
                url="https://www.instagram.com/reel/missingmetrics/",
                published_at=None,
                engagement={},
                date_confidence="low",
            )
        ],
    )

    row = _parsed_rows(module, source_path)[0]

    assert row.get("published_at") in ("", None)
    assert row.get("views") is None
    assert row.get("likes") is None
    flags = set(row.get("data_quality_flags", []))
    assert {"missing_published_at", "missing_views", "missing_likes"} <= flags
    assert "low_performance" not in flags


def test_diagnose_reports_unavailable_when_runtime_or_script_missing(tmp_path, monkeypatch):
    module = _adapter()
    diagnose = next(
        (
            getattr(module, name)
            for name in (
                "run_last30days_diagnose",
                "diagnose_last30days_runtime",
                "diagnose_last30days",
                "diagnose",
            )
            if callable(getattr(module, name, None))
        ),
        None,
    )
    if diagnose is None:
        pytest.skip("adapter does not expose a diagnose function")

    missing_python = tmp_path / "missing-python"
    missing_script = tmp_path / "missing-last30days.py"
    monkeypatch.setattr(module, "LAST30DAYS_PYTHON", missing_python, raising=False)
    monkeypatch.setattr(module, "LAST30DAYS_SCRIPT", missing_script, raising=False)

    result = _call_with_supported_kwargs(
        diagnose,
        python_bin=missing_python,
        python_path=missing_python,
        script_path=missing_script,
        last30days_script=missing_script,
    )

    assert isinstance(result, dict)
    assert result.get("available") is False or result.get("status") == "unavailable"
    message = " ".join(str(value) for value in result.values()).lower()
    assert "missing" in message or "not found" in message or "unavailable" in message


def test_diagnose_tolerates_stdout_logs_before_json(tmp_path, monkeypatch):
    module = _adapter()
    diagnose = _require_func(module, "run_last30days_diagnose")
    script_path = tmp_path / "last30days.py"
    script_path.write_text("# fixture\n", encoding="utf-8")

    def fake_run(*args, **kwargs):
        return SimpleNamespace(
            returncode=0,
            stdout='[last30days] checking sources\n{"available_sources":["reddit"],"status":"available"}\n',
            stderr="",
        )

    monkeypatch.setattr(module.subprocess, "run", fake_run)

    result = diagnose(python_executable="/tmp/python3.12", script_path=script_path)

    assert result["status"] == "available"
    assert result["available_sources"] == ["reddit"]
