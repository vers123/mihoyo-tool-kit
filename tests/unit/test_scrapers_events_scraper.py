"""活动页抓取器单元测试（不启动浏览器）。"""

from __future__ import annotations

from pathlib import Path

import pytest

from mihoyo_toolkit.core.exceptions import (
    AuthError,
    ConfigError,
    ScraperError,
    TaskCancelledError,
)
from mihoyo_toolkit.core.models import EventMeta
from mihoyo_toolkit.scrapers.events import EventScraper, EventSnapshot, EventSpec
from mihoyo_toolkit.scrapers.events import scraper as scraper_mod
from mihoyo_toolkit.scrapers.events.scraper import enabled_specs, resolve_spec

SPEC = EventSpec(
    id="e20261204album",
    url="https://act.mihoyo.com/ys/event/e20261204album/index.html",
)

_INDEX = {"retcode": 0, "data": {"notices": [{"id": 101, "content": "已开放"}]}}
_LIST = {"retcode": 0, "data": {"chapters": []}}


class _FakeResponse:
    def __init__(self, url: str, payload: object | None = None, ok: bool = True) -> None:
        self.url = url
        self.ok = ok
        self._payload = payload

    def json(self) -> object:
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


class _FakePage:
    def __init__(self) -> None:
        self.handlers: dict[str, object] = {}

    def on(self, event: str, handler: object) -> None:
        self.handlers[event] = handler


class _FakeSession:
    def __init__(self) -> None:
        self.page = _FakePage()


class _FakeContext:
    def __init__(self) -> None:
        self.cookies: list[dict] = []

    def add_cookies(self, cookies: list[dict]) -> None:
        self.cookies.extend(cookies)


class _FakePageWithContext(_FakePage):
    def __init__(self) -> None:
        super().__init__()
        self.context = _FakeContext()


class _FakeSessionWithContext:
    def __init__(self) -> None:
        self.page = _FakePageWithContext()


def test_complete_detects_both_payloads() -> None:
    scraper = EventScraper(SPEC)
    assert scraper._complete({}) is False
    assert scraper._complete({"index": {}}) is False
    assert scraper._complete({"index": {}, "chapter/list": {}}) is True


def test_first_wait_seconds_is_capped() -> None:
    # conftest 的 [fetch].timeout = 5000ms
    assert EventScraper(SPEC)._first_wait_seconds() == 5.0


def test_setup_api_interception_collects_payloads() -> None:
    scraper = EventScraper(SPEC)
    session = _FakeSession()
    scraper.setup_api_interception(session)  # type: ignore[arg-type]
    handler = session.page.handlers["response"]

    base = "https://act-hk4e-api.mihoyo.com/event/e20261204album/"
    # 错误域名或错误活动 ID 的相同后缀接口不得污染结果
    handler(_FakeResponse("https://evil.example.com/event/e20261204album/index", _INDEX))
    handler(_FakeResponse("https://act-hk4e-api.mihoyo.com/event/other/index", _INDEX))
    handler(_FakeResponse(base + "index?lang=zh-cn", _INDEX))  # type: ignore[operator]
    handler(_FakeResponse(base + "chapter/list", _LIST))  # type: ignore[operator]
    # 非 200 / 非 JSON / 无关 URL 都不应污染结果
    handler(_FakeResponse(base + "index", _INDEX, ok=False))  # type: ignore[operator]
    handler(_FakeResponse(base + "other", {"x": 1}))  # type: ignore[operator]
    handler(_FakeResponse(base + "index", ValueError("not json")))  # type: ignore[operator]

    assert set(scraper.payloads) == {"index", "chapter/list"}
    assert scraper.payloads["index"] == _INDEX


def test_check_retcode_ok() -> None:
    EventScraper(SPEC)._check_retcode({"index": {"retcode": 0}, "chapter/list": {"retcode": 0}})


def test_check_retcode_need_login() -> None:
    with pytest.raises(AuthError):
        EventScraper(SPEC)._check_retcode({"index": {"retcode": -100, "message": "x"}})


def test_check_retcode_other_error() -> None:
    with pytest.raises(ScraperError):
        EventScraper(SPEC)._check_retcode({"index": {"retcode": -1, "message": "x"}})


def test_fetch_does_not_auto_fallback_to_old_har(
    tmp_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """即使 HAR 目录有文件，实时抓取不完整也必须失败，而不是读取旧数据。"""
    har_dir = tmp_home / "har" / "ys" / "event"
    har_dir.mkdir(parents=True, exist_ok=True)
    (har_dir / "auto-20261207-235000.har").write_text('{"log": {"entries": []}}', encoding="utf-8")
    scraper = EventScraper(SPEC)
    monkeypatch.setattr(EventScraper, "run", lambda self: None)

    with pytest.raises(ScraperError) as exc:
        scraper.fetch()
    assert "未捕获完整活动接口" in exc.value.message
    assert "--event-har" in (exc.value.detail or "")


def test_fetch_marks_snapshot_as_browser_live(monkeypatch: pytest.MonkeyPatch) -> None:
    scraper = EventScraper(SPEC)

    def fake_run(self: EventScraper) -> None:
        self._payloads = {"index": _INDEX, "chapter/list": _LIST}

    monkeypatch.setattr(EventScraper, "run", fake_run)
    snapshot = scraper.fetch()
    assert snapshot.meta.source == "browser"
    assert snapshot.meta.fetched_at


def test_resolve_spec_unknown() -> None:
    with pytest.raises(ConfigError):
        resolve_spec("nope")


def test_enabled_specs_empty_by_default() -> None:
    assert enabled_specs() == []


def test_prepare_session_injects_env_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MIHOYO_EVENT_TOKEN", "secret-token")
    scraper = EventScraper(SPEC)
    session = _FakeSessionWithContext()
    scraper.prepare_session(session)  # type: ignore[arg-type]

    cookies = session.page.context.cookies
    assert len(cookies) == 1
    assert cookies[0]["name"] == "e_hk4e_token"
    assert cookies[0]["value"] == "secret-token"
    assert cookies[0]["domain"] == ".mihoyo.com"


def test_prepare_session_noop_without_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MIHOYO_EVENT_TOKEN", raising=False)
    scraper = EventScraper(SPEC)
    session = _FakeSessionWithContext()
    scraper.prepare_session(session)  # type: ignore[arg-type]
    assert session.page.context.cookies == []


def test_run_events_collects_success_and_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    def fake_run(
        event_id: str,
        *,
        use_http: bool = False,
        on_progress: object = None,
    ) -> EventSnapshot:
        calls.append(event_id)
        if event_id == "bad":
            raise ScraperError("boom")
        return EventSnapshot(meta=EventMeta(event_id=event_id), chapters=[])

    monkeypatch.setattr(scraper_mod, "run_event", fake_run)
    batch = scraper_mod.run_events(["ok", "bad", "ok"], use_http=True)

    assert calls == ["ok", "bad"]
    assert batch.results[0].ok is True
    assert batch.results[1].ok is False
    assert batch.results[1].error_type == "ScraperError"
    assert [result.event_id for result in batch.failures] == ["bad"]
    assert len(batch.snapshots) == 1
    assert batch.ok is False


def test_run_events_re_raises_task_cancelled(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run(
        event_id: str,
        *,
        use_http: bool = False,
        on_progress: object = None,
    ) -> EventSnapshot:
        raise TaskCancelledError

    monkeypatch.setattr(scraper_mod, "run_event", fake_run)
    with pytest.raises(TaskCancelledError):
        scraper_mod.run_events(["x"], on_progress=lambda _: None)
