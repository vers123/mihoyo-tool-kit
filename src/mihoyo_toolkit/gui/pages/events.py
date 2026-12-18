"""活动页 GUI：活动清单、按活动抓取/导出与资源元数据修复。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from ...core import get_settings
from ...scrapers.events import (
    EventBatchResult,
    EventRepairReport,
    export_event,
    format_run_result,
    format_ts,
    load_snapshot_from_db,
    repair_event_data,
    run_events,
)
from ..models import GenericTableModel
from .base import BasePage


@dataclass(frozen=True, slots=True)
class EventRow:
    """活动清单表格的一行。"""

    event_id: str
    enabled: bool
    parser: str
    source: str
    fetched_at: str
    chapters: int
    assets: int
    next_open: str
    page_url: str


def _load_event_rows() -> list[EventRow]:
    rows: list[EventRow] = []
    for source in get_settings().sources.events:
        snapshot = load_snapshot_from_db(source.id)
        if snapshot is None:
            rows.append(
                EventRow(
                    event_id=source.id,
                    enabled=source.enabled,
                    parser=source.parser,
                    source="-",
                    fetched_at="-",
                    chapters=0,
                    assets=0,
                    next_open="-",
                    page_url=source.url,
                )
            )
            continue
        meta = snapshot.meta
        rows.append(
            EventRow(
                event_id=source.id,
                enabled=source.enabled,
                parser=source.parser,
                source=meta.source,
                fetched_at=meta.fetched_at or "-",
                chapters=len(snapshot.chapters),
                assets=snapshot.asset_count,
                next_open=format_ts(meta.next_open_at) or "-",
                page_url=source.url,
            )
        )
    return rows


def _fetch_events(event_ids: list[str]) -> EventBatchResult:
    def report_progress(message: str) -> None:
        # 每次写入都会经过 _SignalStream：既刷新进度行，也检查 GUI 取消请求。
        print(f"\r{message}", end="", flush=True)

    batch = run_events(event_ids, on_progress=report_progress)
    for result in batch.results:
        print(format_run_result(result))
    print(f"[汇总] 成功 {len(batch.snapshots)} 个，失败 {len(batch.failures)} 个")
    return batch


def _export_events(event_ids: list[str]) -> int:
    written = 0
    for event_id in event_ids:
        paths = export_event(event_id)
        if paths:
            written += len(paths)
            print(f"[OK] [{event_id}] 已重新生成 {len(paths)} 个文件")
        else:
            print(f"[INFO] [{event_id}] 数据库暂无数据，跳过")
    return written


def _repair_events() -> EventRepairReport:
    report = repair_event_data()
    if report.backup_path is not None:
        print(f"[备份] {report.backup_path}")
    print(
        f"[修复] 检查 {report.checked} 条，更新 {report.updated} 条，"
        f"缺失本地文件 {len(report.missing_files)} 条"
    )
    for missing in report.missing_files:
        print(f"  - {missing}")
    return report


class EventsPage(BasePage):
    """活动页抓取、离线导出与元数据修复。"""

    HEADERS: ClassVar[list[str]] = [
        "活动 ID",
        "配置",
        "解析器",
        "数据来源",
        "抓取时间",
        "章节",
        "资源",
        "下次开放",
    ]

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._setup_ui()

    # ------------------------------------------------------------------ #
    #  界面
    # ------------------------------------------------------------------ #
    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(10)

        layout.addWidget(
            self.make_header(
                "活动页",
                "实时抓取 act.mihoyo.com 活动页；登录态仅使用 MIHOYO_EVENT_TOKEN，不自动回退旧 HAR",
            )
        )

        self.event_model = GenericTableModel(
            self.HEADERS,
            _load_event_rows,
            [
                lambda row: row.event_id,
                lambda row: "启用" if row.enabled else "停用",
                lambda row: row.parser,
                lambda row: row.source,
                lambda row: row.fetched_at,
                lambda row: row.chapters,
                lambda row: row.assets,
                lambda row: row.next_open,
            ],
        )
        self.table_model = self.event_model
        self.table = self.make_table(self.table_model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        layout.addWidget(self.table, 1)

        hint = QLabel(
            "离线解析已有 HAR 请使用命令：mihoyo-toolkit --event-har <活动ID> <HAR文件>；"
            "修复元数据会先备份数据库。"
        )
        hint.setObjectName("pageSubtitle")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.btn_fetch_selected = self.make_button(
            "抓取选中", self._run_fetch_selected, kind="primary"
        )
        self.btn_fetch_all = self.make_button("抓取全部启用", self._run_fetch_all)
        self.btn_export_selected = self.make_button("重新导出选中", self._run_export_selected)
        self.btn_repair = self.make_button("修复资源元数据", self._run_repair)
        self.btn_refresh = self.make_button("刷新清单", self._refresh_list)

        row = QHBoxLayout()
        row.setSpacing(8)
        for button in (
            self.btn_fetch_selected,
            self.btn_fetch_all,
            self.btn_export_selected,
            self.btn_repair,
            self.btn_refresh,
        ):
            row.addWidget(button)
        row.addStretch()
        layout.addLayout(row)

        layout.addLayout(self.make_stop_row())
        layout.addWidget(self.progress)

        self.register_buttons(
            self.btn_fetch_selected,
            self.btn_fetch_all,
            self.btn_export_selected,
            self.btn_repair,
            self.btn_refresh,
        )
        self._refresh_list()

    # ------------------------------------------------------------------ #
    #  选择与刷新
    # ------------------------------------------------------------------ #
    def _selected_event_ids(self) -> list[str]:
        """返回当前选中行对应的活动 ID；未选中时回退到当前行。"""
        selection = self.table.selectionModel()
        indexes = selection.selectedRows() if selection is not None else []
        if not indexes:
            current = self.table.currentIndex()
            if current.isValid():
                indexes = [current]
        rows = self.event_model.rows
        result: list[str] = []
        for index in indexes:
            row = index.row()
            if 0 <= row < len(rows):
                result.append(rows[row].event_id)
        return result

    def _refresh_list(self) -> None:
        count = self.event_model.reload()
        if self.event_model.last_error:
            self.log_message.emit(f"[WARN] 活动清单加载失败：{self.event_model.last_error}")
        else:
            self.log_message.emit(f"[INFO] 活动清单共 {count} 个活动")

    # ------------------------------------------------------------------ #
    #  动作
    # ------------------------------------------------------------------ #
    def _run_fetch_selected(self) -> None:
        event_ids = self._selected_event_ids()
        if not event_ids:
            self.log_message.emit("[WARN] 请先在表格中选择一个活动")
            return
        self.run_task(lambda: _fetch_events(event_ids), "抓取活动页")

    def _run_fetch_all(self) -> None:
        event_ids = [source.id for source in get_settings().sources.events if source.enabled]
        if not event_ids:
            self.log_message.emit("[WARN] config.toml 中未配置启用的活动")
            return
        self.run_task(lambda: _fetch_events(event_ids), "抓取全部启用活动")

    def _run_export_selected(self) -> None:
        event_ids = self._selected_event_ids()
        if not event_ids:
            self.log_message.emit("[WARN] 请先在表格中选择一个活动")
            return
        self.run_task(lambda: _export_events(event_ids), "重新导出活动")

    def _run_repair(self) -> None:
        self.run_task(_repair_events, "修复活动资源元数据")

    # ------------------------------------------------------------------ #
    #  结果
    # ------------------------------------------------------------------ #
    def _on_task_finished(self, result: object) -> None:
        super()._on_task_finished(result)
        if isinstance(result, EventBatchResult):
            self.progress.finish(f"完成：成功 {len(result.snapshots)}，失败 {len(result.failures)}")
        elif isinstance(result, EventRepairReport):
            self.progress.finish(
                f"修复完成：更新 {result.updated} 条，缺失 {len(result.missing_files)} 条"
            )


__all__ = ["EventRow", "EventsPage"]
