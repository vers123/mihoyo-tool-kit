"""活动页解析器（AlbumParser）单元测试。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from mihoyo_toolkit.core.exceptions import ConfigError, ParseError
from mihoyo_toolkit.scrapers.events import EventParser, get_parser, register_parser
from mihoyo_toolkit.scrapers.events.album import AlbumParser

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "events" / "e20261204album"


def _load() -> dict[str, dict]:
    return {
        "index": json.loads((FIXTURES / "index.json").read_text(encoding="utf-8")),
        "chapter/list": json.loads((FIXTURES / "chapter_list.json").read_text(encoding="utf-8")),
    }


def test_get_parser_returns_album() -> None:
    parser = get_parser("album")
    assert isinstance(parser, AlbumParser)
    assert parser.required_paths == ("index", "chapter/list")


def test_get_parser_unknown_name() -> None:
    with pytest.raises(ConfigError) as exc:
        get_parser("not-a-parser")
    assert "未知活动解析器" in exc.value.message


def test_register_parser_requires_name() -> None:
    class _Nameless(EventParser):
        def parse(self, event_id, payloads):  # type: ignore[no-untyped-def]
            return None  # type: ignore[return-value]

    with pytest.raises(ConfigError):
        register_parser(_Nameless)


def test_parse_chapters_and_assets() -> None:
    snapshot = get_parser("album").parse("e20261204album", _load())

    assert [c.chapter_id for c in snapshot.chapters] == [1, 2, 3, 4]
    first, second = snapshot.chapters[0], snapshot.chapters[1]
    assert first.title == "旅行者"
    assert second.title == "派蒙"

    # 第 1 章：icon / home_cover / cover / bgm + 12 张正文图
    assert [a.key for a in first.assets][:4] == ["icon", "home_cover", "cover_1", "bgm"]
    content_keys = [a.key for a in first.assets if a.key.startswith("content_")]
    assert content_keys[0] == "content_01"
    assert content_keys[-1] == "content_12"
    assert len(content_keys) == 12

    # 第 2 章：home_cover 为空串，必须被跳过
    assert "home_cover" not in {a.key for a in second.assets}
    assert len([a for a in second.assets if a.key.startswith("content_")]) == 8

    # BGM 归类为 audio
    bgm = next(a for a in first.assets if a.key == "bgm")
    assert bgm.kind == "audio"
    assert bgm.url.endswith(".mp3")


def test_parse_marks_locked_chapters() -> None:
    snapshot = get_parser("album").parse("e20261204album", _load())
    locked = [c for c in snapshot.chapters if c.state == "locked"]
    assert [c.chapter_id for c in locked] == [3, 4]
    # 2027-01-15 20:00 (+08:00)
    assert snapshot.meta.next_open_at == 1800014400


def test_parse_meta_from_index() -> None:
    snapshot = get_parser("album").parse("e20261204album", _load())
    meta = snapshot.meta
    assert meta.event_id == "e20261204album"
    assert meta.role_bound is False
    assert meta.event_ended is False
    assert meta.chapter_data_version == "1"
    assert len(meta.notices) == 2


def test_parse_total_asset_count() -> None:
    snapshot = get_parser("album").parse("e20261204album", _load())
    assert snapshot.asset_count == 27


def test_parse_missing_payload_raises() -> None:
    with pytest.raises(ParseError) as exc:
        get_parser("album").parse("e20261204album", {"index": {"retcode": 0}})
    assert "chapter/list" in exc.value.detail


def test_parse_empty_chapters() -> None:
    snapshot = get_parser("album").parse(
        "e20261204album",
        {
            "index": {"retcode": 0, "data": {}},
            "chapter/list": {"retcode": 0, "data": {}},
        },
    )
    assert snapshot.chapters == []
    assert snapshot.meta.next_open_at == 0
