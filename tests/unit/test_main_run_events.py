"""``--event`` 非交互入口的结果汇总与退出码测试。"""

from __future__ import annotations

from pathlib import Path

from mihoyo_toolkit.__main__ import _run_event_har, _run_event_repair, _run_events
from mihoyo_toolkit.core.models import EventMeta
from mihoyo_toolkit.scrapers.events import (
    EventBatchResult,
    EventRepairReport,
    EventRunResult,
    EventSnapshot,
)

EVENT = "e20261204album"


def _snapshot() -> EventSnapshot:
    return EventSnapshot(
        meta=EventMeta(
            event_id=EVENT,
            source="browser",
            fetched_at="2026-12-08 01:00:00",
            next_open_at=1800014400,
        ),
        chapters=[],
    )


def test_run_events_success_prints_per_event_summary(monkeypatch, capsys) -> None:
    seen: list[tuple[list[str], bool]] = []

    def fake_run_events(ids: list[str], *, use_http: bool = False) -> EventBatchResult:
        seen.append((ids, use_http))
        return EventBatchResult([EventRunResult(event_id=EVENT, snapshot=_snapshot())])

    monkeypatch.setattr("mihoyo_toolkit.scrapers.events.run_events", fake_run_events)
    assert _run_events(f"{EVENT}, other", use_http=True) == 0
    assert seen == [([EVENT, "other"], True)]
    out = capsys.readouterr().out
    assert "[OK]" in out
    assert "[e20261204album]" in out
    assert "来源 browser" in out
    assert "2027-01-15" in out
    assert "成功 1 个，失败 0 个" in out


def test_run_events_all_empty_returns_failure(monkeypatch, capsys) -> None:
    monkeypatch.setattr(
        "mihoyo_toolkit.scrapers.events.run_all_events",
        lambda use_http=False: EventBatchResult([]),
    )
    assert _run_events("all") == 1
    assert "未配置启用的活动" in capsys.readouterr().out


def test_run_events_batch_failure_returns_nonzero(monkeypatch, capsys) -> None:
    batch = EventBatchResult(
        [
            EventRunResult(event_id="good", snapshot=_snapshot()),
            EventRunResult(
                event_id="bad",
                error_type="ScraperError",
                error="boom",
            ),
        ]
    )
    monkeypatch.setattr(
        "mihoyo_toolkit.scrapers.events.run_events",
        lambda ids, use_http=False: batch,
    )
    assert _run_events("good,bad") == 1
    out = capsys.readouterr().out
    assert "[FAIL] [bad] ScraperError: boom" in out
    assert "成功 1 个，失败 1 个" in out


def test_run_event_har_reports_offline_import(monkeypatch, capsys) -> None:
    monkeypatch.setattr(
        "mihoyo_toolkit.scrapers.events.import_event_har",
        lambda event_id, har_path: EventSnapshot(
            meta=EventMeta(event_id=event_id, source="har", fetched_at="2026-12-08 00:10:02"),
            chapters=[],
        ),
    )
    assert _run_event_har(EVENT, "x.har") == 0
    out = capsys.readouterr().out
    assert "[离线导入]" in out
    assert "来源 har" in out


def test_run_event_repair_reports_backup_and_missing(monkeypatch, capsys) -> None:
    report = EventRepairReport(
        checked=3,
        updated=2,
        missing_files=["event/1/icon"],
        backup_path=Path("data/backups/toolkit/backup.db"),
    )
    monkeypatch.setattr(
        "mihoyo_toolkit.scrapers.events.repair_event_data",
        lambda: report,
    )
    assert _run_event_repair() == 1
    out = capsys.readouterr().out
    assert "[备份]" in out
    assert "检查 3 条，更新 2 条，缺失本地文件 1 条" in out
    assert "event/1/icon" in out
