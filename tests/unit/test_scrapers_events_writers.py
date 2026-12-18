"""活动快照输出（TXT / HTML / JSON）单元测试。"""

from __future__ import annotations

import json
from pathlib import Path

from mihoyo_toolkit.core.models import EventAsset, EventChapter, EventMeta
from mihoyo_toolkit.scrapers.events import EventSnapshot
from mihoyo_toolkit.scrapers.events.writers import (
    format_ts,
    meta_dict,
    render_html,
    render_text,
    write_meta,
    write_raw,
)


def _snapshot() -> EventSnapshot:
    return EventSnapshot(
        meta=EventMeta(
            event_id="e20261204album",
            fetched_at="2026-12-08 00:30:00",
            role_bound=False,
            event_ended=False,
            chapter_data_version="1",
            notices=[{"id": 101, "content": "「旅行者」篇章已开放"}],
            next_open_at=1800014400,
        ),
        chapters=[
            EventChapter(
                event_id="e20261204album",
                chapter_id=1,
                title="旅行者",
                open_time=1796382000,
                state="open",
                assets=[
                    EventAsset(
                        key="content_01",
                        url="https://fastcdn.mihoyo.com/a.jpg",
                        kind="image",
                        chapter_id=1,
                        local_path="assets/events/e20261204album/1/content_01.jpg",
                        sha256="abc",
                        bytes=10,
                    ),
                    EventAsset(
                        key="bgm",
                        url="https://fastcdn.mihoyo.com/b.mp3",
                        kind="audio",
                        chapter_id=1,
                        local_path="assets/events/e20261204album/1/bgm.mp3",
                    ),
                ],
            ),
            EventChapter(
                event_id="e20261204album",
                chapter_id=3,
                title="",
                open_time=1800014400,
                state="locked",
            ),
        ],
    )


def test_format_ts() -> None:
    assert format_ts(0) == ""
    assert format_ts(1796382000) == "2026-12-04 19:00"


def test_render_text() -> None:
    text = render_text(_snapshot())
    assert "[活动] e20261204album" in text
    assert "「旅行者」篇章已开放" in text
    assert "第 1 章  旅行者（已开放，2026-12-04 19:00）" in text
    assert "正文图 01：assets/events/e20261204album/1/content_01.jpg" in text
    assert "第 3 章  （未命名）（未开放，2027-01-15 20:00）" in text
    assert "内容尚未开放" in text


def test_render_html_uses_relative_paths(tmp_home: Path) -> None:
    data_root = tmp_home / "data"
    out_dir = data_root / "results" / "events" / "e20261204album"
    html = render_html(_snapshot(), data_root=data_root, out_dir=out_dir)
    assert "<img" in html
    assert "<audio" in html
    assert "../../../assets/events/e20261204album/1/content_01.jpg" in html
    assert "内容尚未开放" in html


def test_render_html_escapes_notice(tmp_home: Path) -> None:
    snapshot = _snapshot()
    snapshot.meta.notices = [{"content": '<script>alert("x")</script>'}]
    html = render_html(
        snapshot,
        data_root=tmp_home / "data",
        out_dir=tmp_home / "data" / "results",
    )
    assert "<script>alert" not in html
    assert "&lt;script&gt;" in html


def test_write_raw_and_meta(tmp_home: Path) -> None:
    out_dir = tmp_home / "data" / "results" / "events" / "e20261204album"
    written = write_raw(
        out_dir,
        {"index": {"retcode": 0}, "chapter/list": {"retcode": 0}},
    )
    assert sorted(path.name for path in written) == ["chapter_list.json", "index.json"]
    assert json.loads((out_dir / "raw" / "index.json").read_text("utf-8")) == {"retcode": 0}

    meta_path = write_meta(out_dir, _snapshot())
    meta = json.loads(meta_path.read_text("utf-8"))
    assert meta["next_open_at_text"] == "2027-01-15 20:00"
    assert meta["chapters"][0]["asset_count"] == 2


def test_meta_dict_shape() -> None:
    meta = meta_dict(_snapshot())
    assert meta["event_id"] == "e20261204album"
    assert meta["chapters"][1]["state"] == "locked"
    assert meta["notices"][0]["id"] == 101
