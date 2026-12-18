"""活动 HAR 离线导入的严格匹配测试。"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from mihoyo_toolkit.core.exceptions import ScraperError
from mihoyo_toolkit.scrapers.events import EventSpec, get_parser, load_har_payloads

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "events" / "e20261204album"
EVENT = "e20261204album"


def _payloads() -> dict[str, dict[str, Any]]:
    return {
        "index": json.loads((FIXTURES / "index.json").read_text(encoding="utf-8")),
        "chapter/list": json.loads((FIXTURES / "chapter_list.json").read_text(encoding="utf-8")),
    }


def _entry(
    url: str,
    payload: dict[str, Any],
    *,
    status: int = 200,
    started: str | None = "2026-12-08T00:10:00.000Z",
    text: str | None = None,
) -> dict[str, Any]:
    return {
        "startedDateTime": started,
        "request": {"method": "GET", "url": url, "headers": []},
        "response": {
            "status": status,
            "content": {
                "mimeType": "application/json",
                "text": json.dumps(payload, ensure_ascii=False) if text is None else text,
            },
        },
    }


def _write_har(path: Path, entries: list[dict[str, Any]]) -> Path:
    path.write_text(
        json.dumps({"log": {"version": "1.2", "entries": entries}}, ensure_ascii=False),
        encoding="utf-8",
    )
    return path


def _spec(event_id: str = EVENT) -> EventSpec:
    return EventSpec(
        id=event_id,
        url=f"https://act.mihoyo.com/ys/event/{event_id}/index.html",
    )


def test_load_har_payloads_strictly_matches_and_keeps_capture_time(tmp_path: Path) -> None:
    payloads = _payloads()
    base = f"https://act-hk4e-api.mihoyo.com/event/{EVENT}/"
    har = _write_har(
        tmp_path / "event.har",
        [
            # 干扰项：错误域名、错误活动 ID 的相同路径均必须被忽略
            _entry(f"https://evil.example.com/event/{EVENT}/index", {"bad": 1}),
            _entry(
                "https://act-hk4e-api.mihoyo.com/event/other/index",
                {"bad": 2},
            ),
            _entry(
                base + "index?lang=zh-cn",
                payloads["index"],
                started="2026-12-08T00:10:00.000Z",
            ),
            _entry(
                base + "chapter/list?lang=zh-cn",
                payloads["chapter/list"],
                started="2026-12-08T00:10:02.000Z",
            ),
        ],
    )

    loaded, captured_at = load_har_payloads(_spec(), get_parser("album"), har)

    assert loaded == payloads
    expected = (
        datetime.fromisoformat("2026-12-08T00:10:02+00:00")
        .astimezone()
        .strftime("%Y-%m-%d %H:%M:%S")
    )
    assert captured_at == expected


def test_load_har_payloads_rejects_another_event(tmp_path: Path) -> None:
    payloads = _payloads()
    base = "https://act-hk4e-api.mihoyo.com/event/e_other/"
    har = _write_har(
        tmp_path / "other.har",
        [
            _entry(base + "index", payloads["index"]),
            _entry(base + "chapter/list", payloads["chapter/list"]),
        ],
    )

    with pytest.raises(ScraperError) as exc:
        load_har_payloads(_spec(), get_parser("album"), har)
    assert "缺少当前活动的接口响应" in exc.value.message
    assert "index" in exc.value.message
    assert "chapter/list" in exc.value.message


def test_load_har_payloads_rejects_wrong_host_even_with_same_path(tmp_path: Path) -> None:
    payloads = _payloads()
    base = f"https://not-the-api.example.com/event/{EVENT}/"
    har = _write_har(
        tmp_path / "wrong-host.har",
        [
            _entry(base + "index", payloads["index"]),
            _entry(base + "chapter/list", payloads["chapter/list"]),
        ],
    )

    with pytest.raises(ScraperError):
        load_har_payloads(_spec(), get_parser("album"), har)


def test_load_har_payloads_skips_non_200_and_invalid_json(tmp_path: Path) -> None:
    payloads = _payloads()
    base = f"https://act-hk4e-api.mihoyo.com/event/{EVENT}/"
    har = _write_har(
        tmp_path / "bad-response.har",
        [
            _entry(base + "index", payloads["index"], status=500),
            _entry(base + "chapter/list", payloads["chapter/list"], text="<html>not json</html>"),
        ],
    )

    with pytest.raises(ScraperError) as exc:
        load_har_payloads(_spec(), get_parser("album"), har)
    assert "index" in exc.value.message
    assert "chapter/list" in exc.value.message


def test_load_har_payloads_falls_back_to_file_mtime(tmp_path: Path) -> None:
    payloads = _payloads()
    base = f"https://act-hk4e-api.mihoyo.com/event/{EVENT}/"
    har = _write_har(
        tmp_path / "no-time.har",
        [
            _entry(base + "index", payloads["index"], started=None),
            _entry(base + "chapter/list", payloads["chapter/list"], started=None),
        ],
    )

    _, captured_at = load_har_payloads(_spec(), get_parser("album"), har)
    expected = datetime.fromtimestamp(har.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
    assert captured_at == expected


def test_load_har_payloads_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ScraperError) as exc:
        load_har_payloads(_spec(), get_parser("album"), tmp_path / "missing.har")
    assert "HAR 文件不存在" in exc.value.message
