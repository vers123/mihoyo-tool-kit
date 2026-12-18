"""活动资源下载器单元测试（httpx MockTransport，不联网）。"""

from __future__ import annotations

import hashlib
from pathlib import Path

import httpx

from mihoyo_toolkit.core.models import EventAsset, EventChapter
from mihoyo_toolkit.scrapers.events.downloader import AssetDownloader


def _chapter(assets: list[EventAsset]) -> EventChapter:
    return EventChapter(
        event_id="e20261204album",
        chapter_id=1,
        title="旅行者",
        state="open",
        assets=assets,
    )


def _client(payloads: dict[str, tuple[bytes, str]]) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        body, content_type = payloads[str(request.url)]
        return httpx.Response(200, content=body, headers={"content-type": content_type})

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_download_writes_files_and_fills_metadata(tmp_home: Path) -> None:
    data_root = tmp_home / "data"
    image = b"\x89PNG\r\n\x1a\nfake"
    audio = b"ID3fake"
    assets = [
        EventAsset(key="content_01", url="https://cdn/a", kind="image", chapter_id=1),
        EventAsset(key="bgm", url="https://cdn/b", kind="audio", chapter_id=1),
    ]
    client = _client(
        {"https://cdn/a": (image, "image/png"), "https://cdn/b": (audio, "audio/mpeg")}
    )
    report = AssetDownloader(data_root, delay=0, client=client).download(
        "e20261204album", [_chapter(assets)]
    )

    assert len(report.downloaded) == 2
    assert report.failed == []
    assert assets[0].local_path == "assets/events/e20261204album/1/content_01.png"
    assert assets[1].local_path == "assets/events/e20261204album/1/bgm.mp3"
    assert assets[0].sha256 == hashlib.sha256(image).hexdigest()
    assert (data_root / assets[0].local_path).is_file()


def test_download_reports_progress_per_asset(tmp_home: Path) -> None:
    data_root = tmp_home / "data"
    body = b"progress"
    assets = [EventAsset(key="icon", url="https://cdn/i", kind="image", chapter_id=1)]
    client = _client({"https://cdn/i": (body, "image/jpeg")})
    messages: list[str] = []
    AssetDownloader(data_root, delay=0, client=client).download(
        "ev", [_chapter(assets)], on_progress=messages.append
    )
    assert messages == ["下载资源 1/1: icon"]


def test_download_reuses_same_url_and_same_bytes(tmp_home: Path) -> None:
    data_root = tmp_home / "data"
    body = b"same-bytes"
    assets = [
        EventAsset(key="content_01", url="https://cdn/same", kind="image", chapter_id=1),
        EventAsset(key="content_02", url="https://cdn/same", kind="image", chapter_id=1),
        EventAsset(key="content_03", url="https://cdn/twin", kind="image", chapter_id=1),
    ]
    client = _client(
        {"https://cdn/same": (body, "image/jpeg"), "https://cdn/twin": (body, "image/jpeg")}
    )
    report = AssetDownloader(data_root, delay=0, client=client).download(
        "e20261204album", [_chapter(assets)]
    )

    assert len(report.downloaded) == 1
    assert len(report.reused) == 2
    # 同 hash 复用同一个本地文件
    assert assets[0].local_path == assets[2].local_path
    # 同 URL 命中缓存时也要补齐哈希和字节数，不能只填 local_path
    assert assets[1].local_path == assets[0].local_path
    assert assets[1].sha256 == hashlib.sha256(body).hexdigest()
    assert assets[1].bytes == len(body)


def test_download_extension_falls_back_to_url(tmp_home: Path) -> None:
    data_root = tmp_home / "data"
    assets = [EventAsset(key="cover", url="https://cdn/x.webp", kind="image", chapter_id=1)]
    client = _client({"https://cdn/x.webp": (b"webp", "")})
    AssetDownloader(data_root, delay=0, client=client).download("ev", [_chapter(assets)])
    assert assets[0].local_path.endswith("cover.webp")


