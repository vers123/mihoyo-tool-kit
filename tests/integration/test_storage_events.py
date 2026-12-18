"""活动页 SQLite 读写与幂等测试。"""

from __future__ import annotations

from mihoyo_toolkit.core.models import EventAsset, EventChapter

EVENT = "e20261204album"


def _chapters() -> list[EventChapter]:
    return [
        EventChapter(
            event_id=EVENT,
            chapter_id=1,
            title="旅行者",
            open_time=1796382000,
            show_time=1796382000,
            state="open",
            raw=[{"key": "chapter_1_title", "value": "旅行者"}],
        ),
        EventChapter(
            event_id=EVENT,
            chapter_id=3,
            title="",
            open_time=1800014400,
            state="locked",
        ),
    ]


def _assets() -> list[EventAsset]:
    return [
        EventAsset(
            key="content_01",
            url="https://cdn/a.jpg",
            kind="image",
            chapter_id=1,
            local_path="assets/events/x/1/content_01.jpg",
            sha256="deadbeef",
            bytes=123,
        ),
        EventAsset(key="bgm", url="https://cdn/b.mp3", kind="audio", chapter_id=1),
    ]


def test_upsert_event_chapters_is_idempotent(store) -> None:
    assert store.upsert_event_chapters(EVENT, _chapters()) == 2
    # 二次写入只更新，不新增
    assert store.upsert_event_chapters(EVENT, _chapters()) == 0
    assert len(store.load_event_chapters(EVENT)) == 2


def test_upsert_event_assets_is_idempotent(store) -> None:
    assert store.upsert_event_assets(EVENT, _assets()) == 2
    assert store.upsert_event_assets(EVENT, _assets()) == 0
    assert len(store.load_event_assets(EVENT)) == 2


def test_upsert_updates_existing_row(store) -> None:
    store.upsert_event_chapters(EVENT, _chapters())
    updated = _chapters()
    updated[0].title = "旅行者·改"
    assert store.upsert_event_chapters(EVENT, updated) == 0
    titles = {c.chapter_id: c.title for c in store.load_event_chapters(EVENT)}
    assert titles[1] == "旅行者·改"


def test_load_roundtrip(store) -> None:
    store.upsert_event_chapters(EVENT, _chapters())
    store.upsert_event_assets(EVENT, _assets())

    chapters = store.load_event_chapters(EVENT)
    assert [c.chapter_id for c in chapters] == [1, 3]
    assert chapters[0].raw == [{"key": "chapter_1_title", "value": "旅行者"}]
    assert chapters[1].state == "locked"

    assets = store.load_event_assets(EVENT)
    assert [a.key for a in assets] == ["bgm", "content_01"]
    assert assets[1].sha256 == "deadbeef"
    assert assets[1].bytes == 123


def test_empty_event_id_isolated(store) -> None:
    store.upsert_event_chapters(EVENT, _chapters())
    assert store.load_event_chapters("other-event") == []
    assert store.load_event_assets("other-event") == []


def test_count_table_accepts_event_tables(store) -> None:
    store.upsert_event_chapters(EVENT, _chapters())
    store.upsert_event_assets(EVENT, _assets())
    assert store.count_table("event_chapters") == 2
    assert store.count_table("event_assets") == 2
