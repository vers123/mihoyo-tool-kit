"""活动抓取结果持久化（文件 + SQLite）集成测试。"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path

from mihoyo_toolkit.core.models import EventAsset
from mihoyo_toolkit.core.storage import Storage
from mihoyo_toolkit.scrapers.events import EventSnapshot, EventSpec, get_parser, import_event_har
from mihoyo_toolkit.scrapers.events import scraper as scraper_mod
from mihoyo_toolkit.scrapers.events.runner import (
    export_event,
    load_snapshot_from_db,
    persist_snapshot,
    repair_event_data,
    result_dir,
)

EVENT = "e20261204album"
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "events" / EVENT


def _snapshot() -> tuple[EventSnapshot, dict[str, dict]]:
    payloads = {
        "index": json.loads((FIXTURES / "index.json").read_text(encoding="utf-8")),
        "chapter/list": json.loads((FIXTURES / "chapter_list.json").read_text(encoding="utf-8")),
    }
    snapshot = get_parser("album").parse(EVENT, payloads)
    snapshot.meta.fetched_at = "2026-12-08 00:40:00"
    return snapshot, payloads


def test_persist_writes_files_and_rows(tmp_home: Path) -> None:
    snapshot, payloads = _snapshot()
    spec = EventSpec(id=EVENT, url="https://example.com", download=False)

    persist_snapshot(spec, snapshot, payloads)

    out_dir = result_dir(EVENT)
    assert (out_dir / "raw" / "index.json").is_file()
    assert (out_dir / "raw" / "chapter_list.json").is_file()
    assert (out_dir / "meta.json").is_file()
    assert (out_dir / "album.txt").is_file()
    assert (out_dir / "album.html").is_file()
    assert "第 1 章" in (out_dir / "album.txt").read_text(encoding="utf-8")

    with Storage() as store:
        assert len(store.load_event_chapters(EVENT)) == 4
        assert len(store.load_event_assets(EVENT)) == 27


def test_persist_is_idempotent(tmp_home: Path) -> None:
    snapshot, payloads = _snapshot()
    spec = EventSpec(id=EVENT, url="https://example.com", download=False)

    persist_snapshot(spec, snapshot, payloads)
    persist_snapshot(spec, snapshot, payloads)

    with Storage() as store:
        assert len(store.load_event_chapters(EVENT)) == 4
        assert len(store.load_event_assets(EVENT)) == 27


def test_load_snapshot_roundtrip(tmp_home: Path) -> None:
    snapshot, payloads = _snapshot()
    spec = EventSpec(id=EVENT, url="https://example.com", download=False)
    persist_snapshot(spec, snapshot, payloads)

    loaded = load_snapshot_from_db(EVENT)
    assert loaded is not None
    assert [c.chapter_id for c in loaded.chapters] == [1, 2, 3, 4]
    assert loaded.meta.fetched_at == "2026-12-08 00:40:00"
    assert loaded.meta.next_open_at == 1800014400
    assert loaded.asset_count == 27


def test_load_snapshot_missing_returns_none(tmp_home: Path) -> None:
    assert load_snapshot_from_db("no-such-event") is None


def test_export_event_regenerates(tmp_home: Path) -> None:
    snapshot, payloads = _snapshot()
    spec = EventSpec(id=EVENT, url="https://example.com", download=False)
    persist_snapshot(spec, snapshot, payloads)

    out_dir = result_dir(EVENT)
    (out_dir / "album.txt").unlink()
    (out_dir / "album.html").unlink()

    written = export_event(EVENT)
    assert len(written) == 3
    assert (out_dir / "album.txt").is_file()
    assert (out_dir / "album.html").is_file()


def test_export_event_without_data(tmp_home: Path) -> None:
    assert export_event("no-such-event") == []


def test_persist_replaces_stale_snapshot_rows(tmp_home: Path) -> None:
    snapshot, payloads = _snapshot()
    spec = EventSpec(id=EVENT, url="https://example.com", download=False)
    persist_snapshot(spec, snapshot, payloads)
    assert len(load_snapshot_from_db(EVENT).chapters) == 4  # type: ignore[union-attr]

    snapshot.chapters[:] = [snapshot.chapters[0]]
    persist_snapshot(spec, snapshot, payloads)

    loaded = load_snapshot_from_db(EVENT)
    assert loaded is not None
    assert [chapter.chapter_id for chapter in loaded.chapters] == [1]
    with Storage() as store:
        assert len(store.load_event_chapters(EVENT)) == 1
        assert len(store.load_event_assets(EVENT)) == len(snapshot.chapters[0].assets)


def test_persist_roundtrips_meta_source_and_time(tmp_home: Path) -> None:
    snapshot, payloads = _snapshot()
    snapshot.meta.source = "http"
    snapshot.meta.fetched_at = "2026-12-08 01:02:03"
    spec = EventSpec(id=EVENT, url="https://example.com", download=False)
    persist_snapshot(spec, snapshot, payloads)

    loaded = load_snapshot_from_db(EVENT)
    assert loaded is not None
    assert loaded.meta.source == "http"
    assert loaded.meta.fetched_at == "2026-12-08 01:02:03"


def test_persist_preserves_existing_metadata_when_download_disabled(tmp_home: Path) -> None:
    snapshot, payloads = _snapshot()
    spec = EventSpec(id=EVENT, url="https://example.com", download=False)
    first = snapshot.chapters[0].assets[0]
    local_rel = "assets/events/e20261204album/1/content_01.png"
    local = tmp_home / "data" / local_rel
    local.parent.mkdir(parents=True, exist_ok=True)
    local.write_bytes(b"existing-image")
    digest = hashlib.sha256(b"existing-image").hexdigest()
    with Storage() as store:
        store.upsert_event_assets(
            EVENT,
            [
                EventAsset(
                    key=first.key,
                    url=first.url,
                    kind=first.kind,
                    chapter_id=first.chapter_id,
                    local_path=local_rel,
                    sha256=digest,
                    bytes=local.stat().st_size,
                )
            ],
        )

    persist_snapshot(spec, snapshot, payloads)

    loaded = load_snapshot_from_db(EVENT)
    assert loaded is not None
    persisted = next(
        asset for chapter in loaded.chapters for asset in chapter.assets if asset.key == first.key
    )
    assert persisted.local_path == local_rel
    assert persisted.sha256 == digest
    assert persisted.bytes == local.stat().st_size


def test_repair_event_data_backs_up_and_repairs_metadata(tmp_home: Path) -> None:
    snapshot, payloads = _snapshot()
    spec = EventSpec(id=EVENT, url="https://example.com", download=False)
    persist_snapshot(spec, snapshot, payloads)

    first = snapshot.chapters[0].assets[0]
    local_rel = f"assets/events/{EVENT}/1/{first.key}.png"
    local = tmp_home / "data" / local_rel
    local.parent.mkdir(parents=True, exist_ok=True)
    local.write_bytes(b"repair-me")
    with Storage() as store:
        store.update_event_asset_file(
            EVENT,
            first.chapter_id,
            first.key,
            local_path="",
            sha256="",
            byte_count=0,
        )

    report = repair_event_data()

    assert report.checked == 27
    assert report.updated == 1
    assert len(report.missing_files) == 26
    assert f"{EVENT}/{first.chapter_id}/{first.key}" not in report.missing_files
    assert report.backup_path is not None and report.backup_path.is_file()
    loaded = load_snapshot_from_db(EVENT)
    assert loaded is not None
    repaired = next(
        asset for chapter in loaded.chapters for asset in chapter.assets if asset.key == first.key
    )
    assert repaired.local_path == local_rel
    assert repaired.sha256 == hashlib.sha256(b"repair-me").hexdigest()
    assert repaired.bytes == len(b"repair-me")


def test_import_event_har_persists_har_source_and_capture_time(tmp_home: Path, monkeypatch) -> None:
    _, payloads = _snapshot()
    base = f"https://act-hk4e-api.mihoyo.com/event/{EVENT}/"
    entries = []
    for endpoint in ("index", "chapter/list"):
        entries.append(
            {
                "startedDateTime": "2026-12-08T00:10:02.000Z",
                "request": {"method": "GET", "url": base + endpoint, "headers": []},
                "response": {
                    "status": 200,
                    "content": {
                        "mimeType": "application/json",
                        "text": json.dumps(payloads[endpoint], ensure_ascii=False),
                    },
                },
            }
        )
    har = tmp_home / "event.har"
    har.write_text(json.dumps({"log": {"entries": entries}}), encoding="utf-8")
    monkeypatch.setattr(
        scraper_mod,
        "resolve_spec",
        lambda event_id: EventSpec(id=event_id, url="https://example.com", download=False),
    )

    snapshot = import_event_har(EVENT, str(har))

    expected_time = (
        datetime.fromisoformat("2026-12-08T00:10:02+00:00")
        .astimezone()
        .strftime("%Y-%m-%d %H:%M:%S")
    )
    assert snapshot.meta.source == "har"
    assert snapshot.meta.fetched_at == expected_time
    loaded = load_snapshot_from_db(EVENT)
    assert loaded is not None
    assert loaded.meta.source == "har"
    assert loaded.meta.fetched_at == expected_time
    assert len(loaded.chapters) == 4
