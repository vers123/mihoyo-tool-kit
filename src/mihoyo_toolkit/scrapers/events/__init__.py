"""活动页抓取器（通用活动页 + 解析器注册表）。"""

from __future__ import annotations

from .album import AlbumParser
from .base import (
    EVENT_PARSERS,
    EventBatchResult,
    EventParser,
    EventRunResult,
    EventSnapshot,
    EventSpec,
    get_parser,
    register_parser,
    validate_event_payloads,
)
from .downloader import AssetDownloader, DownloadReport
from .har_import import load_har_payloads
from .http_client import fetch_payloads, load_event_token
from .runner import (
    EventRepairReport,
    export_event,
    load_snapshot_from_db,
    persist_snapshot,
    repair_event_data,
    result_dir,
)
from .scraper import EventScraper, import_event_har, run_all_events, run_event, run_events
from .writers import (
    format_run_result,
    format_ts,
    meta_dict,
    render_html,
    render_text,
    snapshot_summary,
    write_meta,
    write_raw,
)

__all__ = [
    # 基础设施
    "EVENT_PARSERS",
    "AssetDownloader",
    "DownloadReport",
    "EventBatchResult",
    "EventParser",
    "EventRunResult",
    "EventScraper",
    "EventSnapshot",
    "EventSpec",
    "get_parser",
    "register_parser",
    "validate_event_payloads",
    # 解析器
    "AlbumParser",
    # 抓取入口
    "fetch_payloads",
    "load_har_payloads",
    "load_event_token",
    "run_all_events",
    "run_event",
    "run_events",
    "import_event_har",
    # 持久化
    "EventRepairReport",
    "export_event",
    "load_snapshot_from_db",
    "persist_snapshot",
    "repair_event_data",
    "result_dir",
    # 输出
    "format_ts",
    "format_run_result",
    "meta_dict",
    "render_html",
    "render_text",
    "snapshot_summary",
    "write_meta",
    "write_raw",
]
