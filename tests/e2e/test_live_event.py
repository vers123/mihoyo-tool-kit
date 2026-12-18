"""活动页真实接口 e2e（默认跳过）。

启用条件：``MIHOYO_E2E_EVENT=1`` 且已设置 ``MIHOYO_EVENT_TOKEN``
（活动接口的 ``e_hk4e_token`` 值）。
"""

from __future__ import annotations

import os

import pytest

from mihoyo_toolkit.scrapers.events import EventSpec, fetch_payloads, get_parser

pytestmark = pytest.mark.e2e

EVENT_ID = "e20261204album"


@pytest.mark.skipif(
    not os.environ.get("MIHOYO_E2E_EVENT"),
    reason="需要 MIHOYO_E2E_EVENT=1 与 MIHOYO_EVENT_TOKEN（联网 + 真实账号）",
)
def test_live_event_http() -> None:
    spec = EventSpec(
        id=EVENT_ID,
        url=f"https://act.mihoyo.com/ys/event/{EVENT_ID}/index.html",
    )
    payloads = fetch_payloads(spec)
    snapshot = get_parser("album").parse(spec.id, payloads)

    assert snapshot.meta.event_id == EVENT_ID
    assert snapshot.chapters, "线上活动至少应有一个章节"
    assert all(chapter.chapter_id > 0 for chapter in snapshot.chapters)