def test_download_failure_is_recorded_not_raised(tmp_home: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    assets = [EventAsset(key="icon", url="https://cdn/bad", kind="image", chapter_id=1)]
    client = httpx.Client(transport=httpx.MockTransport(handler))
    report = AssetDownloader(tmp_home / "data", delay=0, client=client).download(
        "ev", [_chapter(assets)]
    )
    assert report.failed == ["https://cdn/bad"]
    assert report.downloaded == []


def test_skip_when_file_already_present(tmp_home: Path) -> None:
    data_root = tmp_home / "data"
    body = b"already-there"
    target = data_root / "assets" / "events" / "ev" / "1" / "icon.jpg"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(body)

    assets = [EventAsset(key="icon", url="https://cdn/i", kind="image", chapter_id=1)]
    client = _client({"https://cdn/i": (body, "image/jpeg")})
    report = AssetDownloader(data_root, delay=0, client=client).download("ev", [_chapter(assets)])
    assert report.reused == ["https://cdn/i"]
    assert report.downloaded == []


def test_skip_network_when_existing_hash_matches(tmp_home: Path) -> None:
    data_root = tmp_home / "data"
    body = b"already-downloaded-and-unchanged"
    target = data_root / "assets" / "events" / "ev" / "1" / "icon.jpg"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(body)
    previous = EventAsset(
        key="icon",
        url="https://cdn/i",
        kind="image",
        chapter_id=1,
        local_path="assets/events/ev/1/icon.jpg",
        sha256=hashlib.sha256(body).hexdigest(),
        bytes=len(body),
    )

    def fail_on_network(request: httpx.Request) -> httpx.Response:
        raise AssertionError("本地哈希一致时不应发起网络请求")

    assets = [EventAsset(key="icon", url="https://cdn/i", kind="image", chapter_id=1)]
    client = httpx.Client(transport=httpx.MockTransport(fail_on_network))
    report = AssetDownloader(data_root, delay=0, client=client).download(
        "ev", [_chapter(assets)], existing_assets=[previous]
    )

    assert report.downloaded == []
    assert report.reused == ["https://cdn/i"]
    assert assets[0].local_path == previous.local_path
    assert assets[0].sha256 == previous.sha256
    assert assets[0].bytes == len(body)


def test_redownload_when_existing_hash_mismatches(tmp_home: Path) -> None:
    data_root = tmp_home / "data"
    target = data_root / "assets" / "events" / "ev" / "1" / "icon.jpg"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"corrupted")
    previous = EventAsset(
        key="icon",
        url="https://cdn/i",
        kind="image",
        chapter_id=1,
        local_path="assets/events/ev/1/icon.jpg",
        sha256=hashlib.sha256(b"original").hexdigest(),
        bytes=len(b"original"),
    )
    new_body = b"fresh-body"
    assets = [EventAsset(key="icon", url="https://cdn/i", kind="image", chapter_id=1)]
    client = _client({"https://cdn/i": (new_body, "image/jpeg")})
    report = AssetDownloader(data_root, delay=0, client=client).download(
        "ev", [_chapter(assets)], existing_assets=[previous]
    )

    assert report.downloaded == ["https://cdn/i"]
    assert assets[0].sha256 == hashlib.sha256(new_body).hexdigest()
    assert target.read_bytes() == new_body


def test_url_change_does_not_reuse_previous_file(tmp_home: Path) -> None:
    data_root = tmp_home / "data"
    target = data_root / "assets" / "events" / "ev" / "1" / "icon.jpg"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"old")
    previous = EventAsset(
        key="icon",
        url="https://cdn/old",
        kind="image",
        chapter_id=1,
        local_path="assets/events/ev/1/icon.jpg",
        sha256=hashlib.sha256(b"old").hexdigest(),
        bytes=3,
    )
    new_body = b"new"
    assets = [EventAsset(key="icon", url="https://cdn/new", kind="image", chapter_id=1)]
    client = _client({"https://cdn/new": (new_body, "image/jpeg")})
    report = AssetDownloader(data_root, delay=0, client=client).download(
        "ev", [_chapter(assets)], existing_assets=[previous]
    )
    assert report.downloaded == ["https://cdn/new"]
    assert assets[0].url == "https://cdn/new"
