"""活动接口直连模式（不启动浏览器）。

实测（e20261204album）：鉴权只认 ``e_hk4e_token``；``badge_uid`` 必须与
``badge_region`` 成对且等于账号真实游戏 UID，否则返回 ``-100``。
因此这里先带 badge 参数请求，失败后再去掉重试一次。
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from typing import Any

import httpx

from ...core.exceptions import AuthError, NetworkError
from ..base import EVENT_TOKEN_ENV
from .base import EventSpec

DEFAULT_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:160.0) Gecko/20100101 Firefox/160.0"

#: 需要的接口（顺序与解析器一致）
ENDPOINTS: tuple[str, ...] = ("index", "chapter/list")


def load_event_token(domain_filter: str = "mihoyo.com") -> str:
    """取活动登录 token：仅读取环境变量 ``MIHOYO_EVENT_TOKEN``，取不到返回空串。"""
    del domain_filter  # 保留旧调用签名；活动登录态只接受环境变量
    return os.environ.get(EVENT_TOKEN_ENV, "").strip()


def fetch_payloads(
    spec: EventSpec,
    *,
    token: str | None = None,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    """直连抓取两个接口，返回 ``{接口名: 响应}``。"""
    token = token if token is not None else load_event_token()
    if not token:
        raise AuthError(
            "未找到 e_hk4e_token",
            detail="活动接口需要登录：请把有效的 e_hk4e_token 放入 MIHOYO_EVENT_TOKEN",
        )

    owned = client is None
    http = client or httpx.Client(follow_redirects=True, trust_env=False)
    try:
        payloads: dict[str, Any] = {}
        for params in _param_variants(spec):
            payloads = {key: _get(http, spec, key, params, token) for key in ENDPOINTS}
            codes = {payload.get("retcode") for payload in payloads.values()}
            if codes == {0}:
                return payloads
            if -100 not in codes:
                break
        _raise_for_payloads(payloads)
        return payloads
    finally:
        if owned:
            http.close()


def _param_variants(spec: EventSpec) -> Iterator[dict[str, str]]:
    """先带 badge 参数，再退化为只带公共参数。"""
    base = spec.base_params()
    badge = spec.badge_params()
    if badge:
        yield {**base, **badge}
    yield dict(base)


def _get(
    client: httpx.Client,
    spec: EventSpec,
    key: str,
    params: dict[str, str],
    token: str,
) -> dict[str, Any]:
    try:
        response = client.get(
            spec.endpoint(key),
            params=params,
            headers={
                "User-Agent": DEFAULT_UA,
                "Accept": "application/json, text/plain, */*",
                "Referer": "https://act.mihoyo.com/",
            },
            cookies={"e_hk4e_token": token},
            timeout=30.0,
        )
        response.raise_for_status()
        payload = response.json()
    except httpx.HTTPError as exc:
        raise NetworkError(f"活动接口请求失败: {spec.endpoint(key)}", detail=str(exc)) from exc
    except ValueError as exc:
        raise NetworkError("活动接口返回的不是 JSON", detail=str(exc)) from exc
    if not isinstance(payload, dict):
        raise NetworkError("活动接口返回格式异常", detail=str(type(payload)))
    return payload


def _raise_for_payloads(payloads: dict[str, Any]) -> None:
    codes = {payload.get("retcode") for payload in payloads.values()}
    message = next(
        (
            str(payload.get("message") or "")
            for payload in payloads.values()
            if payload.get("retcode")
        ),
        "",
    )
    if codes == {-100}:
        raise AuthError(
            f"活动接口返回 -100：{message}",
            detail="登录态失效：请重新获取 e_hk4e_token 并更新 MIHOYO_EVENT_TOKEN",
        )
    raise NetworkError(f"活动接口异常 retcode={sorted(map(str, codes))}: {message}")


__all__ = ["ENDPOINTS", "fetch_payloads", "load_event_token"]
