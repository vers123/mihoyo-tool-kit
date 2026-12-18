"""活动页抓取器：Playwright 打开页面 + 拦截活动接口。"""

from __future__ import annotations

import os
import time
from collections.abc import Callable, Iterable, Sequence
from contextlib import suppress
from datetime import datetime
from typing import Any
from urllib.parse import urlparse

from ...core.config import get_settings
from ...core.exceptions import (
    AuthError,
    ConfigError,
    NetworkError,
    ScraperError,
    TaskCancelledError,
)
from ...core.models import EventChapter
from ...utils.logger import get_module_logger
from ...utils.retry_policy import with_retry
from ..base import EVENT_TOKEN_ENV, BaseScraper
from ..browser import BrowserSession
from ..config import ScrapeConfig
from .base import (
    EventBatchResult,
    EventRunResult,
    EventSnapshot,
    EventSpec,
    get_parser,
    validate_event_payloads,
)

logger = get_module_logger("events")


def _now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class EventScraper(BaseScraper[EventChapter]):
    """通用活动页抓取器（拦截 ``/index`` 与 ``/chapter/list``）。"""

    def __init__(self, spec: EventSpec) -> None:
        config = ScrapeConfig.from_settings(
            url=spec.url,
            output_filename=f"{spec.id}.html",
            html_subdir="events",
            # 活动页不走自动 HAR 回退/录制：HAR 仅由 --event-har 显式离线导入。
            scraper_name="",
            api_url_keywords=[f"/event/{spec.id}/"],
            api_domain_filter="mihoyo.com",
            # 活动登录态只接受 MIHOYO_EVENT_TOKEN，不再从本机 Firefox 读取。
            use_firefox_cookies=False,
        )
        super().__init__(config)
        self.spec = spec
        self.parser = get_parser(spec.parser)
        self._payloads: dict[str, Any] = {}
        self._progress_cb: Callable[[str], None] | None = None

    @property
    def name(self) -> str:
        return f"event:{self.spec.id}"

    @property
    def payloads(self) -> dict[str, Any]:
        """最近一次抓取使用的接口响应。"""
        return dict(self._payloads)

    def extract_items_from_api(self, data: dict[str, Any]) -> list[EventChapter]:
        """活动页不走通用条目解析（由 :meth:`fetch` 统一处理）。"""
        return []

    def prepare_session(self, session: BrowserSession) -> None:
        """把 ``MIHOYO_EVENT_TOKEN`` 注入为 ``e_hk4e_token`` Cookie。

        实测：Firefox 的 ``cookies.sqlite`` 通常不含该**会话 Cookie**，
        仅靠自动注入拿不到登录态；显式提供 token 可让浏览器模式直接带登录态。
        """
        token = os.environ.get(EVENT_TOKEN_ENV, "").strip()
        if not token:
            return
        try:
            session.page.context.add_cookies(
                [
                    {
                        "name": "e_hk4e_token",
                        "value": token,
                        "domain": ".mihoyo.com",
                        "path": "/",
                        "expires": -1,
                        "secure": True,
                        "httpOnly": True,
                        "sameSite": "Lax",
                    }
                ]
            )
            logger.info("已注入登录 Cookie（来源 %s）", EVENT_TOKEN_ENV)
        except Exception as exc:
            logger.warning("注入 %s 失败: %s", EVENT_TOKEN_ENV, exc)

    # ------------------------------------------------------------------ #
    #  拦截
    # ------------------------------------------------------------------ #
    def setup_api_interception(self, session: BrowserSession) -> None:
        self._payloads = {}
        wanted = {path.lstrip("/") for path in self.parser.required_paths}
        expected_host = (urlparse(f"//{self.spec.api_host}").hostname or "").lower()
        api_root_path = urlparse(self.spec.api_root).path.rstrip("/")

        def handle_response(response: Any) -> None:
            if not response.ok:
                return
            parsed_url = urlparse(response.url)
            if (parsed_url.hostname or "").lower() != expected_host:
                return
            path = parsed_url.path.rstrip("/")
            for key in wanted - self._payloads.keys():
                if path != f"{api_root_path}/{key}":
                    continue
                try:
                    payload = response.json()
                except Exception:
                    continue
                self._payloads[key] = payload
                logger.info("拦截到活动接口: %s", key)

        session.page.on("response", handle_response)

    def _process_page(
        self,
        session: BrowserSession,
        *,
        on_progress: Callable[[int], None] | None = None,
    ) -> str:
        """海报页没有虚拟滚动：等接口响应到齐，而不是滚到底。"""
        if not self._wait_payloads(
            session, self._first_wait_seconds(), on_progress=self._progress_cb
        ):
            logger.warning("首屏未捕获完整活动接口，重载一次: %s", self.spec.url)
            with suppress(Exception):
                session.page.reload(wait_until="domcontentloaded")
            self._wait_payloads(session, self._first_wait_seconds(), on_progress=self._progress_cb)
        return session.content()

    def _goto(self, session: BrowserSession) -> None:
        """活动页有 3D / 大量图片，等 DOM 就绪即可，避免卡在资源下载上。"""
        session.goto(wait_until="domcontentloaded")

    def _first_wait_seconds(self) -> float:
        """单次等待预算：未登录时不必耗满 ``[fetch].timeout``。"""
        return min(self.config.timeout / 1000.0, 20.0)

    def _wait_payloads(
        self,
        session: BrowserSession,
        budget: float,
        *,
        on_progress: Callable[[str], None] | None = None,
    ) -> bool:
        deadline = time.monotonic() + max(budget, 1.0)
        last_report = 0.0
        while time.monotonic() < deadline:
            if self._complete(self._payloads):
                return True
            now = time.monotonic()
            if on_progress is not None and now - last_report >= 1.0:
                on_progress(f"等待活动接口: {self.spec.id}")
                last_report = now
            # 同步 Playwright 中必须通过它的等待 API 让出控制权，才能派发 response 事件。
            session.page.wait_for_timeout(200)
        return self._complete(self._payloads)

    def _complete(self, payloads: dict[str, Any]) -> bool:
        return all(path.lstrip("/") in payloads for path in self.parser.required_paths)

    # ------------------------------------------------------------------ #
    #  抓取
    # ------------------------------------------------------------------ #
    def fetch(self, *, on_progress: Callable[[str], None] | None = None) -> EventSnapshot:
        """实时抓取并解析；本次抓取不完整或接口失败直接报错，不自动读取旧 HAR。"""
        self._progress_cb = on_progress
        self.run()
        payloads = dict(self._payloads)
        if not self._complete(payloads):
            missing = ", ".join(
                path for path in self.parser.required_paths if path.lstrip("/") not in payloads
            )
            raise ScraperError(
                f"未捕获完整活动接口: {missing or '(未知)'}",
                detail=(
                    f"请确认已设置 {EVENT_TOKEN_ENV}；"
                    "如只需离线解析已有 HAR，请显式使用 --event-har <活动ID> <HAR文件>"
                ),
            )
        validate_event_payloads(payloads)
        self._payloads = payloads
        snapshot = self.parser.parse(self.spec.id, payloads)
        snapshot.meta.source = "browser"
        snapshot.meta.fetched_at = _now_text()
        return snapshot

    def _check_retcode(self, payloads: dict[str, Any]) -> None:
        validate_event_payloads(payloads)


