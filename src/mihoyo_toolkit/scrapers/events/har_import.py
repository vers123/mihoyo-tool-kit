"""活动 HAR 离线导入。

实时抓取不会自动读取 HAR；只有用户显式指定 HAR 文件时才走这里。
HAR 中的响应必须同时满足「域名匹配 + 活动路径匹配 + HTTP 状态成功」，
避免把其他活动或同一路径下的无关响应当作当前活动的数据。
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from ...core.exceptions import ScraperError
from ...utils.har_loader import parse_har_file
from .base import EventParser, EventSpec


def _hostname(value: str) -> str:
    parsed = urlparse(value if "://" in value else f"//{value}")
    return (parsed.hostname or "").lower()


def _entry_time_text(entries: list[dict[str, Any]]) -> str:
    """取命中接口的最晚 startedDateTime；解析失败则回退到 HAR 文件修改时间。"""
    parsed_times: list[datetime] = []
    for entry in entries:
        value = entry.get("startedDateTime")
        if not isinstance(value, str) or not value:
            continue
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            continue
        # 带时区转本地时间；无时区按本地时间解释（统一为 aware 后再比较）。
        parsed = parsed.astimezone()
        parsed_times.append(parsed)
    if parsed_times:
        return max(parsed_times).strftime("%Y-%m-%d %H:%M:%S")
    return ""


def load_har_payloads(
    spec: EventSpec,
    parser: EventParser,
    har_path: Path | str,
) -> tuple[dict[str, Any], str]:
    """从指定 HAR 严格筛选当前活动所需接口响应。

    Returns:
        ``(payloads, captured_at)``；``captured_at`` 优先取 HAR 的请求时间，
        缺失时取文件修改时间。
    """
    path = Path(har_path)
    if not path.is_file():
        raise ScraperError(f"HAR 文件不存在: {path}")

    entries = parse_har_file(path)
    expected_host = _hostname(spec.api_host)
    api_root_path = urlparse(spec.api_root).path.rstrip("/")
    payloads: dict[str, Any] = {}
    matched_entries: list[dict[str, Any]] = []

    for key in parser.required_paths:
        target_path = f"{api_root_path}/{key.lstrip('/')}".rstrip("/")
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            request = entry.get("request")
            response = entry.get("response")
            if not isinstance(request, dict) or not isinstance(response, dict):
                continue
            request_url = str(request.get("url") or "")
            parsed_url = urlparse(request_url)
            if (parsed_url.hostname or "").lower() != expected_host:
                continue
            if parsed_url.path.rstrip("/") != target_path:
                continue
            try:
                status = int(response.get("status", 200))
            except (TypeError, ValueError):
                continue
            if not 200 <= status < 300:
                continue
            content = response.get("content")
            if not isinstance(content, dict):
                continue
            text = content.get("text")
            if not isinstance(text, str) or not text.strip():
                continue
            try:
                payload = json.loads(text)
            except (TypeError, ValueError):
                continue
            if not isinstance(payload, dict):
                continue
            payloads[key] = payload
            matched_entries.append(entry)
            break

    missing = [key for key in parser.required_paths if key not in payloads]
    if missing:
        raise ScraperError(
            f"HAR 中缺少当前活动的接口响应: {', '.join(missing)}",
            detail=(f"要求域名 {spec.api_host}、路径 {api_root_path}/<接口>；HAR: {path}"),
        )

    captured_at = _entry_time_text(matched_entries)
    if not captured_at:
        captured_at = datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
    return payloads, captured_at


__all__ = ["load_har_payloads"]
