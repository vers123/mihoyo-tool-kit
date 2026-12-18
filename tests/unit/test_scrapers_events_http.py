"""活动接口直连模式单元测试（httpx MockTransport，不联网）。"""

from __future__ import annotations

import httpx
import pytest

from mihoyo_toolkit.core.exceptions import AuthError, NetworkError
from mihoyo_toolkit.scrapers.events.base import EventSpec
from mihoyo_toolkit.scrapers.events.http_client import fetch_payloads, load_event_token

SPEC = EventSpec(
    id="e20261204album",
    url="https://act.mihoyo.com/ys/event/e20261204album/index.html",
    badge_uid="100000001",
    badge_region="cn_gf01",
)

_OK_INDEX = {"retcode": 0, "data": {"notices": []}}
_OK_LIST = {"retcode": 0, "data": {"chapters": []}}
_NEED_LOGIN = {"retcode": -100, "message": "请先登录后参与活动（-100）"}


def _client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_fetch_payloads_success() -> None:
    seen: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(dict(request.url.params))
        body = _OK_INDEX if request.url.path.endswith("/index") else _OK_LIST
        return httpx.Response(200, json=body)

    payloads = fetch_payloads(SPEC, token="tok", client=_client(handler))
    assert set(payloads) == {"index", "chapter/list"}
    assert payloads["index"]["retcode"] == 0
    # 第一次请求必须带 badge 参数（实测要求成对）
    assert seen[0]["badge_uid"] == "100000001"
    assert seen[0]["badge_region"] == "cn_gf01"


def test_fetch_payloads_retries_without_badge_on_100() -> None:
    attempts: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params)
        attempts.append(params)
        if "badge_uid" in params:
            return httpx.Response(200, json=_NEED_LOGIN)
        body = _OK_INDEX if request.url.path.endswith("/index") else _OK_LIST
        return httpx.Response(200, json=body)

    payloads = fetch_payloads(SPEC, token="tok", client=_client(handler))
    assert payloads["index"]["retcode"] == 0
    assert len(attempts) == 4  # 带 badge 2 次 + 不带 badge 2 次
    assert "badge_uid" not in attempts[-1]


def test_fetch_payloads_all_need_login_raises_auth_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_NEED_LOGIN)

    with pytest.raises(AuthError) as exc:
        fetch_payloads(SPEC, token="tok", client=_client(handler))
    assert "-100" in exc.value.message


def test_fetch_payloads_other_error_raises_network_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"retcode": -1, "message": "boom"})

    with pytest.raises(NetworkError):
        fetch_payloads(SPEC, token="tok", client=_client(handler))


def test_fetch_payloads_without_token() -> None:
    with pytest.raises(AuthError) as exc:
        fetch_payloads(SPEC, token="")
    assert "e_hk4e_token" in exc.value.message


def test_fetch_payloads_http_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    with pytest.raises(NetworkError):
        fetch_payloads(SPEC, token="tok", client=_client(handler))


def test_fetch_payloads_non_json() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html></html>")

    with pytest.raises(NetworkError):
        fetch_payloads(SPEC, token="tok", client=_client(handler))


def test_load_event_token_from_env(monkeypatch) -> None:
    monkeypatch.setenv("MIHOYO_EVENT_TOKEN", "  secret  ")
    assert load_event_token() == "secret"


def test_load_event_token_missing(monkeypatch) -> None:
    monkeypatch.delenv("MIHOYO_EVENT_TOKEN", raising=False)
    assert load_event_token() == ""


def test_load_event_token_ignores_domain_filter(monkeypatch) -> None:
    monkeypatch.setenv("MIHOYO_EVENT_TOKEN", "from-env")
    assert load_event_token(domain_filter="example.com") == "from-env"