def resolve_spec(event_id: str) -> EventSpec:
    """按活动 ID 找配置；找不到抛 :class:`ConfigError`。"""
    sources = get_settings().sources.events
    for source in sources:
        if source.id == event_id:
            return EventSpec.from_source(source)
    known = ", ".join(source.id for source in sources) or "(未配置)"
    raise ConfigError(f"未配置的活动: {event_id}", detail=f"已配置: {known}")


def enabled_specs() -> Sequence[EventSpec]:
    """配置中启用的活动。"""
    return [
        EventSpec.from_source(source) for source in get_settings().sources.events if source.enabled
    ]


@with_retry((ScraperError, NetworkError), non_retryable=(AuthError,))
def run_event(
    event_id: str,
    *,
    use_http: bool = False,
    on_progress: Callable[[str], None] | None = None,
) -> EventSnapshot:
    """抓取单个活动（下载 + 落盘 + 落库），返回快照。"""
    from .runner import persist_snapshot

    spec = resolve_spec(event_id)
    if use_http:
        from .http_client import fetch_payloads

        payloads = fetch_payloads(spec)
        snapshot = get_parser(spec.parser).parse(spec.id, payloads)
        snapshot.meta.source = "http"
        snapshot.meta.fetched_at = _now_text()
    else:
        scraper = EventScraper(spec)
        snapshot = scraper.fetch(on_progress=on_progress)
        payloads = scraper.payloads

    persist_snapshot(spec, snapshot, payloads, on_progress=on_progress)
    return snapshot


def import_event_har(event_id: str, har_path: str) -> EventSnapshot:
    """显式离线导入指定 HAR（不联网、不启动浏览器，不伪装为实时抓取）。"""
    from .har_import import load_har_payloads
    from .runner import persist_snapshot

    spec = resolve_spec(event_id)
    parser = get_parser(spec.parser)
    payloads, captured_at = load_har_payloads(spec, parser, har_path)
    validate_event_payloads(payloads)
    snapshot = parser.parse(spec.id, payloads)
    snapshot.meta.source = "har"
    snapshot.meta.fetched_at = captured_at
    persist_snapshot(spec, snapshot, payloads)
    return snapshot


def run_events(
    event_ids: Iterable[str],
    *,
    use_http: bool = False,
    on_progress: Callable[[str], None] | None = None,
) -> EventBatchResult:
    """按给定顺序逐个抓取活动，返回包含每个活动成功/失败的批次结果。"""
    results: list[EventRunResult] = []
    seen: set[str] = set()
    for event_id in event_ids:
        if event_id in seen:
            continue
        seen.add(event_id)
        try:
            if on_progress is not None:
                on_progress(f"[{event_id}] 开始抓取活动页")

            def event_progress(message: str, *, _event_id: str = event_id) -> None:
                if on_progress is not None:
                    on_progress(f"[{_event_id}] {message}")

            snapshot = run_event(
                event_id,
                use_http=use_http,
                on_progress=event_progress if on_progress is not None else None,
            )
        except TaskCancelledError:
            raise
        except Exception as exc:
            logger.error("活动 %s 抓取失败: %s", event_id, exc)
            results.append(
                EventRunResult(
                    event_id=event_id,
                    error_type=type(exc).__name__,
                    error=str(exc),
                )
            )
        else:
            results.append(EventRunResult(event_id=event_id, snapshot=snapshot))
    return EventBatchResult(results)


def run_all_events(
    *,
    use_http: bool = False,
    on_progress: Callable[[str], None] | None = None,
) -> EventBatchResult:
    """逐个抓取配置中启用的活动；单个失败不中断其余，结果逐项保留。"""
    return run_events(
        [spec.id for spec in enabled_specs()],
        use_http=use_http,
        on_progress=on_progress,
    )


__all__ = [
    "EventScraper",
    "enabled_specs",
    "import_event_har",
    "resolve_spec",
    "run_all_events",
    "run_event",
    "run_events",
]
