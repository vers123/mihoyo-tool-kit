"""相册类活动解析器（``e20261204album``）。

``/chapter/list`` 返回的是 ``contents`` 键值对数组而非固定字段，
这里按 key 正则归类成章节标题与资源列表。
"""

from __future__ import annotations

import re
import time
from collections.abc import Mapping
from typing import Any

from ...core.exceptions import ParseError
from ...core.models import EventAsset, EventChapter, EventMeta
from .base import EventParser, EventSnapshot, register_parser

_ICON_RE = re.compile(r"^chapter_(\d+)_icon$")
_HOME_COVER_RE = re.compile(r"^chapter_home_cover_(\d+)$")
_BGM_RE = re.compile(r"^chapter_bgm_(\d+)$")
_COVER_RE = re.compile(r"^chapter_(\d+)_cover_(\d+)$")
_CONTENT_RE = re.compile(r"^chapter_(\d+)_content_(\d+)$")

#: 资源排序权重（图标 → 首页封面 → 章节封面 → BGM → 正文图）
_ASSET_ORDER = {"icon": 0, "home_cover": 1, "cover": 2, "bgm": 3}


def _as_int(value: Any) -> int:
    """尽力把接口里的字符串时间戳转为 int，失败返回 0。"""
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _classify(key: str, chapter_id: int) -> tuple[str, str] | None:
    """把 ``contents`` 的 key 归类为 ``(asset_key, kind)``；非资源返回 None。"""
    match = _ICON_RE.match(key)
    if match and _as_int(match.group(1)) == chapter_id:
        return "icon", "image"
    match = _HOME_COVER_RE.match(key)
    if match and _as_int(match.group(1)) == chapter_id:
        return "home_cover", "image"
    match = _BGM_RE.match(key)
    if match and _as_int(match.group(1)) == chapter_id:
        return "bgm", "audio"
    match = _COVER_RE.match(key)
    if match and _as_int(match.group(1)) == chapter_id:
        return f"cover_{_as_int(match.group(2))}", "image"
    match = _CONTENT_RE.match(key)
    if match and _as_int(match.group(1)) == chapter_id:
        return f"content_{_as_int(match.group(2)):02d}", "image"
    return None


def _asset_sort_key(asset: EventAsset) -> tuple[int, str]:
    if asset.key.startswith("content_"):
        return len(_ASSET_ORDER), asset.key
    for prefix, rank in _ASSET_ORDER.items():
        if asset.key == prefix or asset.key.startswith(f"{prefix}_"):
            return rank, asset.key
    return len(_ASSET_ORDER) + 1, asset.key


@register_parser
class AlbumParser(EventParser):
    """相册活动解析器。"""

    name = "album"

    def parse(self, event_id: str, payloads: Mapping[str, Any]) -> EventSnapshot:
        index = payloads.get("index")
        chapter_list = payloads.get("chapter/list")
        if not isinstance(index, dict) or not isinstance(chapter_list, dict):
            missing = [
                key for key in ("index", "chapter/list") if not isinstance(payloads.get(key), dict)
            ]
            raise ParseError("活动响应缺少必要接口", detail=f"缺少: {', '.join(missing)}")

        meta = self._parse_meta(event_id, index)
        chapters = self._parse_chapters(event_id, chapter_list)
        meta.next_open_at = min(
            (
                chapter.open_time
                for chapter in chapters
                if chapter.state == "locked" and chapter.open_time
            ),
            default=0,
        )
        return EventSnapshot(meta=meta, chapters=chapters)

    # ------------------------------------------------------------------ #
    #  内部
    # ------------------------------------------------------------------ #
    @staticmethod
    def _parse_meta(event_id: str, payload: Mapping[str, Any]) -> EventMeta:
        data = payload.get("data") or {}
        if not isinstance(data, dict):
            data = {}
        notices = [item for item in (data.get("notices") or []) if isinstance(item, dict)]
        return EventMeta(
            event_id=event_id,
            guide=str(data.get("guide") or ""),
            role_bound=bool(data.get("role_bound")),
            bound_uid=str(data.get("bound_uid") or ""),
            bound_region=str(data.get("bound_region") or ""),
            event_ended=bool(data.get("event_ended")),
            chapter_data_version=str(data.get("chapter_data_version") or ""),
            chapter_prop_version=str(data.get("chapter_prop_version") or ""),
            notices=notices,
        )

    def _parse_chapters(self, event_id: str, payload: Mapping[str, Any]) -> list[EventChapter]:
        data = payload.get("data") or {}
        raw_chapters = data.get("chapters") if isinstance(data, dict) else None
        if not isinstance(raw_chapters, list):
            return []

        now = int(time.time())
        chapters: list[EventChapter] = []
        for raw in raw_chapters:
            if not isinstance(raw, dict):
                continue
            chapter_id = _as_int(raw.get("chapter_id"))
            if chapter_id <= 0:
                continue
            contents = [item for item in (raw.get("contents") or []) if isinstance(item, dict)]
            values = {
                str(item.get("key")): item.get("value") for item in contents if item.get("key")
            }
            open_time = _as_int(raw.get("open_time"))
            show_time = _as_int(raw.get("show_time"))
            chapters.append(
                EventChapter(
                    event_id=event_id,
                    chapter_id=chapter_id,
                    title=str(values.get(f"chapter_{chapter_id}_title") or ""),
                    open_time=open_time,
                    show_time=show_time,
                    state="open" if open_time and now >= open_time else "locked",
                    assets=self._parse_assets(values, chapter_id),
                    raw=contents,
                )
            )
        chapters.sort(key=lambda chapter: chapter.chapter_id)
        return chapters

    @staticmethod
    def _parse_assets(values: Mapping[str, Any], chapter_id: int) -> list[EventAsset]:
        assets: list[EventAsset] = []
        for key, value in values.items():
            if not isinstance(value, str) or not value.strip():
                # 空串（未开放的 home_cover、预留的 score2000）一律跳过
                continue
            classified = _classify(key, chapter_id)
            if classified is None:
                continue
            asset_key, kind = classified
            assets.append(
                EventAsset(
                    key=asset_key,
                    url=value.strip(),
                    kind=kind,  # type: ignore[arg-type]
                    chapter_id=chapter_id,
                )
            )
        assets.sort(key=_asset_sort_key)
        return assets


__all__ = ["AlbumParser"]
